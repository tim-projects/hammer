import os

from ..constants import WORKTREE_STAGES
from ..file_manager import FM
from ..pipeline_hooks import WorktreeSyncHook


def run(cli, task_id):
    """Execution logic for 'tasks mount <id>'."""
    filepath, _ = cli.find_task(task_id)
    if not filepath:
        cli.error("TASK_NOT_FOUND", filename=str(task_id))

    task = FM.load(str(filepath))
    branch = task.metadata["Br"]
    task_id = str(task.metadata["Id"])
    state = task.metadata.get("St")
    hook = WorktreeSyncHook()
    if state in WORKTREE_STAGES:
        branch = cli.git.worktrees.stage_branch(task_id, state)
        current_branch = cli.git.worktrees.get_worktree_branch(task_id)
        if current_branch and current_branch != branch:
            wt_path = cli.git.worktrees.transition_stage(task_id, state)
        else:
            wt_path = hook.ensure_worktree(cli, task_id, branch)
    else:
        wt_path = hook.ensure_worktree(cli, task_id, branch)
    if not wt_path:
        cli.next_step("WORKTREE_NOT_FOUND", task_id=task_id)
    task.metadata.update(cli.git.worktrees.task_metadata(task_id))
    cli._atomic_write(str(filepath), task)

    # Path first: a synchronization blocker must never bury where to go.
    cli.log(f"Worktree mounted at: {wt_path}")
    cli.log(f"Run: cd {wt_path}")

    hook.synchronize(cli, task_id, branch, wt_path)

    cli.finish(
        {
            "id": task.metadata.get("Id"),
            "task_id": branch,
            "branch": branch,
            "worktree_branch": cli.git.worktrees.get_worktree_branch(task_id),
            "worktree_path": wt_path,
            "cwd": os.getcwd(),
        }
    )
