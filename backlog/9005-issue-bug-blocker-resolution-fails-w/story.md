Task 522 (READY, p1) cannot enter PROGRESSING because its blocker metadata references a directory name that no longer matches the on-disk task directory.

- Task 522 Bl includes "524-task-write-user-tests-for-523-defin".
- Task 524 is DONE, but its on-disk dir in .tasks/done/ is "524-task-write-user-tests-for-523-vnext" (truncated).
- BlockerCheckHook (tasks_ai/pipeline_hooks.py:267) calls cli.find_task(str(b)) with the full blocker string.
- find_task (tasks_ai/task_service.py:12) does an exact non-numeric direct_path match, so "524-task-write-user-tests-for-523-defin" fails to resolve -> returns (None, None) -> blocker treated as incomplete -> BLOCKER_INCOMPLETE.
- Result: 522 blocked; epic 521 (blocked by 522) stuck in READY.
- find_task("733-...") resolves (non-truncated dir); find_task("524-task-write-user-tests-for-523-defin") returns None None.
