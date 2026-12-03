---
Task: 530-task-write-user-tests-for-529-remov
---

- Progress: Added six focused black-box scenarios covering canonical patch bytes, task-store-only changes, central-store immutability, explicit missing/empty behavior, stale patches, and tampered patches. Focused task 530 and scope suites pass (9 tests); related audit suites pass (10 tests); full audit/review integration passes (24 tests).
- Findings: Task 529 removed the synthetic audit fallback, but its own three implementation-oriented tests did not exercise the public tasks audit/tasks review commands or prove that task-store Git state remains untouched.
- Mitigations: The new tests run against isolated real Git repositories and inspect generated patch bytes and central-store status without touching the real task store.
