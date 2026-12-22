import os
import shutil
import subprocess
import tempfile

from .cli_errors import (
    PipelineBranchMissing,
    PipelineDirtyWorktree,
    PipelineMergeConflict,
    PipelineWorktreeConflict,
)
from .constants import DEFAULT_BRANCH, WORKTREE_STAGES
from .utils import merge_lock, require_task_metadata


class GitService:
    """
    Service for handling all git operations.
    Aware of worktree boundaries through ProjectContext.
    """

    def __init__(self, context, logger=None):
        self.context = context
        self.logger = logger
        self._worktree_manager = None

    @property
    def worktrees(self):
        if self._worktree_manager is None:
            from .worktree_manager import WorktreeManager

            self._worktree_manager = WorktreeManager(
                self.context, self, logger=self.logger
            )
        return self._worktree_manager

    def log(self, message: str):
        if self.logger:
            self.logger.log(message)

    def run(
        self,
        args: list[str],
        cwd: str | None = None,
        capture: bool = True,
        check: bool = False,
        log_success: bool = True,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        """Run a git command."""
        cwd = cwd or self.context.repo_root
        command_env = os.environ.copy()
        command_env["HAMMER_INTERNAL_CALL"] = (
            "1"  # exemption for hammer's own merge promotions (pre-merge-commit hook)
        )
        if env:
            command_env.update(env)
        result = subprocess.run(  # noqa: PLW1510
            ["git"] + args,
            cwd=cwd,
            capture_output=capture,
            text=True,
            env=command_env,
        )

        if check and result.returncode != 0:
            raise subprocess.CalledProcessError(
                result.returncode,
                result.args,
                output=result.stdout,
                stderr=result.stderr,
            )

        if result.returncode == 0 and log_success:
            self._handle_command_logging(args)

        return result

    def _handle_command_logging(self, args: list[str]):
        """Standardized logging for common git operations."""
        if not args:
            return
        cmd = args[0]
        if cmd == "checkout":
            branch = args[-1]
            if "-b" in args:
                self.log(f"Git: Created and switched to branch '{branch}'")
            else:
                self.log(f"Git: Switched to branch '{branch}'")
        elif cmd == "commit":
            msg = ""
            if "-m" in args:
                idx = args.index("-m")
                msg = f": {args[idx + 1]}"
            self.log(f"Git: Committed changes{msg}")
        elif cmd == "push":
            remote = args[1] if len(args) > 1 else ""
            branch = args[2] if len(args) > 2 else ""
            self.log(f"Git: Pushed {branch} to {remote}")
        elif cmd == "branch" and ("-d" in args or "-D" in args):
            branch = args[-1]
            self.log(f"Git: Deleted branch '{branch}'")
        elif cmd == "merge":
            self.log(f"Git: Merged '{args[-1]}'")
        elif cmd == "worktree" and "add" in args:
            # Handles both `add <path> <branch>` and `add -b <branch> <path>`
            self.log(f"Git: Added worktree at '{args[-1]}'")
        elif cmd == "worktree" and ("remove" in args or "prune" in args):
            action = "Removed" if "remove" in args else "Pruned"
            target = args[-1]
            self.log(f"Git: {action} worktree at '{target}'")

    def get_current_branch(self):
        result = self.run(["rev-parse", "--abbrev-ref", "HEAD"])
        return result.stdout.strip()

    def get_default_branch(self) -> str | None:
        """Return the canonical local ``main`` branch when it exists."""
        result = self.run(
            ["rev-parse", "--verify", DEFAULT_BRANCH],
            cwd=self.context.main_repo_root,
        )
        return DEFAULT_BRANCH if result.returncode == 0 else None

    def is_ancestor(self, source: str, target: str, cwd: str | None = None) -> bool:
        """True when source is reachable from target."""
        result = self.run(
            ["merge-base", "--is-ancestor", source, target],
            cwd=cwd or self.context.main_repo_root,
        )
        return result.returncode == 0

    def is_merged(
        self, branch: str, target: str | None = None, cwd: str | None = None
    ) -> bool:
        cwd = cwd or self.context.main_repo_root
        if target is None:
            target = self.get_default_branch()
            if not target:
                # Without canonical 'main' there is nothing a branch could be
                # merged into, so "merged" cannot be proven.
                return False
        if self.context.dev:
            # A dev repo never pushes, so its origin is only a snapshot of the
            # repo it was cloned from: local merges are the only truth here.
            target_ref = target
        else:
            # 1. Proactively refresh all remote references to avoid stale state
            self.run(["fetch", "--all"], cwd=cwd)

        # 2. Task and stage refs must exist locally.
        res = self.run(["rev-parse", "--verify", branch], cwd=cwd)
        if res.returncode != 0:
            return False

        # 3. Check ancestry against the remote target, falling back to the
        # canonical local target when the remote ref is unavailable.
        if not self.context.dev:
            target_ref = f"origin/{target}"
            if self.run(["rev-parse", "--verify", target_ref], cwd=cwd).returncode != 0:
                target_ref = target

        res = self.run(
            ["merge-base", "--is-ancestor", branch, target_ref],
            cwd=cwd,
        )
        return res.returncode == 0

    def is_already_merged_completion(self, branch: str, target: str, task) -> bool:
        """True when a DONE task's work and resolved source are already on target."""
        parts = getattr(task, "parts", {})
        if not (parts.get("commits") or "").strip():
            return False
        if not self.is_merged(branch, target):
            return False
        source = "staging" if self.branch_exists("staging") else branch
        return self.is_merged(source, target)

    def check_main_divergence(self):
        """Check if the default branch has diverged from its remote.

        Returns (synced, local_sha, remote_sha). True if local is ancestor of remote
        (fast-forward possible) or equal. False only if they have diverged (neither
        is ancestor of the other).
        """
        default = self.get_default_branch()
        if not default:
            return True, None, None
        self.run(["fetch", "origin"])
        local_res = self.run(["rev-parse", default])
        remote_res = self.run(["rev-parse", f"origin/{default}"])
        if local_res.returncode != 0 or remote_res.returncode != 0:
            return True, None, None
        local = local_res.stdout.strip()
        remote = remote_res.stdout.strip()
        if local == remote:
            return True, local, remote
        # Check if local is ancestor of remote (local behind, needs fast-forward)
        local_ancestor = self.run(
            ["merge-base", "--is-ancestor", local, remote],
            check=False,
        )
        if local_ancestor.returncode == 0:
            return True, local, remote  # local behind remote, OK
        # Check if remote is ancestor of local (local ahead, OK - we have commits to push)
        remote_ancestor = self.run(
            ["merge-base", "--is-ancestor", remote, local],
            check=False,
        )
        if remote_ancestor.returncode == 0:
            return True, local, remote  # local ahead of remote, OK
        # Neither is ancestor of the other = true divergence
        return False, local, remote

    def generate_review_diff(self, task_path: str, branch: str) -> str:
        """Generate a unified diff patch for the task branch against main including unstaged changes."""
        from .review_paths import review_diff_path

        diff_path = review_diff_path(self.context, task_path)
        os.makedirs(os.path.dirname(diff_path), exist_ok=True)
        task_id = os.path.basename(task_path)

        self.log(
            f"[DEBUG] Generating review diff: task_id={task_id}, branch='{branch}'"
        )

        default_branch = self.get_default_branch()
        main_sha = None
        try:
            main_sha = self.run(["rev-parse", default_branch]).stdout.strip()
        except Exception:  # noqa: BLE001
            main_sha = None

        diff_content = ""

        if main_sha:
            result = self.run(["diff", f"{default_branch}...{branch}"])
            if result.returncode == 0 and result.stdout.strip():
                diff_content += result.stdout

        # Get unstaged working tree changes
        result = self.run(["diff", "--patch"])
        if result.returncode == 0 and result.stdout:
            if diff_content and not diff_content.endswith("\n"):
                diff_content += "\n"
            diff_content += result.stdout

        # Get staged changes
        result = self.run(["diff", "--cached", "--patch"])
        if result.returncode == 0 and result.stdout:
            if diff_content and not diff_content.endswith("\n"):
                diff_content += "\n"
            diff_content += f"# Staged changes:\n{result.stdout}"

        with open(diff_path, "w", encoding="utf-8") as f:
            f.write(diff_content or "# No changes detected\n")

        self.log(f"Regression diff generated at {diff_path}")
        return diff_path

    def dev_push_allowed(self) -> bool:
        """True only when a dev push targets a remote the store was deliberately
        given. The parent repo's own remote - or no remote, where the fallback
        would add it - is production and stays off limits in dev mode."""
        if not self.context.dev:
            return True
        parent = self.run(["remote", "get-url", "origin"], cwd=self.context.repo_root)
        parent_url = parent.stdout.strip() if parent.returncode == 0 else ""
        store = self.run(["remote", "get-url", "origin"], cwd=self.context.tasks_path)
        store_url = store.stdout.strip() if store.returncode == 0 else ""
        if not store_url or store_url == parent_url:
            return False
        # A dev store cloned for init points at its own throwaway repo; pushing
        # there is pointless, and counting it as deliberate would weaken the
        # "dev does not push" contract the isolation tests pin.
        dev_repo = os.path.abspath(self.context.tasks_path) + "-repo"
        return os.path.realpath(store_url) != os.path.realpath(dev_repo)

    def push_tasks_branch(self, branch="tasks", fatal=True):
        """Internal: push current .tasks worktree branch to remote."""
        tasks_path = self.context.tasks_path
        if self.context.dev and not self.dev_push_allowed():
            # The parent repo's refs, or no remote at all (where the fallback
            # below would wire the store to the parent's remote), are production.
            self.log("Dev mode: push to remote skipped (throwaway store).")
            return {"branch": branch, "remote": None}
        if not os.path.exists(tasks_path):
            msg = "Tasks not initialized."
            if fatal and self.logger:
                self.logger.error(msg)
            return None

        remotes = self.run(["remote", "-v"], cwd=tasks_path)
        self.log(f"DEBUG: Remotes stdout in {tasks_path}: '{remotes.stdout}'")
        if not remotes.stdout.strip():
            parent_remote = self.run(
                ["remote", "get-url", "origin"], cwd=self.context.repo_root
            )
            if parent_remote.returncode == 0 and parent_remote.stdout.strip():
                remote_url = parent_remote.stdout.strip()
                self.log(
                    f"DEBUG: Adding parent remote '{remote_url}' to .tasks for sync"
                )
                self.run(["remote", "add", "origin", remote_url], cwd=tasks_path)
            else:
                self.log("No remote configured - skipping push (local-only mode)")
                return {"branch": branch, "remote": None}

        self.run(["fetch", "origin"], cwd=tasks_path)
        current = self.run(
            ["rev-parse", "--abbrev-ref", "HEAD"], cwd=tasks_path
        ).stdout.strip()
        merge_base = self.run(
            ["merge-base", current, f"origin/{branch}"], cwd=tasks_path
        )
        if merge_base.returncode == 0:
            head = self.run(["rev-parse", current], cwd=tasks_path).stdout.strip()
            remote_head = self.run(
                ["rev-parse", f"origin/{branch}"], cwd=tasks_path
            ).stdout.strip()
            if head != remote_head:
                self.run(
                    [
                        "merge",
                        f"origin/{branch}",
                        "-m",
                        "sync: merge remote tasks branch",
                    ],
                    cwd=tasks_path,
                )

        push_result = self.run(
            ["push", "-u", "origin", f"{current}:refs/heads/{branch}"], cwd=tasks_path
        )

        if push_result.returncode != 0:
            msg = f"Failed to push .tasks worktree to remote: {push_result.stderr}"
            if fatal and self.logger:
                self.logger.error(msg)
            else:
                self.log(f"Warning: {msg}")
            return None

        self.log(f"Pushed .tasks ({current}) to origin/{branch}")
        return {"branch": branch, "remote": "origin", "from_branch": current}

    def get_next_logical_state(self, current_state: str) -> str | None:
        """Map a task's current state to its next logical promotion target."""
        from .constants import PIPELINE_STAGES

        if current_state not in PIPELINE_STAGES:
            return None
        idx = PIPELINE_STAGES.index(current_state)
        if idx + 1 < len(PIPELINE_STAGES):
            return PIPELINE_STAGES[idx + 1]
        return None

    def sync_pipeline(self, yes=False):
        """Sync all pipeline branches: testing -> staging -> default branch."""
        self.log("Syncing pipeline branches...")
        target = self.get_default_branch()
        if not target:
            self.log("Skipping pipeline sync: no canonical 'main' branch exists.")
            return
        # logic from repo sync
        self.merge_branches("testing", "staging", yes=yes)
        self.merge_branches("staging", target, yes=yes)

    def ensure_pipeline_branch(self, name: str, cwd: str | None = None) -> bool:
        """Create a missing local pipeline branch from its canonical base."""
        cwd = cwd or self.context.main_repo_root
        if self.branch_exists(name, cwd):
            return True

        default_branch = self.get_default_branch()
        bases = {
            "testing": default_branch,
            "staging": "testing",
            "provisioning": default_branch,
        }
        base = bases.get(name)
        if not base or not self.branch_exists(base, cwd):
            return False

        result = self.run(["branch", name, base], cwd=cwd)
        if result.returncode == 0:
            self.log(f"Recreated missing pipeline branch '{name}' from '{base}'.")
            return True
        return False

    def guard_branch(self, branch: str, cwd: str | None = None) -> list[dict]:
        """Fail closed when guard finds an integrity violation for a branch."""
        from .guard_engine import GuardEngine, GuardUnavailable, task_id_of

        task_id = task_id_of(branch)
        if task_id is None:
            return []
        repo_root = cwd or self.context.main_repo_root
        engine = GuardEngine(
            repo_root=repo_root,
            tasks_path=self.context.tasks_path,
            dev=self.context.dev,
            cwd=repo_root,
        )
        try:
            findings = engine.verdict(task_id, branch=branch)
        except GuardUnavailable as exc:
            from .cli_errors import PipelineGuardRejected

            raise PipelineGuardRejected(
                branch, "GUARD_UNAVAILABLE", task_id, str(exc)
            ) from exc
        if findings:
            from .cli_errors import PipelineGuardRejected

            finding = findings[0]
            raise PipelineGuardRejected(
                branch, finding["code"], task_id, finding["detail"]
            )
        return findings

    def _dirty_tracked_paths(self, repo_root: str) -> list[str]:
        """Return tracked paths with staged or unstaged local changes."""
        paths: set[str] = set()
        for args in (
            ["diff", "--name-only", "-z", "--no-renames"],
            ["diff", "--cached", "--name-only", "-z", "--no-renames"],
        ):
            result = self.run([*args, "--"], cwd=repo_root, check=False)
            if result.returncode == 0:
                paths.update(path for path in result.stdout.split("\0") if path)
        return sorted(paths)

    def _default_branch_commit_paths(
        self, repo_root: str, config_ref: str | None = None
    ) -> list[str]:
        """Load configured paths that may be explicitly committed before merge."""
        from .commit_whitelist import (
            WhitelistConfigError,
            load_default_branch_commit_paths,
        )

        try:
            return load_default_branch_commit_paths(repo_root, config_ref)
        except WhitelistConfigError as exc:
            from .cli_errors import PipelineMergeConflict

            raise PipelineMergeConflict("default-branch", "main", [str(exc)]) from exc

    def _incoming_merge_paths(
        self, src: str, target: str, repo_root: str
    ) -> list[str] | None:
        """Return source-side paths that the merge into target would introduce."""
        result = self.run(
            ["diff", "--name-only", "-z", "--no-renames", f"{target}...{src}"],
            cwd=repo_root,
            check=False,
        )
        if result.returncode != 0:
            return None
        return [path for path in result.stdout.split("\0") if path]

    def merge_branches(
        self,
        src: str,
        target: str,
        message: str | None = None,
        yes=False,
        cwd: str | None = None,
        pull: bool = True,
        expected_source: str | None = None,
        expected_target: str | None = None,
    ):
        """Robustly merge one branch into another with pull/push orchestration.

        Shared pipeline merges run from the main repo root. Task-local stage
        merges pass their task worktree as ``cwd`` so another agent's checkout
        is never changed.
        """
        with merge_lock(self.context.main_repo_root):
            return self._merge_branches_locked(
                src,
                target,
                message,
                yes,
                cwd,
                pull,
                expected_source,
                expected_target,
            )

    def _merge_branches_locked(
        self,
        src: str,
        target: str,
        message: str | None = None,
        yes=False,
        cwd: str | None = None,
        pull: bool = True,
        expected_source: str | None = None,
        expected_target: str | None = None,
    ):
        repo_root = cwd or self.context.main_repo_root

        # 1. Ensure src and target exist
        if not self.branch_exists(src, repo_root):
            raise PipelineBranchMissing(src)
        if not self.branch_exists(target, repo_root):
            raise PipelineBranchMissing(target)

        # 2. A shared checkout may contain tracked edits. Only configured
        # default-branch paths may remain dirty; all other paths fail closed.
        preserve_dirty_target = False
        dirty_paths: list[str] = []
        incoming_paths: list[str] = []
        if os.path.realpath(repo_root) == os.path.realpath(self.context.main_repo_root):
            dirty_paths = self._dirty_tracked_paths(repo_root)
            if dirty_paths:
                whitelist = set(self._default_branch_commit_paths(repo_root))
                whitelist.update(
                    self._default_branch_commit_paths(repo_root, config_ref=src)
                )
                non_whitelisted = sorted(set(dirty_paths) - whitelist)
                if non_whitelisted:
                    from .cli_errors import PipelineDirtyTarget

                    raise PipelineDirtyTarget(target, non_whitelisted)
                current = self.run(
                    ["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root
                ).stdout.strip()
                preserve_dirty_target = (
                    src == "provisioning"
                    and target == self.get_default_branch()
                    and current == target
                    and not pull
                )
                if not preserve_dirty_target:
                    from .cli_errors import PipelineDirtyTarget

                    raise PipelineDirtyTarget(target, dirty_paths)
                incoming = self._incoming_merge_paths(src, target, repo_root)
                if incoming is None:
                    from .cli_errors import PipelineMergeConflict

                    raise PipelineMergeConflict(src, target)
                incoming_paths = incoming
                overlap = sorted(set(dirty_paths).intersection(incoming_paths))
                if overlap:
                    from .cli_errors import PipelineDirtyTarget

                    raise PipelineDirtyTarget(target, overlap)

        # 3. Checkout target
        checkout = self.run(["checkout", target], cwd=repo_root)
        if checkout.returncode != 0:
            raise PipelineBranchMissing(target)

        # 4. Pull latest unless the caller validated an exact target commit.
        if pull:
            self.run(["pull", "origin", target], cwd=repo_root, check=False)

        if expected_target:
            actual_target = self.run(
                ["rev-parse", target], cwd=repo_root, check=False
            ).stdout.strip()
            if actual_target != expected_target:
                from .cli_errors import PipelineMergeConflict

                raise PipelineMergeConflict(src, target)

        if expected_source:
            actual_source = self.run(
                ["rev-parse", src], cwd=repo_root, check=False
            ).stdout.strip()
            if actual_source != expected_source:
                from .cli_errors import PipelineMergeConflict

                raise PipelineMergeConflict(src, target)

        # 5. Refuse a source whose task identity fails the integrity guard.
        self.guard_branch(src, cwd=repo_root)

        before = self.run(["rev-parse", target], cwd=repo_root).stdout.strip()

        # 6. Merge
        msg = message or f"merge: {src} into {target}"
        self.log(f"Merging {src} -> {target}...")
        merge_env = None
        temporary_index_dir = None
        try:
            if preserve_dirty_target:
                temporary_index_dir = tempfile.mkdtemp(prefix="hammer-merge-index-")
                temporary_index = os.path.join(temporary_index_dir, "index")
                read_tree = self.run(
                    ["read-tree", target],
                    cwd=repo_root,
                    env={"GIT_INDEX_FILE": temporary_index},
                    check=False,
                )
                if read_tree.returncode != 0:
                    from .cli_errors import PipelineMergeConflict

                    raise PipelineMergeConflict(src, target)
                merge_env = {"GIT_INDEX_FILE": temporary_index}
            merge_res = self.run(
                ["merge", "--no-ff", src, "-m", msg],
                cwd=repo_root,
                env=merge_env,
                log_success=False,
            )

            if merge_res.returncode != 0:
                # Abort leaves no conflict markers and no in-progress merge for the
                # next command to trip over, then the caller reports MERGE_CONFLICT.
                self.run(
                    ["merge", "--abort"],
                    cwd=repo_root,
                    env=merge_env,
                    check=False,
                )
                from .cli_errors import PipelineMergeConflict

                raise PipelineMergeConflict(src, target)

            after = self.run(["rev-parse", target], cwd=repo_root).stdout.strip()
            if preserve_dirty_target and after != before:
                # The temporary-index merge updated the branch but not the user's
                # real index. Synchronize only incoming paths; dirty paths remain
                # staged or unstaged exactly as the user left them.
                sync_paths = [
                    path for path in incoming_paths if path not in dirty_paths
                ]
                if sync_paths:
                    reset = self.run(
                        ["reset", "--quiet", target, "--", *sync_paths],
                        cwd=repo_root,
                        check=False,
                    )
                    if reset.returncode != 0:
                        from .cli_errors import PipelineMergeConflict

                        raise PipelineMergeConflict(src, target)
        finally:
            if temporary_index_dir:
                shutil.rmtree(temporary_index_dir, ignore_errors=True)
        created_commit = before != after
        if created_commit:
            self.log(f"Git: Merged '{src}' into '{target}'")
        else:
            self.log(f"Git: Already up to date: '{src}' is in '{target}'")

        # 7. Push if confirmed (never in dev: the dev repo's origin is the real repo)
        if yes and not self.context.dev:
            from .cli_errors import PipelinePushError

            remote = self.run(["remote"], cwd=repo_root)
            if "origin" not in remote.stdout.split():
                if target == self.get_default_branch():
                    raise PipelinePushError(
                        target,
                        "No 'origin' remote is configured; the merge was not published.",
                    )
            else:
                push = self.run(["push", "origin", target], cwd=repo_root)
                if push.returncode != 0:
                    remote_head = ""
                    fetch = self.run(
                        ["fetch", "origin", target], cwd=repo_root, check=False
                    )
                    if fetch.returncode == 0:
                        fetched = self.run(
                            ["rev-parse", "FETCH_HEAD"], cwd=repo_root, check=False
                        )
                        if fetched.returncode == 0:
                            remote_head = fetched.stdout.strip()
                    reset_to = before
                    if remote_head:
                        ancestor = self.run(
                            ["merge-base", "--is-ancestor", before, remote_head],
                            cwd=repo_root,
                            check=False,
                        )
                        if ancestor.returncode == 0:
                            reset_to = remote_head
                    reset = self.run(
                        ["reset", "--keep", reset_to],
                        cwd=repo_root,
                        check=False,
                    )
                    if reset.returncode != 0:
                        raise PipelinePushError(target, reset.stderr)
                    raise PipelinePushError(target, push.stderr)

        return {"created_commit": created_commit, "skipped": False}

    def branch_exists(self, name: str, cwd: str | None = None) -> bool:
        return (
            self.run(["rev-parse", "--verify", name], cwd=cwd, check=False).returncode
            == 0
        )

    def ref_tracks_tasks(self, ref: str) -> bool:
        """True when a ref's tree contains the central task store."""
        result = self.run(
            ["ls-tree", "-r", "--name-only", ref, "--", ".tasks"],
            cwd=self.context.main_repo_root,
            check=False,
        )
        return result.returncode == 0 and bool(result.stdout.strip())

    def tasks_free_commit(
        self, base_ref: str, message: str = "hammer: exclude task store"
    ) -> str | None:
        """Return a commit with .tasks removed, or the base when it is clean."""
        base = self.run(
            ["rev-parse", f"{base_ref}^{{commit}}"],
            cwd=self.context.main_repo_root,
            check=False,
        )
        if base.returncode != 0:
            return None
        base_commit = base.stdout.strip()
        if not self.ref_tracks_tasks(base_commit):
            return base_commit

        with tempfile.TemporaryDirectory(prefix="hammer-tasks-index-") as temp_dir:
            index_path = os.path.join(temp_dir, "index")
            env = {"GIT_INDEX_FILE": index_path}
            read = self.run(
                ["read-tree", base_commit],
                cwd=self.context.main_repo_root,
                env=env,
                check=False,
            )
            if read.returncode != 0:
                return None
            paths = self.run(
                ["ls-files", "-z", "--", ".tasks"],
                cwd=self.context.main_repo_root,
                env=env,
                check=False,
            )
            if paths.returncode != 0:
                return None
            tracked_paths = [path for path in paths.stdout.split("\0") if path]
            if tracked_paths:
                remove = self.run(
                    ["update-index", "--force-remove", "--", *tracked_paths],
                    cwd=self.context.main_repo_root,
                    env=env,
                    check=False,
                )
                if remove.returncode != 0:
                    return None
            tree = self.run(
                ["write-tree"],
                cwd=self.context.main_repo_root,
                env=env,
                check=False,
            )
            if tree.returncode != 0:
                return None
            commit = self.run(
                [
                    "commit-tree",
                    tree.stdout.strip(),
                    "-p",
                    base_commit,
                    "-m",
                    message,
                ],
                cwd=self.context.main_repo_root,
                env=env,
                check=False,
            )
            if commit.returncode != 0:
                return None
            return commit.stdout.strip()

    def trees_equal(self, source: str, target: str) -> bool:
        """True when two refs resolve to the same tree object."""
        source_tree = self.run(["rev-parse", f"{source}^{{tree}}"], check=False)
        target_tree = self.run(["rev-parse", f"{target}^{{tree}}"], check=False)
        return (
            source_tree.returncode == 0
            and target_tree.returncode == 0
            and source_tree.stdout.strip() == target_tree.stdout.strip()
        )

    def differing_paths(self, source: str, target: str, paths: list[str]) -> list[str]:
        """Return task-owned paths whose content differs between two refs."""
        if not paths:
            return []
        result = self.run(
            ["diff", "--name-only", source, target, "--", *paths],
            check=False,
        )
        if result.returncode != 0:
            return list(paths)
        return [path for path in result.stdout.splitlines() if path]

    def resolve_merge_source(self, default_branch: str) -> str | None:
        """Return the canonical local default branch when it exists."""
        repo_root = self.context.main_repo_root
        if self.branch_exists(default_branch, repo_root):
            return default_branch
        return None

    def fetch_default_branch(self, default_branch: str) -> str | None:
        """Fetch only origin/<default> and return its commit when available."""
        repo_root = self.context.main_repo_root
        fetch = self.run(
            ["fetch", "origin", default_branch], cwd=repo_root, check=False
        )
        if fetch.returncode != 0:
            return None
        result = self.run(
            ["rev-parse", f"origin/{default_branch}"],
            cwd=repo_root,
            check=False,
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip()

    def main_branch_divergence(
        self, default_branch: str
    ) -> tuple[str | None, str | None, bool]:
        """Return local/remote main commits and whether they differ."""
        repo_root = self.context.main_repo_root
        local_result = self.run(
            ["rev-parse", default_branch], cwd=repo_root, check=False
        )
        if local_result.returncode != 0:
            return None, None, False
        local = local_result.stdout.strip()
        remote = self.fetch_default_branch(default_branch)
        if not remote:
            return local, None, False
        return local, remote, local != remote

    def uncommitted_files(self, worktree_path: str) -> list[str]:
        """Paths with staged, unstaged, or untracked local changes."""
        status = self.run(["status", "--porcelain"], cwd=worktree_path, check=False)
        if status.returncode != 0:
            return []
        paths: list[str] = []
        for line in status.stdout.splitlines():
            path = line[3:].strip()
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            if path and path not in paths:
                paths.append(path)
        return paths

    def refuse_dirty_worktree(self, task_id, worktree_path: str | None) -> None:
        """Refuse promotion when the task worktree contains local changes."""
        if not worktree_path or not os.path.exists(worktree_path):
            return
        paths = self.uncommitted_files(worktree_path)
        if paths:
            raise PipelineDirtyWorktree(task_id, paths)

    def conflicting_files(
        self, worktree_path: str, merge_source: str
    ) -> list[str] | None:
        """Paths that conflict when <merge_source> merges into the worktree HEAD.

        merge-tree writes nothing to the working tree, so this never touches the
        user's files. None means the check itself could not run (old git).
        """
        res = self.run(
            ["merge-tree", "--write-tree", "HEAD", merge_source],
            cwd=worktree_path,
            check=False,
        )
        if res.returncode == 0:
            return []
        if res.returncode < 0:
            return None
        paths: list[str] = []
        for line in res.stdout.splitlines()[1:]:
            if line[:1].isdigit() and "\t" in line:
                path = line.split("\t", 1)[1]
                if path not in paths:
                    paths.append(path)
        return paths

    def prepare_pr_freshness(
        self, worktree_path: str, pr_ref: str, staging_ref: str
    ) -> str:
        """Merge the current default branch into a task's PR stage ref."""
        default_branch = self.get_default_branch()
        if not default_branch:
            raise PipelineBranchMissing(default_branch)
        source = default_branch
        conflicts = self.merge_tree_conflicts(pr_ref, source)
        if conflicts:
            checkout = self.run(["checkout", staging_ref], cwd=worktree_path)
            if checkout.returncode != 0:
                raise PipelineBranchMissing(staging_ref)
            raise PipelineMergeConflict(pr_ref, source, conflicts)
        merge = self.run(
            ["merge", source, "-m", f"merge: {source} into {pr_ref}"],
            cwd=worktree_path,
            log_success=False,
        )
        if merge.returncode != 0:
            self.run(["merge", "--abort"], cwd=worktree_path, check=False)
            raise PipelineMergeConflict(pr_ref, source, conflicts or [])
        return source

    def merge_tree_conflicts(
        self, branch1: str, branch2: str, cwd: str | None = None
    ) -> list[str] | None:
        """Return conflict paths for an in-core merge, or None if unsupported."""
        res = self.run(
            ["merge-tree", "--write-tree", "--name-only", branch1, branch2],
            cwd=cwd or self.context.main_repo_root,
            check=False,
        )
        if res.returncode == 0:
            return []
        if res.returncode < 0:
            return None
        paths = []
        for line in res.stdout.splitlines()[1:]:
            if not line.strip():
                break
            if line not in paths:
                paths.append(line)
        return paths

    def worktree_path_for_branch(self, branch: str) -> str | None:
        """Return the worktree that currently checks out ``branch``."""
        result = self.run(
            ["worktree", "list", "--porcelain"],
            cwd=self.context.main_repo_root,
            check=False,
        )
        if result.returncode != 0:
            return None
        path = None
        expected = f"branch refs/heads/{branch}"
        for line in result.stdout.splitlines():
            if line.startswith("worktree "):
                path = line.removeprefix("worktree ")
            elif line == expected and path and os.path.isdir(path):
                return path
        return None

    def merge_pr_into_provisioning(self, pr_ref: str):
        """Merge a validated PR stage ref into the shared provisioning funnel."""
        task_id = pr_ref.split("-", 1)[0]
        worktree_path = self.worktrees.get_worktree_path(task_id)
        self.refuse_dirty_worktree(task_id, worktree_path)
        if not self.ensure_pipeline_branch("provisioning"):
            raise PipelineBranchMissing("provisioning")
        conflicts = self.merge_tree_conflicts(pr_ref, "provisioning")
        if conflicts:
            raise PipelineMergeConflict(pr_ref, "provisioning", conflicts)
        target_cwd = (
            self.worktree_path_for_branch("provisioning") or self.context.main_repo_root
        )
        return self.merge_branches(
            pr_ref,
            "provisioning",
            message=f"merge: {pr_ref} into provisioning",
            yes=not self.context.dev,
            cwd=target_cwd,
        )

    def provision_merge_is_current(self, pr_ref: str) -> bool:
        """True when provisioning already contains the PR stage ref."""
        if not self.branch_exists(pr_ref, self.context.main_repo_root):
            return False
        result = self.run(
            ["merge-base", "--is-ancestor", pr_ref, "provisioning"],
            cwd=self.context.main_repo_root,
            check=False,
        )
        return result.returncode == 0

    def sync_worktree(
        self,
        worktree_path: str,
        default_branch: str,
        branch: str = "worktree",
        merge_source: str | None = None,
    ) -> str | None:
        """Merge the default branch into the worktree, aborting on conflict.

        Returns the ref merged from, or None when there is no default ref to
        merge from. Aborting keeps the worktree clean: no conflict markers and
        no in-progress merge left for the next command to trip over.
        """
        source = merge_source or self.resolve_merge_source(default_branch)
        if not source:
            return None
        clean_source = self.tasks_free_commit(source)
        if not clean_source:
            return None
        merge = self.run(["merge", clean_source], cwd=worktree_path)
        if merge.returncode != 0:
            self.run(["merge", "--abort"], cwd=worktree_path)
            from .cli_errors import PipelineMergeConflict

            raise PipelineMergeConflict(branch, default_branch)
        return source

    def _ensure_active_stage(
        self,
        task_id: str,
        target_state: str,
        source_branch: str,
        wt_path: str,
        force: bool = False,
    ) -> str:
        """Create or update the task-local branch for the active stage."""
        target_branch = self.worktrees.stage_branch(task_id, target_state)
        if target_branch == source_branch:
            return target_branch
        if not self.branch_exists(target_branch, wt_path):
            created = self.run(["branch", target_branch, source_branch], cwd=wt_path)
            if created.returncode != 0:
                from .cli_errors import PipelineBranchMissing

                raise PipelineBranchMissing(target_branch)
            return target_branch
        if force:
            return target_branch
        conflicts = self.merge_tree_conflicts(target_branch, source_branch, cwd=wt_path)
        if conflicts:
            from .cli_errors import PipelineMergeConflict

            raise PipelineMergeConflict(source_branch, target_branch, conflicts)
        old_branch = self._active_source_branch(task_id, wt_path)
        checkout = self.run(["checkout", target_branch], cwd=wt_path)
        if checkout.returncode != 0:
            from .cli_errors import PipelineBranchMissing

            raise PipelineBranchMissing(target_branch)
        merge = self.run(
            ["merge", "--no-ff", source_branch, "-m", f"[{task_id}] stage merge"],
            cwd=wt_path,
            log_success=False,
        )
        if merge.returncode != 0:
            self.run(["merge", "--abort"], cwd=wt_path, check=False)
            self.run(["checkout", old_branch], cwd=wt_path, check=False)
            from .cli_errors import PipelineMergeConflict

            raise PipelineMergeConflict(source_branch, target_branch)
        restore = self.run(["checkout", old_branch], cwd=wt_path)
        if restore.returncode != 0:
            raise PipelineWorktreeConflict(
                task_id, restore.stderr.strip() or "could not restore source branch"
            )
        return target_branch

    def _create_stage_refs(
        self,
        task_id: str,
        branch: str,
        wt_path: str,
        stage_order: list[str],
        target_state: str,
    ):
        """Create task-local stage refs (<id>-TESTING, <id>-STAGING, <id>-PR).

        This must always run, even with --force, to ensure subsequent
        non-forced promotions pass STAGE_REF_NOT_MERGED validation.
        """
        from .cli_errors import PipelineBranchMissing

        if not wt_path or not os.path.exists(wt_path):
            raise PipelineBranchMissing(branch)
        if not self.branch_exists(branch, wt_path):
            raise PipelineBranchMissing(branch)

        previous_ref = branch
        for stage in stage_order:
            stage_ref = f"{task_id}-{stage}"
            if not self.branch_exists(stage_ref, wt_path):
                created = self.run(["branch", stage_ref, previous_ref], cwd=wt_path)
                if created.returncode != 0:
                    raise PipelineBranchMissing(stage_ref)
            self.log(f"Performing task-local promotion: {previous_ref} -> {stage_ref}")
            self.merge_branches(
                previous_ref,
                stage_ref,
                message=f"[{task_id}] merge: {previous_ref} into {stage_ref}",
                yes=True,
                cwd=wt_path,
            )
            if stage == target_state:
                if target_state == "PR":
                    self.prepare_pr_freshness(wt_path, stage_ref, f"{task_id}-STAGING")
                return
            previous_ref = stage_ref

    def _active_source_branch(self, task_id, wt_path: str) -> str:
        """Return the task branch currently checked out in the worktree."""
        current = self.run(
            ["rev-parse", "--abbrev-ref", "HEAD"], cwd=wt_path, check=False
        ).stdout.strip()
        return current or self.worktrees.stage_branch(task_id, "PROGRESSING")

    def _relocate_active_stage(
        self,
        task,
        target_state: str,
        wt_path: str,
        force: bool = False,
    ) -> str:
        """Prepare the target stage branch and atomically relocate the worktree."""
        task_id = str(task.metadata.get("Id"))
        source_branch = self._active_source_branch(task_id, wt_path)
        self._ensure_active_stage(
            task_id, target_state, source_branch, wt_path, force=force
        )
        target_path = self.worktrees.transition_stage(task_id, target_state)
        task.metadata["Wb"] = self.worktrees.stage_branch(task_id, target_state)
        task.metadata["Wp"] = target_path
        return target_path

    def _sync_worktree_metadata(self, task) -> None:
        """Keep task metadata aligned with Git's registered worktree."""
        task_id = str(task.metadata.get("Id"))
        metadata = self.worktrees.task_metadata(task_id)
        if metadata:
            task.metadata.update(metadata)

    def promote_task(
        self,
        task,
        target_state: str,
        current_state: str | None = None,
        yes: bool = False,
        force: bool = False,
    ):
        """Perform the git merges associated with a pipeline promotion.

        Task-local stages are merged in the task worktree. Terminal promotions
        retain the shared pipeline merge behavior.
        """
        task_id = require_task_metadata(task, "Id")
        branch = require_task_metadata(task, "Br")
        repo_root = self.context.main_repo_root

        # A task entering PROGRESSING for the first time has no worktree yet;
        # WorktreeSyncHook creates it after the transition. Do not require a
        # registered worktree before that hook has had a chance to run.
        if target_state == "PROGRESSING" and current_state == "READY":
            return

        # Refuse dirty or conflicting worktrees before creating refs or merging.
        wt_path = self.worktrees.get_worktree_path(str(task_id))
        self.refuse_dirty_worktree(task_id, wt_path)
        if target_state in WORKTREE_STAGES:
            self.worktrees.validate_stage_transition(str(task_id), target_state)

        # PROMOTION: task-local stages stay inside the task worktree. Each
        # existing stage ref incorporates the current previous-stage tip before
        # the next stage is created or merged.
        stage_order = {
            "TESTING": ["TESTING"],
            "REVIEW": ["REVIEW"],
            "STAGING": ["STAGING"],
            "PR": ["PR"],
        }.get(target_state)
        if stage_order:
            source_branch = self._active_source_branch(task_id, wt_path)
            self._create_stage_refs(
                task_id, source_branch, wt_path, stage_order, target_state
            )
            wt_path = self.worktrees.get_worktree_path(str(task_id))
            self._relocate_active_stage(task, target_state, wt_path, force=force)
            self._sync_worktree_metadata(task)
            return
        if target_state in (
            "REVIEW",
            "PROVISIONING",
            "ARCHIVED",
        ):
            self._relocate_active_stage(task, target_state, wt_path, force=force)
            self._sync_worktree_metadata(task)
            return

        # PROVISIONING is already the accumulated merge funnel. Its DONE
        # transition is owned by ProdReadyCheckHook, which validates that
        # merge before main is allowed to advance.
        if target_state == "DONE" and current_state == "PROVISIONING":
            self._relocate_active_stage(task, target_state, wt_path, force=force)
            self._sync_worktree_metadata(task)
            return

        # Terminal promotions still use the shared pipeline branches. Merge the
        # active stage branch, not the original PROGRESSING branch, so work made
        # after the initial stage reaches main.
        merge_branch = branch
        if target_state == "DONE":
            merge_branch = self._active_source_branch(task_id, wt_path)
        default_branch = self.get_default_branch()
        target_git_branch = {"DONE": default_branch}.get(target_state)
        if not target_git_branch:
            if target_state == "DONE":
                self.log("Skipping merge: no canonical 'main' branch exists.")
            return

        if not self.ensure_pipeline_branch("testing", repo_root):
            from .cli_errors import PipelineBranchMissing

            raise PipelineBranchMissing("testing")
        if not self.ensure_pipeline_branch("staging", repo_root):
            from .cli_errors import PipelineBranchMissing

            raise PipelineBranchMissing("staging")

        already_merged = self.is_already_merged_completion(
            merge_branch, target_git_branch, task
        )
        if already_merged:
            self.log(
                "WORK ALREADY ON MAIN. NO MERGE NEEDED. CHECKS SKIPPED. "
                "TASK COMPLETE. HAMMER POUND ON."
            )
        else:
            merge_steps = [
                (merge_branch, "testing"),
                ("testing", "staging"),
                ("staging", default_branch),
            ]

            for src_branch, target_branch in merge_steps:
                if not self.branch_exists(src_branch, repo_root):
                    self.log(
                        f"Branch {src_branch} does not exist locally. Skipping merge."
                    )
                    return
                self.log(
                    f"Performing pipeline promotion: {src_branch} -> {target_branch}"
                )
                self.merge_branches(
                    src_branch,
                    target_branch,
                    message=f"[{task_id}] merge: {src_branch} into {target_branch}",
                    yes=True,
                )

        if target_state == "DONE":
            self._relocate_active_stage(task, target_state, wt_path, force=force)
            self._sync_worktree_metadata(task)

        # Auto-save .tasks after successful DONE promotion
        if target_state == "DONE":
            self.log("Auto-saving .tasks to remote tasks branch...")
            save_result = self.push_tasks_branch(branch="tasks", fatal=False)
            if save_result and save_result.get("remote"):
                self.log("✅ .tasks auto-saved to origin/tasks")
            else:
                self.log("⚠️  Failed to auto-save .tasks to origin/tasks")

        # Worktree is NOT removed on DONE - it persists for potential demotion
        # back to earlier states. Removal happens on ARCHIVED (see ArchivedCommitHook).

    def _restore_refs(self, refs: dict[str, str | None]) -> None:
        """Restore task-local refs to their pre-transition values."""
        for name, old_sha in refs.items():
            if old_sha:
                self.run(
                    ["update-ref", f"refs/heads/{name}", old_sha],
                    cwd=self.context.main_repo_root,
                    check=False,
                )
            else:
                self.run(
                    ["update-ref", "-d", f"refs/heads/{name}"],
                    cwd=self.context.main_repo_root,
                    check=False,
                )

    def _ref_shas(self, names: list[str]) -> dict[str, str | None]:
        result = {}
        for name in names:
            sha = self.run(
                ["rev-parse", "--verify", name],
                cwd=self.context.main_repo_root,
                check=False,
            ).stdout.strip()
            result[name] = sha or None
        return result

    def demote_task(
        self,
        task,
        target_state: str,
        current_state: str | None = None,
        force: bool = False,
    ):
        """Sync task-local stage refs down into the task branch during demotion."""
        branch = require_task_metadata(task, "Br")
        task_id = require_task_metadata(task, "Id")
        repo_root = self.context.main_repo_root

        self.log(
            f"Demoting task {task_id}. Syncing task-local stage refs down to {branch}..."
        )

        if not self.branch_exists(branch, repo_root):
            if target_state == "REJECTED" or force:
                self.log(
                    f"Branch {branch} does not exist locally. Skipping demotion sync for {target_state} transition."
                )
                return
            raise RuntimeError(f"Branch {branch} does not exist locally.")

        testing_ref = f"{task_id}-TESTING"
        review_ref = f"{task_id}-REVIEW"
        staging_ref = f"{task_id}-STAGING"
        pr_ref = f"{task_id}-PR"
        stage_refs = [pr_ref, staging_ref, review_ref, testing_ref, branch]
        if target_state in ("PROGRESSING", "PR"):
            sync_sources = stage_refs[:-1]
        elif target_state in ("STAGING", "REVIEW"):
            sync_sources = stage_refs[1:-1]
        elif target_state == "TESTING":
            sync_sources = stage_refs[3:-1]
        else:
            sync_sources = []
        sync_chain = []
        for source in sync_sources:
            source_index = stage_refs.index(source)
            target = next(
                (
                    candidate
                    for candidate in stage_refs[source_index + 1 :]
                    if self.branch_exists(candidate, repo_root)
                ),
                None,
            )
            if target:
                sync_chain.append((source, target))

        wt_path = self.worktrees.get_worktree_path(str(task_id))
        cwd = wt_path if wt_path and os.path.exists(wt_path) else repo_root
        self.refuse_dirty_worktree(task_id, wt_path)
        if target_state in WORKTREE_STAGES:
            self.worktrees.validate_stage_transition(str(task_id), target_state)
        original_branch = self._active_source_branch(task_id, cwd)
        protected_refs = [branch, testing_ref, review_ref, staging_ref, pr_ref]
        original_refs = self._ref_shas(protected_refs)
        try:
            for source, target in sync_chain:
                if not self.branch_exists(source, cwd) or not self.branch_exists(
                    target, cwd
                ):
                    continue
                conflicts = self.merge_tree_conflicts(target, source, cwd=cwd)
                if conflicts:
                    from .cli_errors import PipelineMergeConflict

                    raise PipelineMergeConflict(source, target, conflicts)
                checkout = self.run(["checkout", target], cwd=cwd)
                if checkout.returncode != 0:
                    from .cli_errors import PipelineBranchMissing

                    raise PipelineBranchMissing(target)
                self.log(f"Git: Syncing {source} -> {target} (demotion)")
                merge = self.run(
                    ["merge", source, "-m", f"Sync: {source} -> {target} (demotion)"],
                    cwd=cwd,
                    log_success=False,
                )
                if merge.returncode != 0:
                    self.run(["merge", "--abort"], cwd=cwd, check=False)
                    from .cli_errors import PipelineMergeConflict

                    raise PipelineMergeConflict(source, target, conflicts)

            target_branch = self.worktrees.stage_branch(task_id, target_state)
            self._ensure_active_stage(task_id, target_state, branch, cwd, force=force)
            checkout = self.run(["checkout", target_branch], cwd=cwd)
            if checkout.returncode != 0:
                from .cli_errors import PipelineBranchMissing

                raise PipelineBranchMissing(target_branch)
            self.worktrees.transition_stage(task_id, target_state)
            task.metadata["Wb"] = target_branch
            task.metadata["Wp"] = self.worktrees.get_worktree_path(str(task_id))
            self._sync_worktree_metadata(task)
        except Exception:
            self.run(["merge", "--abort"], cwd=cwd, check=False)
            self._restore_refs(original_refs)
            self.run(["checkout", original_branch], cwd=cwd, check=False)
            raise
