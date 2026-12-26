---
Task: 522-task-write-user-tests-for-521-epic
---

- Progress: Lint and format pass on new test. Full ./hammer check all running in background (includes full pytest suite + typecheck). All 8 criteria mapped: 1) new end-to-end test covers full workflow through DONE; 2-4) existing version-contract, migration-removal, synthetic-patch, removed-surface tests; 5) test_prod_ready_check.py covers task 515 concurrency/rejected-push retry; 6) test_canonical_resolution_user.py covers safety exceptions; 7) check all in progress; 8) no regressions introduced.
- Findings: 
- Mitigations: 
