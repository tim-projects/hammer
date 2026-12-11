---
Task: 647-issue-bug-fix-task-worktree-paths-so
---

Implementation commit 05a52bc1 [647] Relocate task worktrees by active stage verified after HTTP 100 resume on branch 647-PROGRESSING with a clean worktree. Focused post-commit checks: 29 passed, 9 subtests passed for tests/test_stage_worktree_relocation.py + tests/test_worktree_local_promotion.py + tests/test_worktree_path_ownership.py; Ruff check passed; Ruff format --check passed; git diff --check passed. Prior focused evidence: tests/test_worktree_system.py 4 passed; tests/test_worktree_ownership_user.py 5 passed; tests/test_task_naming_user.py 5 passed. No full standard pipeline was started because task 649 remains PROGRESSING and owns the shared validation slot (active check.py all process observed).