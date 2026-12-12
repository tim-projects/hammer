---
Task: 647-issue-bug-fix-task-worktree-paths-so
---

Two normal PROGRESSING-to-TESTING attempts failed closed. Attempt 1 failed lint/unref on four unused helpers; commit f6783f78 removed them and focused checks passed. Attempt 2 reached the full suite and exposed 53 compatibility failures (96 passed) with a shared root cause: initial move to PROGRESSING returns WORKTREE_CONFLICT because relocation runs before worktree registration. Task remains PROGRESSING. The agent is fixing the root cause without weakening tests, then will rerun focused regression coverage before one new normal transition. No gate was bypassed and shared validation config is unchanged.