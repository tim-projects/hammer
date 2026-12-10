---
Task: 510-task-write-user-tests-for-509-imple
---

- Progress: Added paired black-box allocator coverage in tests/test_task_id_allocator_user.py and pinned it in the standard pytest/release matrix. Focused allocator suites pass: 16 tests.
- Findings: Task 509's implementation already included internal allocator tests; task 510 needed public CLI coverage for concurrent parent/child allocation, fresh-clone agreement, cleanup preservation of REJECTED/ARCHIVED records, lazy record high-water, local/remote refs, and guard non-allocation.
- Mitigations: No production allocator behavior changed. Tests use isolated --dev stores and temporary clones only.
