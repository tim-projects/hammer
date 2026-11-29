Read-only pass, 2026-11-26, against main `fbb757d3`. Sources: tasks_ai/git_service.py
(`merge_branches` :424-445, `_merge_branches_locked` :447-560, `before` captured :505,
push-rejection block :532-553), tasks_ai/pipeline_hooks.py (`ProdReadyCheckHook`
:344-485, lock now only around :447), tasks_ai/utils.py (`merge_lock` :58-78,
`_merge_lock_dir` :34-55), tests/test_prod_ready_check.py (515's four cases),
tests/test_merge_lock_guard.py (513's linked-worktree case), plus the 515 diff
`c52e3f0b..fbb757d3` and the 513 diff `66127b96^1..66127b96`.

Findings:
- The rollback already has both shas in hand (`before` at :505 and FETCH_HEAD), so the
  ancestor guard is a three-line addition, no extra git calls.
- Skipping the check when `provisioning` is already an ancestor of `origin/<default>` is
  safe: the gate exists to validate the accumulated merge, and a merge that is already
  contained needs no validation before the (no-op) merge happens.
- The task record dir exists while the hook runs (`task_path` is on disk), so the in-flight
  marker has a natural home and the existing `finally: cleanup()` already gives one place
  to clear it.
- `os.makedirs` in the fallback is only needed when git works and the common dir somehow
  does not exist, which never happens; removing it cannot regress the happy path.