import os
import re
import shutil

from tasks_ai.cli_errors import PipelineWorktreeConflict
from tasks_ai.constants import WORKTREE_STAGES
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
            entries.append(
                {
                    "task_id": task_id,
                    "branch": entry.get("branch"),
                    "path": path,
                    "exists": os.path.exists(path or ""),
                }
            )
        return entries

    def _task_entries(self, task_id) -> list[dict]:
        return [
            item for item in self._task_worktrees() if item["task_id"] == str(task_id)
        ]

    def get_worktree_path(self, task_id) -> str | None:
        entries = self._task_entries(task_id)
        return entries[0]["path"] if len(entries) == 1 else None

    def get_worktree_branch(self, task_id) -> str | None:
        entries = self._task_entries(task_id)
        return entries[0]["branch"] if len(entries) == 1 else None

    def has_worktree(self, task_id) -> bool:
        path = self.get_worktree_path(task_id)
        return bool(path and os.path.exists(path))

    @staticmethod
    def stage_branch(task_id, stage: str) -> str:
        """Return the task-local branch name for a pipeline stage."""
        if stage not in WORKTREE_STAGES:
            raise ValueError(f"Unsupported task worktree stage: {stage}")
        return f"{task_id}-{stage}"

    @staticmethod
    def stage_from_branch(branch: str | None) -> str | None:
        """Return the pipeline stage encoded by a task-local branch."""
        if not branch:
            return None
        match = re.match(
            r"^\d+-(PROGRESSING|TESTING|REVIEW|STAGING|PR|PROVISIONING|DONE|ARCHIVED)$",
            branch,
        )
        return match.group(1) if match else None

    def validate_stage_transition(self, task_id, target_stage: str) -> None:
        """Fail before any branch or path mutation if relocation is unsafe."""
        task_id = str(task_id)
        target_branch = self.stage_branch(task_id, target_stage)
        entries = self._task_entries(task_id)
        if not entries:
            raise PipelineWorktreeConflict(task_id, "worktree is not registered")
        if len(entries) > 1:
            paths = ", ".join(item.get("path") or "" for item in entries)
            raise PipelineWorktreeConflict(
                task_id, f"task has multiple registered worktrees: {paths}"
            )
        entry = entries[0]
        old_path = entry.get("path")
        if not old_path or not os.path.isdir(old_path):
            raise PipelineWorktreeConflict(task_id, "worktree path is missing")
        status = self.git.run(["status", "--porcelain"], cwd=old_path, check=False)
        if status.returncode != 0:
            raise PipelineWorktreeConflict(task_id, "could not inspect worktree status")
        if status.stdout.strip():
            from .cli_errors import PipelineDirtyWorktree

            paths = []
            for line in status.stdout.splitlines():
                path = line[3:].strip()
                if " -> " in path:
                    path = path.split(" -> ", 1)[1]
                if path:
                    paths.append(path)
            raise PipelineDirtyWorktree(task_id, paths)
        target_path = os.path.join(self.worktrees_base, target_branch)
        if target_path != old_path and os.path.exists(target_path):
            raise PipelineWorktreeConflict(
                task_id, f"target path already exists: {target_path}"
            )
        for item in self._worktree_entries():
            if item.get("branch") == target_branch and item.get("path") != old_path:
                raise PipelineWorktreeConflict(
                    task_id,
                    f"stage branch is already checked out at {item.get('path')}",
                )

    def transition_stage(self, task_id, target_stage: str) -> str:
        """Check out ``target_stage`` and atomically relocate the worktree.

        The branch is switched first so a checked-out branch is never moved to a
        second path. If the move fails, the original branch is restored.
        """
        task_id = str(task_id)
        target_branch = self.stage_branch(task_id, target_stage)
        with store_lock(self.context):
            self.validate_stage_transition(task_id, target_stage)
            entry = next(iter(self._task_entries(task_id)), None)
            if not entry:
                raise PipelineWorktreeConflict(task_id, "worktree is not registered")
            old_path = entry.get("path")
            old_branch = entry.get("branch")
            if not old_path or not os.path.isdir(old_path):
                raise PipelineWorktreeConflict(task_id, "worktree path is missing")
            if (
                old_branch == target_branch
                and os.path.basename(old_path) == target_branch
            ):
                return old_path

            target_path = os.path.join(self.worktrees_base, target_branch)
            if (
                self.git.run(
                    ["rev-parse", "--verify", target_branch],
                    cwd=self.context.main_repo_root,
                    check=False,
                ).returncode
                != 0
            ):
                raise PipelineWorktreeConflict(
                    task_id, f"required stage branch '{target_branch}' is missing"
                )

            checkout = self.git.run(["checkout", target_branch], cwd=old_path)
            if checkout.returncode != 0:
                raise PipelineWorktreeConflict(
                    task_id,
                    checkout.stderr.strip()
                    or f"could not check out stage branch '{target_branch}'",
                )
            moved = self.git.run(
                ["worktree", "move", old_path, target_path],
                cwd=self.context.main_repo_root,
                check=False,
            )
            if moved.returncode != 0:
                self.git.run(["checkout", old_branch], cwd=old_path, check=False)
                raise PipelineWorktreeConflict(
                    task_id,
                    moved.stderr.strip()
                    or f"could not relocate worktree to '{target_path}'",
                )
        self.log(
            f"Git: Relocated task {task_id} worktree to '{target_path}' "
            f"on '{target_branch}'"
        )
        return target_path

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
        stage_names = set(WORKTREE_STAGES)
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
        # A task branch must never materialize the central store in its
        # worktree. Check the branch tree before git checks it out.
        ref = branch
        verify = self.git.run(
            ["rev-parse", "--verify", ref], cwd=self.context.main_repo_root
        )
        if verify.returncode != 0:
            ref = "HEAD"
        tracked = self.git.run(
            ["ls-tree", "-r", "--name-only", ref, "--", ".tasks"],
            cwd=self.context.main_repo_root,
        )
        if tracked.returncode == 0 and tracked.stdout.strip():
            if self.logger:
                self.logger.error(
                    "STORE_BRANCH_TRACKS_TASKS",
                    branch=branch,
                    store_path=os.path.join(self.worktrees_base, branch, ".tasks"),
                )
            return None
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
            result = self.git.run(
                ["worktree", "add", worktree_path, branch],
                cwd=self.context.main_repo_root,
            )
            if result.returncode != 0:
                create_branch = ["worktree", "add", "-b", branch, worktree_path]
                if base_ref:
                    create_branch.append(base_ref)
                result = self.git.run(
                    create_branch,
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

    def expected_path(self, task_id, state: str) -> str:
        """Return the canonical worktree path for a task's active state."""
        return os.path.join(self.worktrees_base, self.stage_branch(task_id, state))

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

    def task_metadata(self, task_id) -> dict:
        """Return metadata synchronized with the registered task worktree."""
        entries = self._task_entries(task_id)
        if len(entries) != 1:
            return {}
        entry = entries[0]
        return {
            "Wb": entry.get("branch"),
            "Wp": entry.get("path"),
        }

    def remove_task_worktree(self, task_id, force: bool = False) -> bool:
        with store_lock(self.context):
            entries = self._task_entries(task_id)
            if not entries:
                return False
            if len(entries) > 1:
                self.log(
                    f"Warning: Refusing to remove task {task_id}: "
                    "multiple registered worktrees"
                )
                return False
            entry = entries[0]
            path = entry.get("path")
            branch = entry.get("branch")
            branch_exists = False
            merged = False
            if branch:
                verify = self.git.run(
                    ["rev-parse", "--verify", branch], cwd=self.context.main_repo_root
                )
                branch_exists = verify.returncode == 0
                if branch_exists:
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
            if branch_exists:
                if merged:
                    deleted = self.git.run(
                        ["branch", "-d", branch], cwd=self.context.main_repo_root
                    )
                    if deleted.returncode != 0:
                        return False
                elif force:
                    deleted = self.git.run(
                        ["branch", "-D", branch], cwd=self.context.main_repo_root
                    )
                    if deleted.returncode != 0:
                        return False
        self.log(f"Git: Removed worktree for task {task_id}")
        return True

    def remove_task_branches(self, task_id, force: bool = False) -> bool:
        """Remove a task's verified merged stage branches after its worktree."""
        task_id = str(task_id)
        with store_lock(self.context):
            if self._task_entries(task_id):
                return False
            branches = [f"{task_id}-{stage}" for stage in WORKTREE_STAGES]
            for branch in branches:
                verify = self.git.run(
                    ["rev-parse", "--verify", branch],
                    cwd=self.context.main_repo_root,
                    check=False,
                )
                if verify.returncode != 0:
                    continue
                if not self.git.is_merged(
                    branch,
                    cwd=self.context.main_repo_root,
                ):
                    if not force:
                        return False
                    deleted = self.git.run(
                        ["branch", "-D", branch], cwd=self.context.main_repo_root
                    )
                else:
                    deleted = self.git.run(
                        ["branch", "-d", branch], cwd=self.context.main_repo_root
                    )
                if deleted.returncode != 0:
                    return False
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
