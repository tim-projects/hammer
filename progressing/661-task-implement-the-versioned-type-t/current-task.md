---
Task: 661-task-implement-the-versioned-type-t
---

- Progress:
  - Implemented immutable versioned workflow definitions and registry for exactly eight public task types.
  - Persisted workflow identity/version (`Wf`/`Wv`) on new and converted records.
  - Routed transitions, inventory, list/show/status, doctor, cleanup, guards, hooks, and CLI choices through the registry; invalid metadata fails closed before mutation.
  - Added focused registry tests (7 passed) and corrected the existing epic-conversion expectation to include the epic workflow metadata.
  - Implementation commit: `56edaa38` (`Implement versioned type workflow registry`).
  - Ruff lint/format and `git diff --check` pass.
