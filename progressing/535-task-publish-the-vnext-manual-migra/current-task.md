---
Task: 535-task-publish-the-vnext-manual-migra
---

- Progress:
  - Added `docs/VNEXT_MIGRATION.md` for release 1.0.0, store version 1, and record version 2.
  - Documented fail-closed behavior, manual legacy layout and record conversion, canonical branch/worktree naming, SHA-256 reapproval, canonical review artifact regeneration, legacy identity/scratch cleanup, and current command usage.
  - Linked the guide from `README.md` and `docs/TROUBLESHOOTING.md`.
  - Corrected stale lazy-worktree lifecycle, pipeline, branch, and command references in `docs/spec-worktrees.md` and `docs/TROUBLESHOOTING.md`.
  - Added `tests/test_vnext_migration_guide.py` to bind the guide to the runtime version contract and released CLI help surfaces.
  - Focused tests pass: `tests.test_vnext_migration_guide`, `tests.test_removed_surface_user`, and `tests.test_pipeline_documentation`.
