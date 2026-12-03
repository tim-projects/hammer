1. 1. Add a focused reproduction that promotes a task, demotes it, creates a branch-only change, and re-promotes through PR.
2. 2. Update task-local promotion so each existing stage ref incorporates the current previous-stage tip before the next stage is created or merged.
3. 3. Add regression coverage for stale existing stage refs and real branch-only changes.
4. 4. Strengthen the DONE diagnostic to compare resulting content as well as ancestry, failing closed when task content is absent.
5. 5. Run focused pipeline tests, the full configured validation suite, and review the complete diff.