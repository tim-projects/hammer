---
Task: 534-task-write-user-tests-for-533-remov
---


- Progress: Post-merge review found the provisioning audit was stale. Re-reviewed the refreshed 19-patch bundle, verified merge-tree preserves tasks 526/527, and confirmed the exact merged tree passes 5 focused tests with 68 subtests. Demoted to refresh review receipts, audit, and regression proof.
  - Added `tests/test_removed_surface_user.py` covering removed-command rejection, the complete supported CLI inventory, dead-file absence, removed-import absence, shared check entrypoints, and current documentation.
  - Removed the stale `repo promote` entry from `docs/JSON_FLAG_MATRIX.md` and clarified that auto-detected aliases exist only where command names are unambiguous.
  - Added the focused regression module to `PINNED_PYTEST_ARGS` so the standard validation gate runs it.
  - Focused result: 5 passed, 68 subtests passed.
  - Full `./hammer check all` result: lint, test, typecheck, format, and debug all passed (15m 13s).