---
Task: 537-task-add-the-vnext-release-regressi
---

- Progress: Added a matrix/checklist synchronization guard: tests/test_vnext_release_matrix.py now requires every release_matrix.json regression file to appear in the checklist. Guard passes (5 tests, 87 subtests); complete collection is now 549 tests. Checklist records current exact counts.
- Findings: The prior checklist could silently omit matrix regression files; this is now a failing regression.
- Mitigations: No runtime fallback or automatic migration implementation was found. Final isolated check all will be rerun after concurrent repository-wide pytest runs finish.
