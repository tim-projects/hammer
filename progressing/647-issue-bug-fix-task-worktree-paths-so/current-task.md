---
Task: 647-issue-bug-fix-task-worktree-paths-so
---

Focused root-cause fix committed as b83ea204. READY->PROGRESSING no longer validates a worktree before WorktreeSyncHook creates it; WorktreeSyncHook and tasks mount persist Wp/Wb metadata; mount relocates an existing worktree to the task's active stage. Focused validation: 17 passed + 3 subtests in test_stage_worktree_relocation.py, test_worktree_system.py, test_pr_provisioning_states.py; 30 passed + 9 subtests in focused worktree suite; Ruff lint/format and git diff --check passed. No repository-wide/full-suite validation run per PM instruction.