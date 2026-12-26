---
Task: 724-task-write-user-tests-for-723-make
---

- Progress: Added independent user-level regression tests in tests/test_task_724_user_tests.py: no-op demote preserves state/Rc/metadata bytes/mtime and does not call cli.move; no-op leaves unrelated task records untouched; real demotion transitions state and clears Rc. All via public repo.cmd_demote. New + existing demote tests: 5 passed. ruff check + format clean. Pending: ./hammer check all gate, then commit.
- Findings: 
- Mitigations: 
