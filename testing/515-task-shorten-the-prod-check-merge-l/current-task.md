---
Task: 515-task-shorten-the-prod-check-merge-l
---

- Progress: Split `ProdReadyCheckHook.execute` so fetch, detached provisioning merge, and `check.py all` run without the shared merge lock. The lock now covers only the final re-fetch/SHA verification and main merge.
- Progress: Added push-rejection rollback in `GitService._merge_branches_locked`: fetch the remote target, reset the local target to `FETCH_HEAD`, and fall back to the pre-merge SHA when fetch fails.
- Tests: Added concurrent-merge-during-check, rejected-push rollback/retry, and fetch-failure fallback regressions in `tests/test_prod_ready_check.py`.
- Validation: `python3 -m pytest tests/test_prod_ready_check.py tests/test_merge_lock_guard.py` passed (13 tests).
- Validation: `./hammer check all` passed lint, test, typecheck, and format (11m 26s).
