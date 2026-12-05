---
Task: 537-task-add-the-vnext-release-regressi
---

- Progress: Fixed the complete-suite temp cleanup regression to use a private TMPDIR for its nested pytest process. The test previously scanned global /tmp and failed when unrelated concurrent Hammer tests created hammer_* paths; it now passes under concurrent load (8 tests, 87 subtests with the matrix guard).
- Findings: The release suite had one order/concurrency-dependent test: tests/test_temp_cleanup.py observed global /tmp state rather than state owned by its nested test process.
- Mitigations: No runtime fallback or automatic migration implementation was found. Final isolated check all will be rerun after concurrent repository-wide pytest runs finish.
