---
Task: 703-task-integrate-watch-with-task-life
---

- Progress: Task 703 reached DONE and merged to main as b8912d54; implementation commit 57aa9746; final production validation passed.
- Findings: The installed stable hammer-agent (0e14620) has no /watch support; hammer-agent-dev (28e3636) contains the watcher. Its runtime path is XDG_RUNTIME_DIR/<repo-name>-<sha256(repo-root)[:16]>/status/task-<id>.json and its schema requires schema_version=1, positive task_id/pid, string status/details, nonnegative duration_ms, and positive updated_at.
- Integration: tasks-ai publishes after a successful move, uses the canonical main repository root so worktree and PM paths agree, maps each required lifecycle state to a distinct hammer-agent status, skips task-id 0, and treats publication as best-effort.
- Validation: Task-local full validation passed lint, tests (149 passed), typecheck, format, and debug. The final DONE production gate independently passed lint, tests (149 passed), typecheck, format, and debug.
- Review/approval: All three patches were reviewed, audited, verified, regression check PASSED, and PR patch hashes approved against base 57aa9746.
- External blocker: The installed stable hammer-agent lacks /watch, so live PM /watch delivery requires installing or promoting a hammer-agent build containing the watcher. No hammer-agent repository files were modified.
