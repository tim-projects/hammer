---
Task: 534-task-write-user-tests-for-533-remov
---


- Progress:
  - Added `tests/test_removed_surface_user.py` covering removed-command rejection, the complete supported CLI inventory, dead-file absence, removed-import absence, shared check entrypoints, and current documentation.
  - Removed the stale `repo promote` entry from `docs/JSON_FLAG_MATRIX.md` and clarified that auto-detected aliases exist only where command names are unambiguous.
  - Added the focused regression module to `PINNED_PYTEST_ARGS` so the standard validation gate runs it.
  - Focused result: 5 passed, 68 subtests passed.
  - Full `./hammer check all` result: lint, test, typecheck, format, and debug all passed (15m 13s).