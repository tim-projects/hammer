---
Task: 728-task-write-user-tests-for-727-make
---

- Progress: Done. Committed 61fda157 '[728] Add CLI-level user tests for crash-atomic task moves' (tests/test_task_728_user_tests.py) on branch 728-PROGRESSING. 3 tests pass: normal CLI move lands one record; post-publication crash recovered by CLI startup to exactly one canonical record with unrelated record byte-identical; pre-publication crash rolled back to source. hammer check all: lint PASS, test PASS, typecheck PASS, format PASS, debug PASS.
- Findings: 
- Mitigations: 
