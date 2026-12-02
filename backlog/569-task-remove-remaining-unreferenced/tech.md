Post-task-533 `unref` scan findings covered by this task:

Genuine unused test helpers (3):

- `tests/test_move_state_consistency.py`: `task` attribute
- `tests/test_store_writes.py`: unreferenced `store_git` method in the class at the reported location
- `tests/test_tasks.py`: `git_checkout` method

Confirmed analyzer false positives that must remain narrowly baselined (2):

- `tests/hammer_test_base.py`: `MockGitRemote` is imported and used by `tests/test_repo.py`.
- `tests/test_dev_repo_reclamation.py`: `runTest` is required by the `unittest` convention.

This task removes the three genuine helpers and their baseline entries while retaining only the two confirmed false-positive overrides.
