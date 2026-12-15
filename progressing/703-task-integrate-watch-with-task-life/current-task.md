---
Task: 703-task-integrate-watch-with-task-life
---

- Progress: Implemented and validated optional tasks-ai lifecycle status publication for hammer-agent /watch; committed 57aa9746.
- Findings: Tasks-ai now publishes distinct watcher-compatible snapshots after successful required lifecycle moves, using the canonical repo root; task-id 0 remains hammer-agent-owned. Stable hammer-agent lacks /watch; dev build contains it.
- Integration: tasks-ai publishes after a successful move, uses the canonical main repository root so worktree and PM paths agree, maps each required lifecycle state to a distinct hammer-agent status, skips task-id 0, and treats publication as best-effort.
- Validation: ./hammer check all passed lint, tests, typecheck, format, and debug. Focused tests: tests/test_watch_integration.py (9 passed). Adjacent transition coverage: tests/test_all_transitions.py, tests/test_pr_provisioning_states.py, tests/test_move_state_consistency.py (10 passed, 3 subtests passed). tests/test_move_state_consistency.py has two pre-existing failures caused by its create helper also creating companion task 2; the failures reproduce independently of this change.
- External blocker: The installed stable hammer-agent lacks /watch, so live PM /watch delivery requires installing or promoting a hammer-agent build containing the watcher. No hammer-agent repository files were modified.
