---
Task: 536-task-write-user-tests-for-535-publi
---

- Progress: Added isolated black-box coverage for the vNext migration guide and corrected two executable-example defects. Verification: python3 -m unittest tests.test_vnext_migration_guide tests.test_vnext_migration_guide_user -v (10 passed); ruff check/format focused files passed; ./hammer check all passed (lint, test, typecheck, format, debug).
- Findings: 
- Mitigations: 
