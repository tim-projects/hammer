import os
import re
import shutil

from tasks_ai.utils import audit_worktrees, store_lock

_TASK_ID = re.compile(r"^(\d+)-")


class WorktreeManager:
    """
    Manages git worktrees for task isolation, replacing the legacy
    branch-based workflow. Each task may have a dedicated worktree
    so development happens in an independent working directory.
    """

    def __init__(self, context, git_service, logger=None):
        self.context = context
        self.git = git_service
        self.logger = logger

    def log(self, message: str):
        if self.logger:
            self.logger.log(message)

    @property
    def worktrees_base(self) -> str:
        return os.path.join(self.context.main_repo_root, ".task-worktrees")

    def _worktree_entries(self) -> list[dict]:
        result = self.git.run(
            ["worktree", "list", "--porcelain"], cwd=self.context.main_repo_root
        )
        if result.returncode != 0:
            return []
        entries = []
        current = {}
        for line in result.stdout.splitlines():
            if not line.strip():
                if current:
                    entries.append(current)
                    current = {}
                continue
            key, _, value = line.partition(" ")
            if key == "worktree":
                current = {"path": value}
            elif key == "branch":
                current["branch"] = value.removeprefix("refs/heads/")
        if current:
            entries.append(current)
        return entries

    @staticmethod
    def _task_id(entry: dict) -> str | None:
        match = _TASK_ID.match(entry.get("branch", ""))
        return match.group(1) if match else None

    def _task_worktrees(self) -> list[dict]:
        entries = []
        for entry in self._worktree_entries():
            task_id = self._task_id(entry)
            if task_id is None:
                continue
            path = entry.get("path")
            base = os.path.abspath(self.worktrees_base)
            managed_path = bool(
                path and os.path.abspath(path).startswith(base + os.sep)
            )
            entries.append(
                {
                    "task_id": task_id,
                    # Stage transitions switch the checked-out branch in place;
                    # a managed worktree directory keeps the original task branch.
                    "branch": (
                        os.path.basename(path) if managed_path else entry.get("branch")
                    ),
                    "path": path,
                    "exists": os.path.exists(path or ""),
                }
            )
        return entries

    def managed_worktrees(self) -> list[dict]:
        """Every worktree Git manages under .task-worktrees/, shared targets
        and task worktrees alike."""
        base = os.path.abspath(self.worktrees_base)
        entries = []
        for entry in self._worktree_entries():
            path = entry.get("path")
            if path and os.path.abspath(path).startswith(base + os.sep):
                entries.append(entry)
        return entries

    def shared_worktree_dir(self, branch: str) -> str:
        """Canonical path of the dedicated worktree for a shared branch."""
        return os.path.join(self.worktrees_base, branch)

    def get_shared_worktree(self, branch: str) -> str | None:
        """Path of the dedicated worktree now checking out ``branch``.

        Only worktrees under .task-worktrees/ count: the main checkout is
        never returned for the default branch, so a missing shared target is
        never silently resolved to an arbitrary shared checkout.
        """
        base = os.path.abspath(self.worktrees_base)
        for entry in self._worktree_entries():
            if entry.get("branch") != branch:
                continue
            path = entry.get("path")
            if (
                path
                and os.path.isdir(path)
                and os.path.abspath(path).startswith(base + os.sep)
            ):
                return path
        return None

    def create_shared_worktree(
        self, branch: str, base_ref: str | None = None
    ) -> str | None:
        """Idempotently create the dedicated worktree for a shared branch.

        Creation is one transaction under store_lock: two concurrent
        transitions cannot create or claim the same target at once. A failed
        creation removes any partial directory and releases the lock, leaving
        no stale lock or partial checkout behind.
        """
        with store_lock(self.context):
            existing = self.get_shared_worktree(branch)
            if existing:
                return existing
            if not self.git.branch_exists(branch):
                base_ref = base_ref or self.git.get_default_branch()
                if not base_ref:
                    if self.logger:
                        self.logger.error(
                            "SHARED_BRANCH_MISSING_BASE",
                            branch=branch,
                        )
                    return None
                base = self.git.tasks_free_commit(base_ref)
                if not base:
                    if self.logger:
                        self.logger.error(
                            "STORE_BRANCH_SANITIZE_FAILED",
                            branch=branch,
                            base=base_ref,
                        )
                    return None
                result = self.git.run(
                    ["branch", branch, base], cwd=self.context.main_repo_root
                )
                if result.returncode != 0:
                    self.log(
                        f"Shared branch {branch} could not be created: "
                        f"{result.stderr.strip() or result.stdout.strip()}"
                    )
                    return None
            os.makedirs(self.worktrees_base, exist_ok=True)
            worktree_path = self.shared_worktree_dir(branch)
            if os.path.exists(worktree_path) and not self.get_shared_worktree(branch):
                # Leftover directory from an interrupted creation: Git never
                # registered it, so it is safe to remove.
                shutil.rmtree(worktree_path, ignore_errors=True)
            result = self.git.run(
                ["worktree", "add", worktree_path, branch],
                cwd=self.context.main_repo_root,
            )
            if result.returncode != 0:
                self.log(
                    f"Shared worktree for {branch} could not be created: "
                    f"{result.stderr.strip() or result.stdout.strip()}"
                )
                shutil.rmtree(worktree_path, ignore_errors=True)
                return None
        self.log(
            f"Git: Created shared worktree for branch '{branch}' at '{worktree_path}'"
        )
        return worktree_path

    def ensure_shared_worktree(
        self, branch: str, base_ref: str | None = None
    ) -> str | None:
        """Return the dedicated worktree for ``branch``, creating it if needed.

        An explicitly owned worktree under .task-worktrees/ wins. Otherwise a
        worktree Git already registers for the branch is reused rather than
        duplicating it. When the branch is only on the main checkout, Git
        refuses a second worktree on it: that checkout is the branch's own
        canonical working tree, so it is returned explicitly instead of
        silently falling back to whatever checkout happens to be current.
        """
        worktree = self.get_shared_worktree(branch)
        if worktree:
            return worktree
        existing = self.git.worktree_path_for_branch(branch)
        if existing:
            return existing
        created = self.create_shared_worktree(branch, base_ref=base_ref)
        if created:
            return created
        current = self.git.run(
            ["rev-parse", "--abbrev-ref", "HEAD"],
            cwd=self.context.main_repo_root,
        ).stdout.strip()
        if current == branch:
            return self.context.main_repo_root
        return None

    def shared_worktree_dirty_paths(self, branch: str) -> list[str]:
        """Tracked paths with staged or unstaged changes in the shared worktree.

        Untracked files are intentionally not reported: they are preserved,
        never treated as dirt.
        """
        worktree = self.get_shared_worktree(branch)
        if not worktree:
            return []
        return self.git._dirty_tracked_paths(worktree)

    def get_worktree_path(self, task_id) -> str | None:
        task_id = str(task_id)
        for entry in self._task_worktrees():
            if entry["task_id"] == task_id:
                return entry["path"]
        return None

    def get_worktree_branch(self, task_id) -> str | None:
        task_id = str(task_id)
        for entry in self._task_worktrees():
            if entry["task_id"] == task_id:
                return entry["branch"]
        return None

    def has_worktree(self, task_id) -> bool:
        path = self.get_worktree_path(task_id)
        return bool(path and os.path.exists(path))

    def detect_task_in_cwd(self, cwd=None) -> str | None:
        abs_cwd = os.path.abspath(cwd or os.getcwd())
        best_match = None
        best_len = 0
        for entry in self._task_worktrees():
            path = entry.get("path")
            if not path:
                continue
            norm = os.path.normpath(path)
            if (abs_cwd == norm or abs_cwd.startswith(norm + os.sep)) and len(
                norm
            ) > best_len:
                best_match = entry["task_id"]
                best_len = len(norm)
        return best_match

    def is_in_task_worktree(self, cwd=None) -> bool:
        return self.detect_task_in_cwd(cwd) is not None

    def _conflicting_task_refs(self, task_id, branch):
        """Return refs that already claim this task ID."""
        result = self.git.run(
            ["for-each-ref", "refs/heads", "refs/remotes", "--format=%(refname)"],
            cwd=self.context.main_repo_root,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "could not scan task refs")

        prefix = f"{task_id}-"
        stage_names = {"PROGRESSING", "TESTING", "STAGING", "PR"}
        conflicts = []
        for refname in result.stdout.splitlines():
            short = refname.rsplit("/", 1)[-1]
            if not short.startswith(prefix) or short == branch:
                continue
            if short[len(prefix) :] in stage_names:
                continue
            conflicts.append(short)
        return sorted(set(conflicts))

    def create_task_worktree(
        self, task_id, branch=None, base_ref: str | None = None
    ) -> str | None:
        if branch is None:
            branch = str(task_id)
        # Check-and-create must be one transaction: two agents mounting at once
        # must not create the same branch concurrently.
        with store_lock(self.context):
            if self.has_worktree(task_id):
                return self.get_worktree_path(task_id)
            try:
                conflicts = self._conflicting_task_refs(task_id, branch)
            except RuntimeError as exc:
                if self.logger:
                    self.logger.error("TASK_ID_REF_CHECK_FAILED", detail=str(exc))
                return None
            if conflicts:
                if self.logger:
                    self.logger.error(
                        "TASK_ID_REF_EXISTS",
                        task_id=task_id,
                        ref=", ".join(conflicts),
                    )
                return None
            os.makedirs(self.worktrees_base, exist_ok=True)
            worktree_path = os.path.join(self.worktrees_base, branch)
            verify = self.git.run(
                ["rev-parse", "--verify", f"refs/heads/{branch}"],
                cwd=self.context.main_repo_root,
                check=False,
            )
            if verify.returncode == 0:
                # A hand-made branch that tracks the store is unsafe to check out.
                if self.git.ref_tracks_tasks(f"refs/heads/{branch}"):
                    if self.logger:
                        self.logger.error(
                            "STORE_BRANCH_TRACKS_TASKS",
                            branch=branch,
                            store_path=os.path.join(
                                self.worktrees_base, branch, ".tasks"
                            ),
                        )
                    return None
                result = self.git.run(
                    ["worktree", "add", worktree_path, branch],
                    cwd=self.context.main_repo_root,
                )
            else:
                base = base_ref or "HEAD"
                clean_base = self.git.tasks_free_commit(base)
                if not clean_base:
                    if self.logger:
                        self.logger.error(
                            "STORE_BRANCH_SANITIZE_FAILED",
                            branch=branch,
                            base=base,
                        )
                    return None
                result = self.git.run(
                    ["worktree", "add", "-b", branch, worktree_path, clean_base],
                    cwd=self.context.main_repo_root,
                )
            if result.returncode != 0:
                if self.logger:
                    self.logger.error(
                        f"Failed to create worktree for task {task_id}: {result.stderr}"
                    )
                return None
        self.log(f"Git: Created worktree for task {task_id} at '{worktree_path}'")
        return worktree_path

    def live_worktree_paths(self) -> list[str]:
        """Paths git reports as worktrees (the main checkout included)."""
        return [entry["path"] for entry in self._worktree_entries()]

    def audit_worktrees(self) -> list[tuple[str, str | None, str]]:
        """Findings for every worktree path that disagrees with Git."""
        return audit_worktrees(self._worktree_entries(), self.worktrees_base)

    def remove_unregistered_dir(self, path: str) -> bool:
        """Delete a directory under .task-worktrees/ Git does not own.

        Refuses anything that is a real git worktree or outside the base: this is
        a repair, not a cleanup of other agents' working directories.
        """
        base = os.path.abspath(self.worktrees_base)
        target = os.path.abspath(path)
        if not target.startswith(base + os.sep) or not os.path.isdir(target):
            return False
        if target in {os.path.abspath(p) for p in self.live_worktree_paths()}:
            return False
        shutil.rmtree(target)
        return True

    def list_worktrees(self) -> list[dict]:
        return self._task_worktrees()

    def remove_task_worktree(
        self,
        task_id,
        force: bool = False,
        delete_branch: bool = True,
        worktree: dict | None = None,
    ) -> bool:
        # Same transaction shape as create: prune can rewrite the manifest while
        # another agent is mid-mount, losing a freshly written entry.
        #
        # `delete_branch=False` preserves the local branch (merged or not) so a
        # completed task can still be archived; the archive hook deletes the
        # preserved branch once `is_merged` passes and no worktree remains.
        with store_lock(self.context):
            entry = worktree or next(
                (
                    item
                    for item in self._task_worktrees()
                    if item["task_id"] == str(task_id)
                ),
                None,
            )
            if not entry:
                return False
            path = entry.get("path")
            branch = entry.get("branch")
            branch_exists = False
            merged = False
            if branch:
                verify = self.git.run(
                    ["rev-parse", "--verify", branch], cwd=self.context.main_repo_root
                )
                branch_exists = verify.returncode == 0
                if branch_exists and delete_branch:
                    merged = self.git.is_merged(branch, cwd=self.context.main_repo_root)
            if path and os.path.exists(path):
                cmd = ["worktree", "remove"]
                if force:
                    cmd.append("--force")
                cmd.append(path)
                result = self.git.run(cmd, cwd=self.context.main_repo_root)
                if result.returncode != 0:
                    self.log(
                        f"Warning: Failed to remove worktree at '{path}': {result.stderr}"
                    )
                    return False
            if branch_exists and delete_branch:
                if merged:
                    self.git.run(
                        ["branch", "-d", branch], cwd=self.context.main_repo_root
                    )
                elif force:
                    self.git.run(
                        ["branch", "-D", branch], cwd=self.context.main_repo_root
                    )
        self.log(f"Git: Removed worktree for task {task_id}")
        return True

    def prune_worktrees(self) -> list[str]:
        with store_lock(self.context):
            stale = [
                entry["task_id"]
                for entry in self._task_worktrees()
                if not entry["exists"]
            ]
            self.git.run(["worktree", "prune"], cwd=self.context.main_repo_root)
        self.log(f"Pruned {len(stale)} stale worktree entries")
        return stale
