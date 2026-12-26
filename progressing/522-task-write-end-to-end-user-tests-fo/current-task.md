---
Task: 522-task-write-user-tests-for-521-epic
---

- Progress: Wrote tests/test_vnext_legacy_removal_user.py: end-to-end CLI test covering create -> move -> review -> approval -> PR -> provisioning -> DONE. Test passes (36s). Existing child-task user tests cover criteria 2-6: version gate (test_version_contract_user.py), MD5/SHA-256 (test_sha256_integrity_user.py), migration removal (test_runtime_migration_removal_user.py), synthetic patches (test_synthetic_audit_patch_removal_user.py), canonical resolution/safety exceptions (test_canonical_resolution_user.py), dead code (test_removed_surface_user.py), migration script/guide (test_legacy_task_migration_user.py, test_vnext_migration_guide_user.py). Task 515 concurrency/rejected-push retry covered by test_prod_ready_check.py. Need to run ./hammer check all and full pytest suite.
- Findings: 
- Mitigations: 
