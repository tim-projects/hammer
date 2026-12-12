---
Task: 378-task-block-manual-archive-and-delet
---

Implementation commit: 4f4ff881 Block manual archive and delete

Root-cause change:
- Public tasks move now rejects explicit and chained ARCHIVED targets before mutation; a targetless move on DONE reports the automated grace period.
- Public tasks delete keeps the first rejection step, but any confirmation attempt is refused with MANUAL_DELETE_FORBIDDEN and cannot physically delete the record.
- Internal automation uses _move_logic, so AutoArchiveHook and the list sweep can still archive automatically.
- The seven-day grace policy is AUTO_CLEANUP_GRACE_PERIOD_SECONDS in tasks_ai/constants.py, shared by move messaging, AutoArchiveHook, DONE archival, and aged ARCHIVED/REJECTED cleanup.
- The list sweep removes aged ARCHIVED and REJECTED records and commits each deletion through commit_task_paths.

Exact verification evidence:
- `python3 -m pytest -q tests/test_task_378_automatic_cleanup.py tests/test_tasks.py::TestTasksAI::test_auto_archival tests/test_pipeline_documentation.py` -> 8 passed, 7 subtests passed in 39.38s.
- `./hammer check lint` -> CHECK lint: PASS.
- `git diff --check` -> pass.
- Focused task-owned tests: tests/test_task_378_automatic_cleanup.py (5 passed in 1.38s).
- Full `./hammer check all` was not run because the exclusive tasks-ai validation slot is occupied by task 649, as instructed.

Known legacy-test conflicts (left to paired user-test task 379, not broadened here):
- tests/test_tasks.py::TestTasksAI::test_full_lifecycle still expects a manual ARCHIVED move to succeed and now fails with MANUAL_ARCHIVE_FORBIDDEN.
- tests/test_runtime_migration_removal.py::RuntimeMigrationRemovalTest::test_current_delete_mark_confirmation_still_works and tests/test_runtime_migration_removal_user.py::RuntimeMigrationRemovalUserTest::test_current_delete_mark_and_confirmation_remain_operational still expect confirmed permanent deletion.
- tests/test_tasks_modular.py::test_move_and_delete and tests/test_store_writes.py::TestStoreCommitsAreScopedPerCommand::test_permanent_delete_commits_only_its_own_task still pin the old two-step deletion contract.
