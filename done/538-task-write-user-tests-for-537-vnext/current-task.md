---
Task: 538-task-write-user-tests-for-537-add-t
---

Implemented the vNext black-box release matrix and checklist.

Coverage added/verified:
- `tests/release_matrix.json` maps every pipeline state, public workflow, removed behavior, and safety guarantee to executable black-box tests.
- `tests/test_vnext_release_matrix.py` enforces area coverage, existing test files, no skipped/xfail tests, and exact checklist commands/results.
- `docs/VNEXT_RELEASE_CHECKLIST.md` records the release matrix, exact commands, observed counts, migration result, and scoped exceptions.
- Restored the formerly skipped dev-mode test to verify the current isolated task worktree.
- Removed the order-dependent guard test's global `tasks_ai` module replacement, which caused stale exception classes and unrelated full-suite failures.
- Updated stale vNext regression assertions for the current 90-minute pytest gate, canonical branch metadata, review-gate flow, worktree archive path, and retained canonical review patches.
- Fixed doctor to ignore numeric `review/<id>/` patch-storage directories, with `tests/test_doctor_review_patch_storage.py`.

Store migration:
- Created and verified a rollback backup under `/tmp/hammer-vnext-migration-20261204T191325Z/` containing store files, repo/store Git bundles, refs, status, worktree manifest, and the reviewed migration script.
- Migrated all 490 records present at migration time: unique numeric IDs, current `Rv: 2`, folder/state agreement, canonical branch metadata, and canonical folders.
- Rejected the 34 empty never-actioned/active shells listed by epic 541 without deleting record content.
- Renamed 213 owned local branches and moved 134 owned worktrees to canonical paths.
- Verified every destination exists, every non-metadata file is byte-identical to the backup, and only `Rv`, `St`, `Br`, `Id`, `Ti`, or `Ty` changed.
- Committed state-scoped store migrations and removed 252 tracked loose legacy review artifacts while preserving numeric patch-storage directories and unrelated untracked files.
- Final store audit: 494 records, all with `Rv: 2`, no duplicate IDs, no tracked loose review artifacts.

Verification:
- Focused release matrix: 5 passed, 65 subtests passed.
- Complete pytest suite: 547 passed, 524 subtests passed, zero skipped/xfailed.
- `./hammer check all`: lint, test, typecheck, format, and debug all PASS.
- `tasks --version`: 1.0.0.
- `tasks -j list`: success.
- `tasks doctor`: exit 0; remaining findings are legacy branch/worktree issues owned by newer board-audit/code-type migration tasks 581, 583, 587, 589, and 595.
