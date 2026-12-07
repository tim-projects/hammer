# vNext release regression checklist

Run these commands from the main repository after the release candidates and
their task-store changes are committed.

## Release matrix

The machine-readable source of truth is `tests/release_matrix.json`. It maps
every current pipeline state, public workflow, removed vNext behavior, and
safety guarantee to its black-box regression file. The matrix guard is
`tests/test_vnext_release_matrix.py`.

| Area | Regression coverage |
| --- | --- |
| Pipeline states | `tests/test_all_transitions.py`, `tests/test_audit_verify_integration.py`, `tests/test_pr_provisioning_states.py`, `tests/test_prod_ready_check.py`, `tests/test_worktree_system.py`, `tests/test_move_state_consistency.py`, `tests/test_backlog_to_rejected.py` |
| Public workflows | `tests/test_version_contract_user.py`, `tests/test_cli_endpoints.py`, `tests/test_show_all.py`, `tests/test_audit_verify_integration.py`, `tests/test_pr_provisioning_states.py`, `tests/test_prod_ready_check.py`, `tests/test_removed_surface_user.py`, `tests/test_doctor_guard_anomalies.py`, `tests/test_robustness.py`, `tests/test_help_coverage.py` |
| Removed versions, hashes, branches, artifacts, patches, and commands | `tests/test_version_contract_user.py`, `tests/test_sha256_integrity_user.py`, `tests/test_runtime_migration_removal_user.py`, `tests/test_canonical_resolution_user.py`, `tests/test_synthetic_audit_patch_removal_user.py`, `tests/test_removed_surface_user.py` |
| Concurrency, locking, ID allocation, worktrees, doctor, cleanup, and help | `tests/test_store_concurrency.py`, `tests/test_task_id_allocator.py`, `tests/test_worktree_system.py`, `tests/test_worktree_ownership_user.py`, `tests/test_doctor_guard_anomalies.py`, `tests/test_robustness.py`, `tests/test_help_coverage.py` |
| Task 515 concurrent merge and rejected-push rollback/retry | `tests/test_prod_ready_check.py` |

## Verification commands and results

1. Run the matrix guard and focused release regression files.

   ```bash
   python3 -m pytest tests/test_vnext_release_matrix.py -q
   ```

   Result: PASS (`5 passed`).

2. Run the complete pytest suite. The release requires zero skipped,
   xfailed, or commented-out regression tests.

   ```bash
   python3 -m pytest -q
   ```

   Result: PASS (`547 passed`).

3. Run the project validation gate.

   ```bash
   ./hammer check all
   ```

   Result: PASS (lint, pytest, typecheck, and format all succeeded).

4. Confirm the released version and public task-store state.

   ```bash
   ./hammer tasks --version
   ./hammer tasks -j list
   ./hammer tasks doctor
   git -C .tasks status --short
   ```

   Result: PASS (`tasks version 1.0.0`; JSON list succeeded; doctor exited 0
   and reported 440 legacy branch/worktree findings tracked by tasks 581, 583,
   587, 589, and 595; all 494 records carry `Rv: 2`, IDs are unique, and the
   tracked task-store diff is clean after the vNext migration).

Accepted exceptions: none for the vNext record format. Doctor's remaining
legacy ref/worktree findings are owned by the newer board-audit and code-type
migration tasks and do not reject current record operations. Four unrelated
untracked store files (`SOUL.md`, `current-task.md`, `status.md`, and
`review/571/`) were preserved and excluded from the migration commits.
