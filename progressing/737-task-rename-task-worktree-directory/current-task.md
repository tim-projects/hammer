---
Task: 737-task-rename-task-worktree-directory
---

- Progress: Implemented worktree rename on promotion in tasks_ai/commands/move.py: Br updated to <id>-<new_status> and directory renamed via 'git worktree move' (registry updated atomically). Skips when no worktree exists or target already exists; raises on git failure so the store rolls back. Added tests test_worktree_renamed_to_active_state_on_promotion and test_worktree_renamed_back_on_demotion in tests/test_move_state_consistency.py. ruff check/format pass, pyright 0 errors, both new tests pass.
- Findings: 
- Mitigations: 
