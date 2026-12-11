---
Task: 647-issue-bug-fix-task-worktree-paths-so
---

Implementation commit 05a52bc1 [647] Relocate task worktrees by active stage. Focused evidence: tests/test_stage_worktree_relocation.py (8 passed), tests/test_worktree_local_promotion.py + tests/test_worktree_path_ownership.py + relocation (28 passed, 9 subtests), tests/test_worktree_system.py (4 passed), tests/test_worktree_ownership_user.py (5 passed), tests/test_task_naming_user.py (5 passed). Ruff check passed on all 15 touched Python files; Ruff format --check passed; git diff --check passed. No standard tasks-ai validation slot was started because task 649 remains PROGRESSING and owns the shared slot.