---
Task: 659-task-repair-task-board-listing-and
---

- Implemented the researched task-board fixes from `recovered/tracked-changes.patch` without importing its unrelated `AGENTS.md` hunk.
- Numeric `REVIEW` patch-storage directories are excluded from both task-card and problem-task listing paths.
- Reconciliation now uses `git merge-base --is-ancestor`; focused coverage proves an already-contained branch is accepted and an unrelated branch is rejected.
- Cleanup now obtains merged branches in one batched query, removes merged worktrees non-forced, reuses the cached worktree entry, protects `main`/pipeline branches, and reports only branches Git actually deleted.
- `WorktreeManager.remove_task_worktree()` now returns false when Git refuses removal; the archive hook reports `WORKTREE_REMOVE_FAILED` instead of false success.
- Doctor now lists worktrees once and performs one guard refresh for all per-task branch verdicts. Historical states are excluded; active states are `PROGRESSING`, `TESTING`, `REVIEW`, `STAGING`, `PR`, and `PROVISIONING` through one shared transition contract.
- Added `tests/test_task_board_diagnostics_user.py` with 8 focused regressions and registered it in the release matrix.
- Validation: focused diagnostics suite passed 8 tests; doctor/guard/worktree compatibility suite passed 52 tests; targeted cleanup/reconcile suite passed 4 tests; Pyright reported 0 errors; final `./hammer check all` passed lint, test, typecheck, format, and debug.
- Recovered implementation evidence remains in `recovered/tracked-changes.patch` and `recovered/index-changes.patch`.
