# Task 431 progress

- Doctor now repairs `GUARD_WORKTREE_MISSING_WORKTREE` only for the requested task ID and removes only the stale manifest entry.
- `WorktreeManager.remove_task_worktree(..., delete_branch=False)` preserves the local branch during Doctor repair.
- `ArchivedCommitHook` deletes the preserved branch only after `is_merged(branch, default_branch)` passes and no worktree remains.
- Added user-level Doctor coverage for targeted repair, merged/unmerged branch preservation, and unrelated manifest isolation.
- Added archive cleanup coverage proving the merge guard runs before branch deletion.
- Focused verification: 19 tests passed; Ruff lint and format checks passed for all changed Python files.
