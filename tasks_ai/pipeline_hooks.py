import os
import shutil
import tempfile
from datetime import datetime

from .cli_errors import PipelineDirtyTarget, PipelineMergeConflict, PipelinePushError
from .constants import (
    AUTO_CLEANUP_GRACE_PERIOD_SECONDS,
    CURRENT_TASK_FILENAME,
    STATE_FOLDERS,
    load_config,
)
from .gitleaks import GitleaksError, GitleaksScanner, GitleaksUnavailable
from .guard_engine import GuardEngine, GuardUnavailable
from .hooks import PipelineHook
from .models import Task
from .review_paths import review_audit_path, review_patch_dir
from .utils import (
    acquire_nonblocking_lock,
    commit_task_paths,
    merge_lock,
    parse_filename,
    release_lock,
    task_store_lock_dir,
)


def get_guard_engine(cli) -> GuardEngine:
    """One engine per CLI process; cache lives in the common git dir."""
    engine = getattr(cli, "_guard_engine", None)
    if engine is None:
        engine = GuardEngine(
            repo_root=cli.context.main_repo_root,
            tasks_path=cli.tasks_path,
            dev=cli.dev,
            config=load_config(cli.tasks_path),
            cwd=cli.context.repo_root,
        )
        cli._guard_engine = engine
    return engine


def _task_branch(task, filepath):
    return task.metadata["Br"]


def _validation_base(cli) -> str:
    """Return the default-branch commit used as the validation freshness base."""
    default_branch = cli.git.get_default_branch()
    if not default_branch:
        return ""

    if not getattr(cli, "dev", False):
        remote_sha = cli.git.fetch_default_branch(default_branch)
        if remote_sha:
            return remote_sha

    remote_ref = f"origin/{default_branch}"
    result = cli.git.run(["rev-parse", remote_ref], cwd=cli.context.main_repo_root)
    if result.returncode == 0:
        return result.stdout.strip()

    result = cli.git.run(["rev-parse", default_branch], cwd=cli.context.main_repo_root)
    return result.stdout.strip() if result.returncode == 0 else ""


class GuardGateHook(PipelineHook):
    """Blocks a transition whose task violates a guard invariant.

    Runs before the physical move, so a rejection leaves the folder in place.
    Fails closed with no escape hatch: if guard cannot verify, the transition
    is rejected. Repair belongs to `hammer doctor`; the guard only assesses.
    """

    def execute(self, cli, task, current_state, new_status, filepath):
        task_id = task.metadata.get("Id")
        branch = _task_branch(task, filepath)
        try:
            engine = get_guard_engine(cli)
        except GuardUnavailable as exc:
            # No engine could even be built (e.g. not a git repo): fail closed.
            cli.error("GUARD_UNAVAILABLE", task_id=task_id, detail=str(exc))
            return

        try:
            findings = engine.verdict(task_id, current_state, new_status, branch)
        except GuardUnavailable as exc:
            cli.error("GUARD_UNAVAILABLE", task_id=task_id, detail=str(exc))
            return

        for finding in findings:
            cli.error(
                finding["code"],
                task_id=task_id,
                detail=finding["detail"],
                branch=branch,
                to_state=new_status,
            )


class GuardRecordHook(PipelineHook):
    """Records forced bypasses. Enter hooks run even under --force, so a
    forced transition past a violation is never silent: it lands in the
    anomalies table and is surfaced by 'guard scan' and 'doctor'."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if not getattr(cli, "_last_move_force", False):
            return
        task_id = task.metadata.get("Id")
        try:
            engine = get_guard_engine(cli)
            findings = engine.verdict(
                task_id, current_state, new_status, _task_branch(task, filepath)
            )
        except GuardUnavailable:
            return

        recorded = []
        for finding in findings:
            detail = (
                f"forced bypass {current_state} -> {new_status}: {finding['detail']}"
            )
            if engine.record_anomaly(finding["code"], task_id, detail):
                recorded.append(finding["code"])
        if recorded:
            cli.log(
                f"[guard] FORCED BYPASS recorded for task {task_id}: "
                f"{', '.join(sorted(set(recorded)))}. Visible in 'hammer guard scan'."
            )


class TaskRepairHook(PipelineHook):
    """Resets governance metadata when a task is moved to PROGRESSING."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "PROGRESSING":
            cli.log(
                f"DEBUG: Repairing task {task.metadata.get('Id')} metadata (demotion to PROGRESSING)."
            )
            # Explicitly reset sensitive governance flags
            task.metadata["Reviewed"] = False
            task.metadata["Rc"] = ""
            task.metadata["AuditPassed"] = False
            task.metadata["PatchGenTime"] = None
            task.metadata["DoneAt"] = None
            task.metadata["Ap"] = ""
            task.metadata["ApSha256"] = {}
            task.metadata["ApAt"] = None
            task.metadata["ApBase"] = ""

            # Save the repaired metadata
            cli._atomic_write(filepath, task)


class SaveProgressHook(PipelineHook):
    """Saves progress notes to current-task.md in the task directory."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if not os.path.isdir(filepath):
            return
        dump_path = os.path.join(filepath, CURRENT_TASK_FILENAME)
        d = Task(
            metadata={"Task": os.path.basename(filepath)},
            parts={"content": task.parts.get("notes", "- Progress: \n")},
        )
        cli._atomic_write(dump_path, d)


class ValidationHook(PipelineHook):
    """Runs all validation checks when exiting PROGRESSING or TESTING."""

    def execute(self, cli, task, current_state, new_status, filepath):
        # Rejection discards the implementation instead of promoting it, so
        # code-quality gates must not block the only safe disposition.
        if new_status == "REJECTED":
            return
        if current_state not in ["PROGRESSING", "TESTING"]:
            return

        cli.console("validate", "pre-transition", f"{current_state} -> {new_status}")

        # Enforce presence of essential files
        for required_file in ["criteria.md", "progress.md"]:
            if not os.path.exists(os.path.join(filepath, required_file)):
                cli.next_step(
                    "REQUIRED_FILE_MISSING",
                    path=os.path.join(filepath, required_file),
                )

        task_id = str(task.metadata.get("Id", ""))
        branch = _task_branch(task, filepath)
        worktree_path = cli.git.worktrees.get_worktree_path(task_id)
        if not worktree_path:
            cli.next_step("WORKTREE_NOT_FOUND", task_id=task_id)
        synchronized = WorktreeSyncHook().synchronize_before_validation(
            cli, task_id, branch, worktree_path
        )
        validation_base = _validation_base(cli)

        # Skip expensive rerun only when it passed against the current base.
        if (
            task.metadata.get("Tp")
            and validation_base
            and task.metadata.get("TpBase") == validation_base
        ):
            cli.log("DEBUG: Validation already passed; skipping rerun.")
            return

        if synchronized or task.metadata.get("Tp"):
            task.metadata["Tp"] = False
            task.metadata["TpBase"] = ""
            cli._atomic_write(filepath, task)

        cli.run_tool("all", cwd=worktree_path)

        # If we reach here, all checks passed
        task.metadata["Tp"] = True
        task.metadata["TpBase"] = validation_base
        cli._atomic_write(filepath, task)


class ContentSufficiencyHook(PipelineHook):
    """Checks if the task has enough content to leave BACKLOG or enter PROGRESSING."""

    def execute(self, cli, task, current_state, new_status, filepath):
        def has_complete_content(t, fn):
            for part in ["story", "tech", "criteria", "plan"]:
                if not t.parts.get(part) or len(str(t.parts.get(part)).strip()) < 10:
                    return False
            tt, _ = parse_filename(fn)
            tt = t.metadata.get("Ty") or tt
            return not (
                tt == "issue"
                and (
                    not t.parts.get("repro")
                    or len(str(t.parts.get("repro")).strip()) < 10
                )
            )

        if current_state == "BACKLOG" and new_status not in ("BACKLOG", "REJECTED"):  # noqa: SIM102
            if not has_complete_content(task, os.path.basename(filepath)):
                cli.next_step("CONTENT_REQUIRED")

        if new_status == "PROGRESSING":  # noqa: SIM102
            if not has_complete_content(task, os.path.basename(filepath)):
                cli.next_step("CONTENT_REQUIRED")


class ResearchGateHook(PipelineHook):
    """BACKLOG -> READY requires a recorded read-only research pass.

    The pass itself is read-only (codebase files, online search); only its
    findings are written back, via 'tasks modify --research', which stores
    the research part and sets the Rr attestation. The gate needs both: a
    bare Rr flag with no findings, or findings never attested, both mean the
    task entered the ready queue without anyone looking at the code.
    """

    MIN_RESEARCH_LEN = 10

    def execute(self, cli, task, current_state, new_status, filepath):
        if current_state != "BACKLOG" or new_status != "READY":
            return

        research = str(task.parts.get("research") or "").strip()
        if task.metadata.get("Rr") and len(research) >= self.MIN_RESEARCH_LEN:
            return

        cli.next_step("RESEARCH_REQUIRED", task_id=task.metadata.get("Id"))


class BlockerCheckHook(PipelineHook):
    """Checks for active blockers before entering PROGRESSING."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "PROGRESSING":
            bl = task.metadata.get("Bl", [])
            for b in bl:
                _, bs = cli.find_task(str(b))
                if bs not in ("DONE", "ARCHIVED"):
                    cli.next_step("BLOCKER_INCOMPLETE", blocker=b)


class TestingToReviewGateHook(PipelineHook):
    """Enforces gates when moving from TESTING to REVIEW."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if current_state == "TESTING" and new_status == "REVIEW":
            if not task.metadata.get("Tp", False):
                cli.next_step(
                    "REGRESSION_CHECK_NOT_PASSED",
                    task_id=task.metadata.get("Id"),
                )

            # Robust check: if patches is empty, auto-pass regression check
            # Rc is managed by ReviewDiffHook now
            task_id = task.metadata.get("Id")
            task.metadata["Rc"] = ""
            # Record generation time
            task.metadata["PatchGenTime"] = datetime.now().timestamp()  # noqa: DTZ005

            cli.log(
                f"DEBUG: TestingToReviewGateHook: task.metadata['Rc'] = {task.metadata.get('Rc')}"
            )
            cli._atomic_write(filepath, task)
            cli.console("gate", "review", "entered")

            # PHASE 1: Manual Review, one patch at a time
            cli.log(
                f"💡 HINT: Manual patch review required, one file at a time.\n"
                f"1. './hammer tasks audit {task_id}' — refresh the current patch set.\n"
                f"2. './hammer tasks review {task_id}' — prints the next unread patch; repeat until every patch is marked reviewed.\n"
                f"3. './hammer tasks modify {task_id} --reviewed \"<short summary of what you read>\"' — finalize the review.\n"
                f"Then run verify and modify --regression-check."
            )


def _remote_has_branch(cli, branch):
    return bool(cli._run_git(["ls-remote", "--heads", "origin", branch]).stdout.strip())


def _push_task_branch(cli, task_id, branch):
    """Push the task branch so the remote gate passes without a manual `git push`.

    The gate itself is unchanged: a push that fails, or a remote that still has
    no ref afterwards, still halts the transition.
    """
    cwd = cli.git.worktrees.get_worktree_path(task_id)
    if not cwd or not os.path.exists(cwd):
        cwd = None
    push = cli._run_git(["push", "-u", "origin", branch], cwd=cwd, check=False)
    cli.console("git", "push", branch)
    if push.returncode != 0 or not _remote_has_branch(cli, branch):
        cli.error("BRANCH_NOT_PUSHED", branch=branch)


class WorktreeCheckHook(PipelineHook):
    """Handles worktree verification and conflict detection."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if cli.dev:
            return
        task_id = str(task.metadata.get("Id", ""))
        branch = _task_branch(task, filepath)

        has_origin = cli._run_git(["remote", "get-url", "origin"]).returncode == 0

        if new_status in ("REVIEW", "STAGING", "DONE", "ARCHIVED"):  # noqa: SIM102
            if has_origin:  # noqa: SIM102
                if not _remote_has_branch(cli, branch):
                    _push_task_branch(cli, task_id, branch)


class SecretScanHook(PipelineHook):
    """Fail closed when a promotion scope contains a detected secret."""

    runs_when_forced = True

    def execute(self, cli, task, current_state, new_status, filepath):
        if not (
            (current_state == "STAGING" and new_status == "PR")
            or (current_state == "PROVISIONING" and new_status == "DONE")
        ):
            return

        task_id = str(task.metadata.get("Id", "unknown"))
        scanner = GitleaksScanner(cli.context.main_repo_root)
        try:
            if current_state == "STAGING":
                result = self._scan_task_history(cli, scanner, task)
                scope = "task history"
            else:
                result = self._scan_provisioning_tree(cli, scanner)
                scope = "provisioning tree"
        except GitleaksUnavailable as exc:
            cli.log(
                f"WARNING: Gitleaks scan skipped: {exc.message} "
                "Install it to enable secret scanning."
            )
            return
        except GitleaksError as exc:
            cli.next_step(exc.code, task_id=task_id, detail=exc.message)
            return

        if result.count:
            rules = ", ".join(result.rules)
            self._record_evidence(cli, task, filepath, scope, result)
            cli.next_step(
                "GITLEAKS_SECRET_DETECTED",
                task_id=task_id,
                scope=scope,
                count=result.count,
                rules=rules,
            )

    @staticmethod
    def _record_evidence(cli, task, filepath, scope, result):
        evidence = {
            "scope": scope,
            "finding_count": result.count,
            "rules": list(result.rules),
            "findings": [
                {
                    "rule_id": finding.rule_id,
                    "file": finding.file,
                    "line": finding.line,
                    "fingerprint": finding.fingerprint,
                }
                for finding in result.findings
            ],
        }
        task.metadata["Gitleaks"] = evidence
        cli._atomic_write(filepath, task)

    @staticmethod
    def _scan_task_history(cli, scanner, task):
        default_branch = cli.git.get_default_branch()
        if not default_branch:
            raise GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "The canonical default branch is required for the task history scan.",
            )
        task_id = str(task.metadata.get("Id", ""))
        head_ref = f"{task_id}-STAGING"
        if not cli.git.branch_exists(head_ref):
            head_ref = str(task.metadata.get("Br", ""))
        if not head_ref or not cli.git.branch_exists(head_ref):
            raise GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "The task branch is required for the task history scan.",
            )
        return scanner.scan_range(default_branch, head_ref)

    @staticmethod
    def _scan_provisioning_tree(cli, scanner):
        repo_root = cli.context.main_repo_root
        temp_root = None
        worktree_path = None
        try:
            temp_root, worktree_path = GitleaksScanner.snapshot_tree(
                repo_root, "provisioning"
            )
            return scanner.scan_tree(worktree_path)
        finally:
            if worktree_path:
                cli.git.run(
                    ["worktree", "remove", "--force", worktree_path],
                    cwd=repo_root,
                    check=False,
                )
                cli.git.run(["worktree", "prune"], cwd=repo_root, check=False)
            if temp_root:
                shutil.rmtree(temp_root, ignore_errors=True)


class ProdReadyCheckHook(PipelineHook):
    """Validate the accumulated provisioning merge before advancing main."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if current_state != "PROVISIONING" or new_status != "DONE":
            return

        task_id = str(task.metadata.get("Id", "unknown"))
        default_branch = cli.git.get_default_branch()
        if not default_branch:
            cli.next_step("NO_DEFAULT_BRANCH", task_id=task_id)
            return

        repo_root = cli.context.main_repo_root
        base_ref = f"origin/{default_branch}"
        temp_root = tempfile.mkdtemp(prefix="hammer-prod-check-")
        worktree_path = os.path.join(temp_root, "worktree")
        cleaned = False

        def cleanup():
            nonlocal cleaned
            if cleaned:
                return
            cleaned = True
            cli.git.run(
                ["worktree", "remove", "--force", worktree_path],
                cwd=repo_root,
                check=False,
            )
            cli.git.run(["worktree", "prune"], cwd=repo_root, check=False)
            shutil.rmtree(temp_root, ignore_errors=True)

        lock_dir = task_store_lock_dir(cli.tasks_path)
        os.makedirs(lock_dir, exist_ok=True)
        lock_path = os.path.join(lock_dir, "hammer-prod-check.lock")
        lock_fd = None
        try:
            base = cli.git.fetch_default_branch(default_branch)
            if not base or not cli.git.branch_exists(base_ref, repo_root):
                cli.next_step(
                    "PROD_CHECK_FAILED",
                    task_id=task_id,
                    detail=f"Missing {base_ref}",
                )
                return

            if not cli.git.ensure_pipeline_branch("provisioning", repo_root):
                cli.next_step(
                    "PROD_CHECK_FAILED",
                    task_id=task_id,
                    detail="Could not create provisioning",
                )
                return
            provisioning_sha = cli.git.run(
                ["rev-parse", "provisioning"], cwd=repo_root, check=False
            ).stdout.strip()

            # Fail closed on a dirty default-branch target before the
            # expensive production validation runs: unrelated changes in the
            # default-branch checkout are preserved, never committed here.
            # Gitlink paths (.tasks) are handled by resolve_tasks_gitlink_conflict
            # and are excluded from this check.
            default_branch = cli.git.get_default_branch()
            dirty_paths = cli.git._dirty_tracked_paths(repo_root)
            if dirty_paths:
                whitelist = set(cli.git._default_branch_commit_paths(repo_root))
                whitelist.update(
                    cli.git._default_branch_commit_paths(
                        repo_root, config_ref="provisioning"
                    )
                )
                # Exclude gitlink paths (submodule pointers) — they are resolved
                # by resolve_tasks_gitlink_conflict, not blocked as dirty targets.
                gitlink_paths = cli.git.run(
                    ["ls-files", "--stage"], cwd=repo_root, check=False
                ).stdout
                gitlink_names = {
                    line.split("\t")[-1]
                    for line in gitlink_paths.splitlines()
                    if line.startswith("160000")
                }
                dirty_paths = sorted(set(dirty_paths) - gitlink_names)
                non_whitelisted = sorted(set(dirty_paths) - whitelist)
                if non_whitelisted:
                    cli.next_step(
                        "DIRTY_MERGE_TARGET",
                        task_id=task_id,
                        branch=default_branch,
                        paths=", ".join(non_whitelisted),
                    )
                    return

            if not cli.git.is_ancestor("provisioning", base_ref, repo_root):
                lock_fd = acquire_nonblocking_lock(lock_path)
                if lock_fd is None:
                    cli.next_step(
                        "PROD_CHECK_IN_FLIGHT",
                        task_id=task_id,
                    )
                    return

                add = cli.git.run(
                    ["worktree", "add", "--detach", worktree_path, base],
                    cwd=repo_root,
                    check=False,
                )
                if add.returncode != 0:
                    cli.next_step(
                        "PROD_CHECK_FAILED",
                        task_id=task_id,
                        detail=add.stderr.strip() or "Could not create check worktree",
                    )
                    return

                merge = cli.git.run(
                    [
                        "merge",
                        "--no-ff",
                        "provisioning",
                        "-m",
                        "production check: merge provisioning",
                    ],
                    cwd=worktree_path,
                    check=False,
                )
                if merge.returncode != 0:
                    if cli.git.resolve_tasks_gitlink_conflict(worktree_path):
                        cli.log("Prod check: resolved .tasks gitlink conflict")
                        commit = cli.git.run(
                            ["commit", "--no-edit"],
                            cwd=worktree_path,
                            check=False,
                        )
                        if commit.returncode == 0:
                            merge = commit
                    if merge.returncode != 0:
                        cli.git.run(
                            ["merge", "--abort"], cwd=worktree_path, check=False
                        )
                        cli.next_step(
                            "PROD_CHECK_FAILED",
                            task_id=task_id,
                            detail=merge.stderr.strip() or "Provisioning merge failed",
                        )
                        return

                source_node_modules = os.path.join(repo_root, "node_modules")
                check_node_modules = os.path.join(worktree_path, "node_modules")
                if os.path.isdir(source_node_modules) and not os.path.lexists(
                    check_node_modules
                ):
                    os.symlink(
                        source_node_modules,
                        check_node_modules,
                        target_is_directory=True,
                    )
                    common_dir = cli.git.run(
                        ["rev-parse", "--git-common-dir"],
                        cwd=repo_root,
                        check=False,
                    ).stdout.strip()
                    if common_dir:
                        if not os.path.isabs(common_dir):
                            common_dir = os.path.join(repo_root, common_dir)
                        exclude_path = os.path.join(
                            os.path.abspath(common_dir), "info", "exclude"
                        )
                        os.makedirs(os.path.dirname(exclude_path), exist_ok=True)
                        existing = ""
                        if os.path.exists(exclude_path):
                            with open(exclude_path, encoding="utf-8") as f:
                                existing = f.read()
                        if "node_modules" not in existing.splitlines():
                            with open(exclude_path, "a", encoding="utf-8") as f:
                                if existing and not existing.endswith("\n"):
                                    f.write("\n")
                                f.write("node_modules\n")
                    cli.log(
                        f"Prod check dependencies: {check_node_modules} -> "
                        f"{source_node_modules}"
                    )

                # Symlink worker/node_modules if present (for web worker projects)
                source_worker_node_modules = os.path.join(
                    repo_root, "worker", "node_modules"
                )
                check_worker_node_modules = os.path.join(
                    worktree_path, "worker", "node_modules"
                )
                if os.path.isdir(source_worker_node_modules) and not os.path.lexists(
                    check_worker_node_modules
                ):
                    os.makedirs(
                        os.path.dirname(check_worker_node_modules), exist_ok=True
                    )
                    os.symlink(
                        source_worker_node_modules,
                        check_worker_node_modules,
                        target_is_directory=True,
                    )
                    cli.log(
                        f"Prod check dependencies: {check_worker_node_modules} -> "
                        f"{source_worker_node_modules}"
                    )

                result = cli.run_tool(
                    "all",
                    cwd=worktree_path,
                    script_path=os.path.join(worktree_path, "check.py"),
                )
                if result is not None and getattr(result, "returncode", 0) != 0:
                    cli.next_step(
                        "VALIDATION_FAILED",
                        task_id=task_id,
                        tool="production",
                        msg="Production checks failed on the provisioning merge.",
                    )
                    return

            cleanup()
            with merge_lock(repo_root):
                current_remote = cli.git.fetch_default_branch(default_branch)
                current_local = cli.git.run(
                    ["rev-parse", default_branch], cwd=repo_root, check=False
                ).stdout.strip()
                current_provisioning = cli.git.run(
                    ["rev-parse", "provisioning"], cwd=repo_root, check=False
                ).stdout.strip()
                if (
                    current_remote != base
                    or current_local != base
                    or current_provisioning != provisioning_sha
                ):
                    cli.next_step(
                        "PROD_CHECK_FAILED",
                        task_id=task_id,
                        detail="The validated base or provisioning branch changed",
                    )
                    return

                try:
                    cli.git.merge_branches(
                        "provisioning",
                        default_branch,
                        message=f"[{task_id}] merge: provisioning into {default_branch}",
                        yes=not cli.dev,
                        pull=False,
                        expected_source=provisioning_sha,
                        expected_target=base,
                        tolerate_tasks_gitlink_conflict=True,
                    )
                except PipelineDirtyTarget as exc:
                    cli.next_step(
                        "LOCAL_CHANGES_PRESENT",
                        task_id=task_id,
                        branch=exc.branch,
                        paths=", ".join(exc.paths),
                    )
                    return
                except (PipelineMergeConflict, PipelinePushError) as exc:
                    cli.next_step(
                        "PROD_CHECK_FAILED",
                        task_id=task_id,
                        detail=str(exc),
                    )
                    return
        finally:
            if lock_fd is not None:
                release_lock(lock_fd)
            cleanup()


class PRPatchRefreshHook(PipelineHook):
    """Create the PR patch set that the human approval command signs."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if not (current_state == "STAGING" and new_status == "PR"):
            return

        from .approval import refresh_pr_patches

        refresh_pr_patches(cli, task, filepath)


class ReviewDiffHook(PipelineHook):
    """Ensures file-level diff patches are generated when entering REVIEW."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "REVIEW":
            cli.log(
                f"ReviewDiffHook triggered for task {task.metadata.get('Id')}. Ensuring patches exist."
            )
            cli.log("")
            from .audit import generate_file_patches, get_patch_snapshot

            branch = _task_branch(task, filepath)
            task_id = task.metadata.get("Id")
            if not cli.git.get_default_branch():
                cli.error("NO_DEFAULT_BRANCH", task_id=task_id)

            cli.log(f" for task {task_id}")
            task.metadata["Reviewed"] = False
            task.metadata["Rc"] = ""
            task.metadata["Ap"] = ""
            task.metadata["ApSha256"] = {}
            task.metadata["ApAt"] = None
            task.metadata["ApBase"] = ""
            task.metadata["PatchGenTime"] = datetime.now().timestamp()  # noqa: DTZ005
            reviews_path = os.path.join(filepath, "reviews.json")
            if os.path.exists(reviews_path):
                os.remove(reviews_path)

            final_patches_dir = review_patch_dir(cli, filepath)
            patches = generate_file_patches(
                cli,
                str(task_id),
                filepath,
                branch,
                patches_dir=final_patches_dir,
            )
            cli.log(f"Got {len(patches)} patches")
            task.metadata["PatchFiles"] = [
                {
                    "file": patch["file"],
                    "patch_path": os.path.join(
                        final_patches_dir, os.path.basename(patch["patch_path"])
                    ),
                }
                for patch in patches
            ]
            task.metadata["PatchSnapshot"] = get_patch_snapshot(cli, branch)
            cli._atomic_write(filepath, task)
            cli.log("ReviewDiffHook: patches verified and generated.")


class ArchivedCommitHook(PipelineHook):
    """Commits and pushes the tasks worktree when entering ARCHIVED, then removes the task worktree.

    Finalizes the task: confirms the worktree branch is merged to main before removing
    the worktree, ensuring no work is lost on archive.
    """

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "ARCHIVED":
            task_id = str(task.metadata.get("Id", ""))

            # The push below is only safe if the pushed state is this task's own:
            # a store-wide add would commit every other agent's pending work and
            # then propagate it to origin under this archive's message.
            old_path = os.path.join(
                cli.tasks_path,
                STATE_FOLDERS.get(current_state, current_state),
                os.path.basename(filepath),
            )
            commit_task_paths(
                cli,
                old_path,
                f"Archive [{task.metadata.get('Id')}] {task.metadata.get('Ti')}",
                old_path,
            )
            try:
                cli._push_tasks_branch("tasks", fatal=False)
            except Exception:  # noqa: BLE001, S110
                pass

            # Finalize: confirm worktree branch is merged to main before cleanup
            branch = _task_branch(task, filepath)
            default_branch = cli.git.get_default_branch()
            if branch and not cli.git.is_merged(branch, default_branch):
                cli.error("BRANCH_NOT_MERGED", branch=branch)

            # Archive cleanup: remove the preserved worktree branch once the
            # merge gate has passed and no worktree remains. `doctor --fix`
            # may already have dropped the stale manifest entry (so
            # `has_worktree` is false and `remove_task_worktree` would find no
            # entry), so delete the branch directly rather than relying on the
            # manifest.
            if branch:
                cli.git.run(["branch", "-d", branch], cwd=cli.context.main_repo_root)
                cli.console("worktree", "remove", f"branch {branch} for task {task_id}")


class PostMoveCommitHook(PipelineHook):
    """Store commit for a move.

    This ran before the physical move, where a store-wide 'add -f .' committed
    every agent's pending work under this move's message and left the staged copy
    plus both the old and new task paths uncommitted. move_logic now commits the
    task's old and new paths after the move, so this hook no longer touches the
    store.
    """

    def execute(self, cli, task, current_state, new_status, filepath):
        return


class ValidationPassedMarkHook(PipelineHook):
    """Marks validation_passed (Vp) when entering TESTING or leaving TESTING for other states (except REVIEW)."""

    def execute(self, cli, task, current_state, new_status, filepath):
        updated = False
        if current_state == "PROGRESSING" and new_status == "TESTING":
            cli.console("validate", "pass", "marking validation_passed")
            task.metadata["Vp"] = True
            updated = True

        if current_state == "TESTING" and new_status != "REVIEW":
            task.metadata["Vp"] = True
            updated = True

        if updated:
            cli._atomic_write(filepath, task)


class CleanWorkspaceHook(PipelineHook):
    """Ensures no debug logs or temp files remain in the workspace."""

    def execute(self, cli, task, current_state, new_status, filepath):
        cli.console("clean", "workspace", f"transition to {new_status}")
        # Define patterns to clean
        patterns = [
            "*.log",
            "__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            ".tasks.bak_*",
        ]
        for pattern in patterns:
            cli.console("clean", "pattern", pattern)
            # Only clean in the project root, NOT inside .tasks/review
            cli.git.run(
                [
                    "clean",
                    "-fd",
                    "-e",
                    ".tasks/review",
                    "-e",
                    ".tasks",
                    "-e",
                    ".env",
                    "--",
                    pattern,
                ]
            )


class WorktreeSyncHook(PipelineHook):
    """Canonical task branch/worktree synchronization for mount and pipeline entry."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status != "PROGRESSING":
            return
        task_id = str(task.metadata.get("Id", ""))
        branch = _task_branch(task, filepath)
        worktree_path = self.ensure_worktree(cli, task_id, branch)
        self.synchronize(cli, task_id, branch, worktree_path)

    def ensure_worktree(self, cli, task_id, branch):
        """Create the task branch and worktree when either one is missing."""
        default_branch = cli.git.get_default_branch()
        if not cli.git.worktrees.has_worktree(task_id):
            base_ref = default_branch if default_branch else None
            worktree_path = cli.git.worktrees.create_task_worktree(
                task_id, branch, base_ref=base_ref
            )
            if not worktree_path:
                cli.next_step("WORKTREE_NOT_FOUND", task_id=task_id)
        return cli.git.worktrees.get_worktree_path(task_id)

    def synchronize_before_validation(self, cli, task_id, branch, worktree_path):
        """Synchronize a stale task branch before validation checks run."""
        default_branch = cli.git.get_default_branch()
        merge_source = (
            cli.git.resolve_merge_source(default_branch) if default_branch else None
        )
        if not merge_source:
            return False

        branch_tip = cli.git.run(
            ["rev-parse", branch], cwd=cli.context.main_repo_root
        ).stdout.strip()
        if cli.git.is_ancestor(merge_source, branch_tip, cwd=worktree_path):
            return False

        self.synchronize(cli, task_id, branch, worktree_path)
        return True

    def synchronize(self, cli, task_id, branch, worktree_path):
        """Synchronize a worktree from local main without touching local work."""
        cli.console("worktree", "sync", branch)
        default_branch = cli.git.get_default_branch()
        if not default_branch:
            cli.console("worktree", "sync", "skipped (no canonical 'main')")
            return

        merge_source = cli.git.resolve_merge_source(default_branch)
        if not merge_source:
            cli.console("worktree", "sync", "skipped (no canonical 'main' ref)")
            return

        local_commit = cli.git.run(
            ["rev-parse", default_branch], cwd=cli.context.main_repo_root
        ).stdout.strip()
        local, remote, diverged = cli.git.main_branch_divergence(default_branch)
        if diverged and not cli.dev:
            cli.next_step(
                "WORKTREE_MAIN_DIVERGED",
                task_id=task_id,
                branch=branch,
                default=default_branch,
                local=local,
                remote=remote,
            )

        clean_source = cli.git.tasks_free_commit(merge_source)
        if not clean_source:
            cli.next_step(
                "WORKTREE_SYNC_CONFLICT",
                task_id=task_id,
                branch=branch,
                default=default_branch,
                local_commit=local_commit,
                paths=".tasks",
                worktree_path=worktree_path,
            )
        conflicts = cli.git.conflicting_files(worktree_path, clean_source)
        local_paths = cli.git.uncommitted_files(worktree_path)
        if conflicts:
            cli.next_step(
                "WORKTREE_SYNC_CONFLICT",
                task_id=task_id,
                branch=branch,
                default=default_branch,
                local_commit=local_commit,
                paths=", ".join(conflicts),
                worktree_path=worktree_path,
            )
        if local_paths:
            cli.next_step(
                "WORKTREE_LOCAL_WORK",
                task_id=task_id,
                branch=branch,
                default=default_branch,
                local_commit=local_commit,
                paths=", ".join(local_paths),
                worktree_path=worktree_path,
            )

        try:
            merged_source = cli.git.sync_worktree(
                worktree_path,
                default_branch,
                branch,
                merge_source=clean_source,
            )
        except PipelineMergeConflict as e:
            cli.next_step(
                "WORKTREE_SYNC_CONFLICT",
                task_id=task_id,
                branch=e.branch,
                default=e.default,
                local_commit=local_commit,
                paths="unknown",
                worktree_path=worktree_path,
            )

        if not merged_source:
            cli.console("worktree", "sync", "skipped (no canonical 'main' ref)")
            return
        cli.console("worktree", "sync", "complete")


class MainBranchProtectionHook(PipelineHook):
    """Prevents transitions if the user is working directly on the main branch or outside a task worktree."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if cli.dev:
            return
        if new_status in ["PROGRESSING", "TESTING", "REVIEW", "STAGING", "DONE"]:
            current_branch = cli.git.get_current_branch()
            default_branch = cli.git.get_default_branch()

            if current_branch == default_branch:
                # Allow transitions from default branch if the task has its own branch —
                # the pipeline engine handles worktree context internally
                task_branch = _task_branch(task, filepath)
                if not task_branch:
                    cli.error(
                        "MAIN_BRANCH_PROTECTION",
                        new_status=new_status,
                        default_branch=default_branch,
                    )

            if not cli.git.worktrees.is_in_task_worktree():
                task_id = str(task.metadata.get("Id", ""))
                branch = _task_branch(task, filepath)
                cli.log(
                    f"WARN: Not in a task worktree for task {task_id}. "
                    f"Run 'tasks mount {task_id}' to mount worktree '{branch}'."
                )


class ProgressUpdateHook(PipelineHook):
    """Enforces that progress notes have been updated before exiting PROGRESSING."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "REJECTED":
            return
        if current_state == "PROGRESSING" and new_status != "PROGRESSING":
            progress_path = os.path.join(filepath, "progress.md")
            current_path = os.path.join(filepath, CURRENT_TASK_FILENAME)

            # Use progress.md if it exists, otherwise current-task.md
            progress_file = progress_path
            if not os.path.exists(progress_file):
                progress_file = current_path

            if not os.path.exists(progress_file):
                cli.error(
                    f"No progress tracking file found (checked {progress_path} and {current_path})."
                )

            # Get last commit version of the file
            git_res = cli.git.run(
                ["show", f"HEAD:{os.path.relpath(progress_file, cli.tasks_path)}"],
                capture=True,
            )

            if git_res.returncode == 0:
                last_content = git_res.stdout.strip()
                with open(progress_file, "r") as f:
                    current_content = f.read().strip()

                if last_content == current_content:
                    cli.next_step(
                        "NO_PROGRESS_UPDATE",
                        progress_path=progress_path,
                        current_path=current_path,
                    )


class WorktreeSyncOnExitTestingHook(PipelineHook):
    """Detect and merge missing commit during exit TESTING via worktree."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if current_state == "TESTING" and new_status != "TESTING":
            task_id = str(task.metadata.get("Id", ""))
            branch = _task_branch(task, filepath)

            default_branch = cli.git.get_default_branch()
            if not default_branch:
                cli.console("worktree", "check", "skipped (no canonical 'main')")
                return
            cli.console("worktree", "check", "divergence")
            res = cli.git.run(
                ["rev-list", f"{default_branch}..{branch}", "--count"],
                cwd=cli.context.main_repo_root,
            )
            if res.stdout.strip() != "0":
                cli.console("worktree", "merge", "missing commit")
                wt_path = cli.git.worktrees.get_worktree_path(task_id)
                cwd = wt_path if wt_path and os.path.exists(wt_path) else cli.root
                cli.git.run(["merge", default_branch], cwd=cwd)


class CleanupReviewArtifactsHook(PipelineHook):
    """Clears review artifacts (patches, audit files, Rc flag) when moving back to early states."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status in ["BACKLOG", "READY", "PROGRESSING"]:
            # 1. Clear patches directory
            patches_dir = review_patch_dir(cli, filepath)
            if os.path.exists(patches_dir):
                cli.log(f"DEBUG: Cleaning up patches directory: {patches_dir}")
                shutil.rmtree(patches_dir)

            # 2. Clear audit file
            audit_path = review_audit_path(cli, filepath)
            if os.path.exists(audit_path):
                cli.log(f"DEBUG: Cleaning up audit file: {audit_path}")
                os.remove(audit_path)

            # 3. Clear verification proof and internal audit hash in task folder
            proof_path = os.path.join(filepath, "verification_proof.log")
            if os.path.exists(proof_path):
                cli.log(f"DEBUG: Cleaning up verification proof: {proof_path}")
                os.remove(proof_path)

            reviews_path = os.path.join(filepath, "reviews.json")
            if os.path.exists(reviews_path):
                cli.log(f"DEBUG: Clearing review receipts: {reviews_path}")
                os.remove(reviews_path)

            hash_path = os.path.join(filepath, ".audit_hash")
            if os.path.exists(hash_path):
                cli.log(f"DEBUG: Cleaning up audit hash: {hash_path}")
                os.remove(hash_path)

            # 4. Clear Regression Check (Rc) and Verification Passed (Vp) flags
            task.metadata["Rc"] = ""
            task.metadata["Vp"] = False
            task.metadata["Ap"] = ""
            task.metadata["ApSha256"] = {}
            task.metadata["ApAt"] = None
            task.metadata["ApBase"] = ""

            # Update the task file
            cli._atomic_write(filepath, task)


class VerifyArtifactsHook(PipelineHook):
    """Proactively verifies that artifacts tracked in metadata exist on disk."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status in ["STAGING", "DONE"]:
            patch_files = task.metadata.get("PatchFiles", [])
            task_id = task.metadata.get("Id")

            # Check if all patches exist
            missing_patches = False
            for patch_info in patch_files:
                if not os.path.exists(patch_info.get("patch_path", "")):
                    missing_patches = True
                    break

            if missing_patches:
                cli.log(
                    f"DEBUG: Artifacts missing for task {task_id}. Re-generating patches."
                )
                from .audit import generate_file_patches

                branch = _task_branch(task, filepath)

                # Regenerate all patches
                new_patches = generate_file_patches(cli, str(task_id), filepath, branch)

                # Update task metadata
                task.metadata["PatchFiles"] = new_patches
                cli._atomic_write(filepath, task)
                cli.log("DEBUG: Artifacts re-generated successfully.")


class WorktreeExistsHook(PipelineHook):
    """Checks if the task worktree exists; if not, moves back to PROGRESSING."""

    def execute(self, cli, task, current_state, new_status, filepath):
        task_id = str(task.metadata.get("Id", ""))
        branch = _task_branch(task, filepath)
        if not branch:
            return

        has_worktree = cli.git.worktrees.has_worktree(task_id)
        branch_exists = (
            cli.git.run(
                ["rev-parse", "--verify", branch],
                cwd=cli.context.main_repo_root,
                check=False,
            ).returncode
            == 0
        )

        if not has_worktree and not branch_exists:
            cli.log(f"Worktree {branch} missing. Auto-demoting to PROGRESSING.")

            cleanup = CleanupReviewArtifactsHook()
            cleanup.execute(cli, task, new_status, "PROGRESSING", filepath)

            cli.move(task.metadata.get("Id"), "PROGRESSING")

            cli.next_step("WORKTREE_MISSING_AUTO_DEMOTED", branch=branch)


class DoneAtHook(PipelineHook):
    """Records the timestamp when a task reaches DONE state."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "DONE" and not task.metadata.get("DoneAt"):
            task.metadata["DoneAt"] = datetime.now().timestamp()  # noqa: DTZ005
            cli._atomic_write(filepath, task)


class AutoArchiveHook(PipelineHook):
    """Automatically moves a task from DONE to ARCHIVED after the grace period."""

    def execute(self, cli, task, current_state, new_status, filepath):
        if new_status == "DONE":
            done_at = task.metadata.get("DoneAt")
            if not done_at:
                return

            elapsed = datetime.now().timestamp() - done_at  # noqa: DTZ005

            if elapsed >= AUTO_CLEANUP_GRACE_PERIOD_SECONDS:
                cli.log(
                    f"Grace period expired for task {task.metadata.get('Id')}. Archiving..."
                )
                cli._move_logic(
                    task.metadata.get("Id"), "ARCHIVED", force=True, yes=True
                )
