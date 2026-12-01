---
Task: 527-task-remove-runtime-migrations-and
---

- Progress:
  - Removed automatic LIVE-to-DONE migration and automatic legacy identity-file deletion from runtime initialization and startup.
  - Added fail-closed rejection for legacy live store layouts and legacy record versions/branches before doctor can rewrite records.
  - Preserved current DeleteCode confirmation behavior; the startup sweep only touches current-version records.
  - Added focused black-box regression coverage in tests/test_runtime_migration_removal.py and updated affected fixtures/tests.
  - Validation: lint PASS; typecheck PASS; format PASS; focused migration/version/doctor/store suite 49 passed with one transient Git fixture setup failure that passed in isolation.
  - Full pytest was attempted directly; it ran for over 1h39m and stopped at an unrelated transient Git fixture setup failure after 133 passed, 1 skipped.
  - Repository search confirms no executable LIVE migration or legacy identity cleanup implementation remains.
