---
Task: 532-task-write-user-tests-for-531-remov
---

## Progress

- Added `tests/test_canonical_resolution_user.py` with 10 focused user scenarios covering canonical-only default branches, metadata and artifact locations, fail-closed refs/merges/remotes, task 515 SHA rollback, remote-to-local target fallback, merge-lock common-directory fallback, and the runtime fallback allowlist.
- Added the new suite to `PINNED_PYTEST_ARGS` so the project validation gate always runs it.
- Focused verification: `python3 -m pytest -q tests/test_canonical_resolution_user.py` -> 10 passed.
- Related verification: canonical resolution, prod-ready rollback, and merge-lock suites -> 41 passed.
- Ruff check and format checks pass for the changed files.
- `hammer check all` completed lint, typecheck, format, and debug successfully. The first pytest run timed out under concurrent validation load; two retries exposed a pre-existing `test_repo` clone/checkout race while another validation was active. `tests/test_repo.py` passed alone (3 passed), and the final uncontended `hammer check test` passed (131 tests: 129 passed, 1 skipped, plus the successful new suite).

## Findings

- No production fallback changes were required: task 531 already implemented the canonical resolution contract.
- The repository allowlist remains clean; no unapproved fallback token was found in runtime files.

## Mitigations

- The focused suite is independent and passes in 19 seconds.
- The final full test check passed after concurrent validation contention cleared.
