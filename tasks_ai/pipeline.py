import hashlib
import os

from .constants import PIPELINE_STAGES
from .file_manager import FM
from .review_paths import review_audit_path, review_patch_dir, review_receipts_path
from .workflows import WorkflowError, workflow_for_metadata


class PipelineError(Exception):
    def __init__(self, code, **kwargs):
        self.code = code
        self.kwargs = kwargs
        super().__init__(f"PipelineError: {code} kwargs: {kwargs}")


class PipelineService:
    """
    Core engine for pipeline state machine and gate enforcement.
    """

    def __init__(self, git_client, logger=None):
        self.git = git_client
        self.logger = logger

    def log(self, message: str):
        if self.logger:
            self.logger.log(message)

    def get_enabled_gates(self, target_state: str) -> list[str]:
        """Determine which gates are enabled for a target state."""
        gates = []
        if target_state in ["TESTING", "REVIEW", "STAGING", "DONE"]:
            gates.append("checkboxes")
        if target_state in ["STAGING", "DONE"]:
            gates.append("regression_check")
            gates.append("audit_integrity")
        if target_state in ["REVIEW", "PR", "PROVISIONING", "DONE"]:
            gates.append("stage_ref_merge")
        if target_state == "DONE":
            gates.append("mandatory_verification")
        return gates

    def get_allowed_transitions_for_task(self, task) -> dict[str, list[str]]:
        """Get transitions from the task's persisted workflow metadata."""
        try:
            workflow = workflow_for_metadata(task.metadata)
        except WorkflowError as error:
            raise PipelineError("INVALID_WORKFLOW", detail=str(error)) from error
        sources = {transition.source for transition in workflow.transitions}
        return {source: list(workflow.allowed_targets(source)) for source in sources}

    def check_transition(self, cli, filename: str, new_status: str):
        """Enforce transition rules."""
        filepath, current_state = cli.find_task(filename)
        if not filepath:
            cli.error("TASK_NOT_FOUND", filename=filename)

        if current_state == new_status:
            cli.log(f"You are already on {new_status}")
            return

        task = FM.load(filepath)
        try:
            allowed = self.get_allowed_transitions_for_task(task).get(current_state, [])
        except PipelineError as error:
            cli.error("INVALID_WORKFLOW", detail=error.kwargs.get("detail", str(error)))
            return
        if new_status not in allowed:
            task_id = os.path.basename(filepath).split("-")[0]
            cli.error(
                "FORBIDDEN_TRANSITION",
                from_state=current_state,
                to_state=new_status,
                task_id=task_id,
                next_valid_state="PROGRESSING",
            )

    def validate_gate(self, cli, task, target_state: str, task_path: str):
        """
        Enforce pipeline gates for a given task and target state.
        Raises PipelineError with descriptive message and hint if gate fails.
        """
        task_id = str(task.metadata["Id"])
        branch = task.metadata["Br"]
        default_branch = self.git.get_default_branch()

        current_state = os.path.basename(os.path.dirname(task_path)).upper()

        # 0. Fast-track check: If worktree branch is already merged, bypass gates
        # Apply to REVIEW, STAGING, and DONE transitions.
        # is_merged alone cannot tell a branch that did work and got merged from
        # a freshly created one with zero commits: both are plain ancestors of
        # the default branch, and a fast-forward merge (what 'repo merge' runs)
        # leaves no marker behind. The synced commit list in the task record is
        # the only surviving evidence that the branch produced anything, so
        # without it the regular gates must run.
        if target_state in ["REVIEW", "STAGING", "DONE"]:  # noqa: SIM102
            if (
                branch
                and self.git.is_merged(branch, default_branch)
                and (task.parts.get("commits") or "").strip()
                and not task.metadata.get("PatchFiles")
            ):
                if not (
                    target_state == "DONE"
                    and self.git.is_already_merged_completion(
                        branch, default_branch, task
                    )
                ):
                    self.log(
                        f"DEBUG: Task {task_id} worktree branch {branch} is already merged. Fast-tracking promotion to {target_state}."
                    )
                return True

        enabled_gates = self.get_enabled_gates(target_state)

        # 1. Stage-ref gate: each task must carry the previous pipeline stage
        # in its own stage ref before the next promotion can proceed.
        if "stage_ref_merge" in enabled_gates:
            current_state = os.path.basename(os.path.dirname(task_path)).upper()
            source_ref, target_ref = {
                "TESTING": (branch, f"{task_id}-TESTING"),
                "STAGING": (f"{task_id}-TESTING", f"{task_id}-STAGING"),
                "PR": (f"{task_id}-STAGING", f"{task_id}-PR"),
                "PROVISIONING": (f"{task_id}-PR", "provisioning"),
            }.get(current_state, ("", ""))
            if source_ref:
                merged = self.git.is_merged(source_ref, target_ref)
                if not merged and current_state in ("TESTING", "STAGING", "PR"):
                    # A demotion syncs the stage ref into the task branch. On
                    # re-promotion, either ancestry direction proves the stage
                    # was preserved; unrelated/tampered refs satisfy neither.
                    merged = self.git.is_merged(target_ref, source_ref)
                if not merged:
                    missing_ref = (
                        source_ref
                        if not self.git.branch_exists(source_ref)
                        else target_ref
                    )
                    if missing_ref == source_ref:
                        fix = (
                            f"Restore '{source_ref}' from its previous stage, merge it "
                            f"into '{target_ref}', then retry the promotion."
                        )
                    else:
                        fix = (
                            f"Restore '{target_ref}' from '{source_ref}' and retry the "
                            "promotion."
                        )
                    raise PipelineError(
                        "STAGE_REF_NOT_MERGED",
                        task_id=task_id,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        missing_ref=missing_ref,
                        fix=fix,
                    )

        # 2. Checkboxes gate: All stages moving forward require checkboxes to be checked
        if "checkboxes" in enabled_gates:  # noqa: SIM102
            if self.has_unfinished_checkboxes(task_path):
                raise PipelineError("UNFINISHED_CHECKBOXES", task_id=task_id)

        # 2. Regression check gate: REVIEW/TESTING -> STAGING/DONE/ARCHIVED requires proof
        if "regression_check" in enabled_gates:
            # Check if coming from a state that requires proof
            current_state = os.path.basename(os.path.dirname(task_path)).upper()
            if current_state in ["REVIEW", "TESTING"]:  # noqa: SIM102
                if task.metadata.get("Rc") != "PASSED":
                    patch_path = f".tasks/review/{task_id}.patch"
                    raise PipelineError(
                        "REGRESSION_CHECK_NOT_PASSED",
                        task_id=task_id,
                        patch_path=patch_path,
                    )

        # 3. Cryptographic Audit Integrity for STAGING/DONE
        if "audit_integrity" in enabled_gates:
            # Rc == "PASSED" is only set by `tasks modify --regression-check`,
            # which now requires verifiable per-patch review (--reviewed),
            # SHA-256 patch audit, review, and outer integrity. A bare flag flip cannot
            # reach here through the CLI. For STAGING we additionally require the
            # Reviewed flag (defence in depth). Empty-diff tasks skip review.
            if task.metadata.get("Rc") != "PASSED":
                raise PipelineError(
                    "REGRESSION_CHECK_NOT_PASSED",
                    task_id=task_id,
                    patch_path=f".tasks/review/{task_id}.patch",
                )
            if (
                target_state == "STAGING"
                and not self.has_no_patch_changes(cli, task, task_path)
                and not task.metadata.get("Reviewed")
            ):
                raise PipelineError(
                    "REGRESSION_CHECK_NOT_PASSED",
                    task_id=task_id,
                    hint=f"Run 'tasks modify {task_id} --reviewed' after reading the patches.",
                )

        # 5. Terminal promotions land on the default branch: without canonical 'main' there is nothing to merge into, so say so instead of letting
        # git fail on a ref that was never resolved.
        if target_state in ["DONE", "ARCHIVED"] and not default_branch:
            raise PipelineError(
                "NO_DEFAULT_BRANCH",
                task_id=task_id,
                hint="The canonical 'main' branch is missing. Create it with 'git checkout -b main' before promoting.",
            )

        # 6. Check default branch divergence for terminal states. A dev run
        # merges into a throwaway repo it never pushes from, so its local default
        # branch is always ahead of the repo it was cloned from; demanding sync
        # would block every dev dry run without protecting anything.
        if target_state in ["DONE", "ARCHIVED"] and not cli.dev:
            synced, local, remote = self.git.check_main_divergence()
            if not synced:
                raise PipelineError(
                    "MAIN_DIVERGED", task_id=task_id, local=local, remote=remote
                )

        # 7. Check the current per-task pipeline ancestry for DONE
        if target_state == "DONE" and branch and current_state == "PROVISIONING":
            task_id = str(task.metadata.get("Id", task_id))
            pr_ref = f"{task_id}-PR"
            task_paths = []
            for patch in task.metadata.get("PatchFiles", []):
                task_paths.append(
                    patch["file"] if isinstance(patch, dict) else str(patch)
                )
            for target_ref in (pr_ref, "provisioning"):
                if not self.git.branch_exists(target_ref):
                    raise PipelineError(
                        "TASK_CONTENT_MISSING",
                        task_id=task_id,
                        branch=branch,
                        target_ref=target_ref,
                        paths="",
                        detail="target ref is missing",
                    )
                if self.git.is_merged(branch, target_ref):
                    continue
                differing_paths = self.git.differing_paths(
                    branch, target_ref, task_paths
                )
                if differing_paths:
                    raise PipelineError(
                        "TASK_CONTENT_MISSING",
                        task_id=task_id,
                        branch=branch,
                        target_ref=target_ref,
                        paths=", ".join(differing_paths),
                        detail="task-owned content differs",
                    )
                if self.git.trees_equal(branch, target_ref):
                    self.log(
                        f"Warning: Worktree branch {branch} is not contained in both {pr_ref} and provisioning; {target_ref} has an identical tree but divergent history. Task content is present."
                    )
                else:
                    self.log(
                        f"Warning: Worktree branch {branch} is not contained in both {pr_ref} and provisioning; {target_ref} has a differing tree. Task-owned content is present."
                    )

        # 8. Mandatory Verification for DONE
        if "mandatory_verification" in enabled_gates:
            self.check_audit_integrity(cli, task_id, task_path)

        return True

    def validate_pr_approval(self, cli, task, task_path):
        """Require explicit approval of the current PR patch contents."""
        from .approval import approval_is_current, approval_patch_dir

        task_id = str(task.metadata["Id"])
        patches_dir = approval_patch_dir(cli, task_path)
        if not approval_is_current(cli, task, patches_dir):
            raise PipelineError(
                "PR_APPROVAL_REQUIRED",
                task_id=task_id,
                command=f"./hammer tasks modify {task_id} --approve",
            )

    def validate_pr_exit(self, cli, task, task_path, run_validation=True):
        """Run every PR exit gate before provisioning receives a merge."""
        from .approval import approval_is_current, approval_patch_dir

        task_id = str(task.metadata["Id"])
        pr_ref = f"{task_id}-PR"
        default_branch = self.git.get_default_branch()
        if not default_branch:
            raise PipelineError("NO_DEFAULT_BRANCH", task_id=task_id)
        if not self.git.ensure_pipeline_branch("provisioning"):
            raise PipelineError(
                "PIPELINE_BRANCH_MISSING", task_id=task_id, branch="provisioning"
            )

        # Fail closed on a dirty shared merge target before any expensive
        # validation runs: provisioning must exist as a dedicated worktree and
        # carry no tracked changes, so a dirty target never consumes a
        # full validation run and never swallows unrelated work.
        provisioning_wt = self.git.worktrees.ensure_shared_worktree(
            "provisioning", base_ref=default_branch
        )
        if not provisioning_wt:
            raise PipelineError(
                "SHARED_TARGET_WORKTREE_MISSING",
                task_id=task_id,
                target="provisioning",
            )
        dirty_paths = self.git._dirty_tracked_paths(provisioning_wt)
        if dirty_paths:
            raise PipelineError(
                "DIRTY_MERGE_TARGET",
                task_id=task_id,
                branch="provisioning",
                paths=", ".join(dirty_paths),
            )

        base = self.git.fetch_default_branch(default_branch)
        if not base:
            base = self.git.run(
                ["rev-parse", f"origin/{default_branch}"],
                cwd=self.git.context.main_repo_root,
            ).stdout.strip()
        if not base or not self.git.is_ancestor(base, pr_ref):
            raise PipelineError(
                "PR_NOT_FRESH",
                task_id=task_id,
                pr_ref=pr_ref,
                base=base,
                hint="Demote to STAGING and re-enter PR to merge the current default branch.",
            )

        conflicts = self.git.merge_tree_conflicts(pr_ref, "provisioning")
        if conflicts is None:
            raise PipelineError(
                "MERGE_TREE_UNAVAILABLE",
                task_id=task_id,
                hint="Git 2.47.3 or newer is required for PR merge-viability checks.",
            )
        if conflicts:
            raise PipelineError(
                "PR_MERGE_CONFLICT",
                task_id=task_id,
                paths=", ".join(conflicts),
            )

        if run_validation and (
            not task.metadata.get("Tp") or task.metadata.get("TpBase") != base
        ):
            worktree_path = self.git.worktrees.get_worktree_path(task_id)
            if not worktree_path:
                raise PipelineError("WORKTREE_NOT_FOUND", task_id=task_id)
            cli.run_tool("all", cwd=worktree_path)
            task.metadata["Tp"] = True
            task.metadata["TpBase"] = base
            cli._atomic_write(task_path, task)

        from .approval import (
            approval_hashes_match,
            refresh_pr_patches,
        )

        patches_dir = approval_patch_dir(cli, task_path)
        if not approval_is_current(cli, task, patches_dir):
            raise PipelineError(
                "PR_APPROVAL_REQUIRED",
                task_id=task_id,
                command=f"./hammer tasks modify {task_id} --approve",
            )
        refresh_pr_patches(cli, task, task_path)
        if not approval_hashes_match(task, patches_dir):
            raise PipelineError(
                "PR_APPROVAL_REQUIRED",
                task_id=task_id,
                command=f"./hammer tasks modify {task_id} --approve",
            )

    def has_unfinished_checkboxes(self, task_path: str) -> bool:
        """Scan criteria.md for any - [ ] markers."""
        criteria_path = os.path.join(task_path, "criteria.md")
        if not os.path.exists(criteria_path):
            return False

        with open(criteria_path, "r", encoding="utf-8") as f:
            content = f.read()
            return "- [ ]" in content

    def git_merge_transition(
        self,
        task,
        target_state: str,
        current_state: str | None = None,
        yes: bool = False,
        force: bool = False,
    ):
        """Perform the git merges associated with a pipeline transition."""
        if current_state is None:
            current_state = task.metadata.get("St", "BACKLOG")

        # Determine if this is a promotion or demotion
        try:
            curr_idx = PIPELINE_STAGES.index(current_state)
            target_idx = PIPELINE_STAGES.index(target_state)
        except ValueError:
            curr_idx = -1
            target_idx = 0

        if target_idx < curr_idx:
            return self.git.demote_task(
                task, target_state, current_state=current_state, force=force
            )
        else:
            return self.git.promote_task(
                task, target_state, current_state=current_state, yes=yes
            )

    def update_audit_hash(self, cli, task_id: str, task_path: str):
        """Update the cryptographic hash of criteria and proof for integrity tracking."""
        audit_path = review_audit_path(cli, task_path)

        proof_path = os.path.join(task_path, "verification_proof.log")
        hash_path = os.path.join(task_path, ".audit_hash")

        hasher = hashlib.sha256()
        with open(os.path.join(task_path, "criteria.md"), "rb") as f:
            hasher.update(f.read())
        with open(proof_path, "rb") as f:
            hasher.update(f.read())
        reviews_path = review_receipts_path(task_path)
        if os.path.exists(reviews_path):
            with open(reviews_path, "rb") as f:
                hasher.update(f.read())
        with open(audit_path, "rb") as f:
            hasher.update(f.read())

        with open(hash_path, "w") as f:
            f.write(hasher.hexdigest())
        self.log(f"Integrity hash updated for task {task_id}")

    def has_no_patch_changes(self, cli, task, task_path: str) -> bool:
        """True when the task has no patch files on disk (empty diff).

        Such tasks have "nothing to review", so the review/regression gate is
        auto-passed for them.
        """
        return not bool(task.metadata.get("PatchFiles"))

    def check_audit_integrity(self, cli, task_id: str, task_path: str):
        """
        Verify that the task has a valid cryptographic audit and verification proof.
        Raises PipelineError with descriptive message and hint if integrity check fails.
        """
        from .file_manager import FM

        task = FM.load(task_path)
        task_id = str(task.metadata.get("Id", task_id))
        if task.metadata.get("Rc") == "PASSED" and self.has_no_patch_changes(
            cli, task, task_path
        ):
            self.log(f"DEBUG: Skipping audit integrity check for empty task {task_id}")
            return True

        audit_path = review_audit_path(cli, task_path)

        proof_path = os.path.join(task_path, "verification_proof.log")
        hash_path = os.path.join(task_path, ".audit_hash")
        # In REVIEW, files might be in the parent dir of patches or sibling?
        # Actually, audit files stay in the state folder where they were created.

        patches_dir = review_patch_dir(cli, task_path)

        from .audit import verify_audit

        self.log(
            f"DEBUG: checking patches_dir={patches_dir}, exists={os.path.exists(patches_dir)}"
        )
        if not os.path.exists(patches_dir) or not os.listdir(patches_dir):
            raise PipelineError(
                "AUDIT_PATCH_MISSING", task_id=task_id, patches_dir=patches_dir
            )

        if not os.path.exists(audit_path):
            raise PipelineError("AUDIT_MISSING", audit_path=audit_path, task_id=task_id)
        if not os.path.exists(proof_path):
            patches_display = patches_dir
            repo_root = os.path.realpath(cli.context.repo_root)
            try:
                if (
                    os.path.commonpath([os.path.realpath(patches_dir), repo_root])
                    == repo_root
                ):
                    patches_display = os.path.relpath(patches_dir, repo_root)
            except ValueError:
                pass
            raise PipelineError(
                "PROOF_MISSING",
                task_id=task_id,
                proof_path=proof_path,
                patches_dir=patches_display,
            )

        if not os.path.exists(hash_path):
            raise PipelineError("HASH_MISSING", task_id=task_id, hash_path=hash_path)

        if not verify_audit(task_path, patches_dir, audit_path):
            raise PipelineError("AUDIT_MISMATCH", task_id=task_id)

        # Check hash of criteria and proof
        hasher = hashlib.sha256()
        try:
            with open(os.path.join(task_path, "criteria.md"), "rb") as f:
                hasher.update(f.read())
            with open(proof_path, "rb") as f:
                hasher.update(f.read())
            reviews_path = review_receipts_path(task_path)
            if os.path.exists(reviews_path):
                with open(reviews_path, "rb") as f:
                    hasher.update(f.read())
            with open(audit_path, "rb") as f:
                hasher.update(f.read())
        except FileNotFoundError as e:
            raise PipelineError(f"Integrity check failed: missing file {e.filename}")

        with open(hash_path, "r") as f:
            stored_hash = f.read().split()[0]

        if hasher.hexdigest() != stored_hash:
            raise PipelineError("INTEGRITY_MISMATCH", task_id=task_id)

        return True
