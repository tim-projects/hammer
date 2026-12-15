---
Task: 703-task-integrate-watch-with-task-life
---

- Progress: Implementation committed at 57aa9746; full validation passed; task advanced through TESTING to REVIEW. Stable hammer-agent lacks /watch; dev build contains the watcher.
- Findings: The installed stable hammer-agent (0e14620) has no /watch support; hammer-agent-dev (28e3636) contains the watcher. Its runtime path is XDG_RUNTIME_DIR/<repo-name>-<sha256(repo-root)[:16]>/status/task-<id>.json and its schema requires schema_version=1, positive task_id/pid, string status/details, nonnegative duration_ms, and positive updated_at.
- Integration: tasks-ai publishes after a successful move, uses the canonical main repository root so worktree and PM paths agree, maps each required lifecycle state to a distinct hammer-agent status, skips task-id 0, and treats publication as best-effort.
- Validation: ./hammer check all passed lint, tests (149 passed), typecheck, format, and debug. Focused tests: tests/test_watch_integration.py (9 passed). Review diff contains exactly tasks_ai/watch.py, tasks_ai/commands/move.py, and tests/test_watch_integration.py.
- External blocker: The installed stable hammer-agent lacks /watch, so live PM /watch delivery requires installing or promoting a hammer-agent build containing the watcher. No hammer-agent repository files were modified.
