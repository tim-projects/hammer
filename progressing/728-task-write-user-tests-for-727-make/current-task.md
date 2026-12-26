---
Task: 728-task-write-user-tests-for-727-make
---

- Progress: Implemented tests/test_task_728_user_tests.py: 3 CLI-level regression tests for crash-atomic moves (normal move lands in one state folder; post-publication crash recovered by CLI startup to exactly one canonical record; pre-publication crash rolled back to source; unrelated task record left byte-identical). All 3 tests pass. hammer check all: lint PASS, test PASS, typecheck PASS, format PASS, debug PASS. Ready to commit.
- Findings: 
- Mitigations: 
