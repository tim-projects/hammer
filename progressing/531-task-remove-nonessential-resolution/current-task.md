---
Task: 531-task-remove-nonessential-resolution
---

- Progress: Implemented canonical local main, metadata-only Id/Br resolution, numeric review artifact paths, removed legacy artifact copying/cleanup and unapproved ref fallbacks, and made missing refs/merges/publication remotes fail closed. Preserved Task 515 SHA rollback, remote-target-to-local fallback, and merge-lock common-dir fallback. Focused suites: 34 default/hook tests + 9 canonical tests + 22 audit integration tests passed; approved-exception and store-write regressions passed. Ruff lint/format and pyright pass. Full pinned pytest ran 110 passed, 1 skipped, with one no-remote terminal failure; the affected test now uses the explicit local force path and the separate canonical test proves unavailable remotes fail closed.
- Findings: 
- Mitigations: 
