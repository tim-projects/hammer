class PipelineMergeConflict(Exception):
    """Raised when a git merge conflict occurs during a pipeline transition."""

    def __init__(self, branch, default, paths=None):
        self.branch = branch
        self.default = default
        self.paths = paths or []
        super().__init__(f"Merge conflict {branch} -> {default}.")


class PipelineDirtyTarget(Exception):
    """Raised when a shared merge target has tracked local changes."""

    def __init__(self, branch, paths):
        self.branch = branch
        self.paths = paths
        super().__init__(f"Target branch '{branch}' has tracked local changes.")


class PipelineDirtyWorktree(Exception):
    """Raised when a task worktree has changes that a promotion would commit."""

    def __init__(self, task_id, paths):
        self.task_id = task_id
        self.paths = paths
        super().__init__(
            f"Task worktree for task {task_id} has uncommitted changes: "
            f"{', '.join(paths)}."
        )


class PipelineWorktreeConflict(Exception):
    """Raised when a stage worktree cannot be relocated safely."""

    def __init__(self, task_id, detail):
        self.task_id = task_id
        self.detail = detail
        super().__init__(f"Task {task_id} worktree conflict: {detail}")


class PipelineBranchMissing(Exception):
    """Raised when a required pipeline branch cannot be restored."""

    def __init__(self, branch):
        self.branch = branch
        super().__init__(f"Required pipeline branch '{branch}' is missing.")


class TaskMetadataInvalid(Exception):
    """Raised when a task record omits required canonical metadata."""

    def __init__(self, task_id, field):
        self.task_id = task_id
        self.field = field
        super().__init__(f"Task {task_id} is missing required metadata '{field}'.")


class PipelinePushError(Exception):
    """Raised when a pipeline branch cannot be published."""

    def __init__(self, branch, stderr):
        self.branch = branch
        self.stderr = stderr
        super().__init__(f"Failed to push pipeline branch '{branch}'.")


class PipelineGuardRejected(Exception):
    """Raised when the guard rejects a merge source branch."""

    def __init__(self, branch, code, task_id, detail):
        self.branch = branch
        self.code = code
        self.task_id = task_id
        self.detail = detail
        super().__init__(f"Guard rejected merge source '{branch}': {detail}")
