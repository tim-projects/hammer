1. 1. Create a numeric directory under the task store's `review` directory containing patch artifacts but no task metadata.
2. 2. Run the task list command and observe the numeric artifact rendered as a task card instead of being excluded.
3. 3. Create a branch whose tip is already an ancestor of the default branch, then run reconciliation and observe that it is incorrectly reported as not merged.
4. 4. Run cleanup against a repository with many merged branches and registered worktrees and observe the repeated Git operations and remote fetches.
5. 5. Run doctor against historical records whose branches have been intentionally removed and observe false missing-branch findings.