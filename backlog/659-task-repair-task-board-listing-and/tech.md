Recovered implementation artifacts are copied into this task under `recovered/`:

- `recovered/tracked-changes.patch` contains the proposed changes against the source repository at the time they were captured.
- `recovered/index-changes.patch` contains the captured staged diff and is empty at capture time.

Treat the patch as implementation evidence, not a patch to apply wholesale. Reimplement only the task-board fixes in this task's worktree, add focused regressions, and preserve or improve all safety behavior. The `AGENTS.md` hunk in the tracked patch is unrelated documentation and is out of scope.

The proposed source fixes address four areas:

1. `tasks_ai/commands/list.py`: exclude numeric `REVIEW` directories, which are review-patch storage rather than task records.
2. `tasks_ai/cli.py`: use Git ancestry (`merge-base --is-ancestor`) instead of comparing a merge base with the target tip when detecting branches already contained in the default branch.
3. `tasks_ai/commands/cleanup.py`: batch the merged-branch query and avoid repeated remote fetches while retaining dirty-worktree and failed-deletion safety.
4. `tasks_ai/commands/doctor.py`: check branch requirements only for states that require a branch, cover the complete active-state contract, and enumerate worktrees once per invocation.

Refer directly to the copied paths above when implementing or reviewing this task.
