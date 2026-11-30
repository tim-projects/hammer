Two store-write tests fail on current main, both caused by `/.ops/` being ignored by the task-store `.gitignore` (added by task 539, commit d3a0c4b1):

1. `tests/test_store_writes.py::TestCheckpointStoreWrites::test_move_clears_legacy_ops_copy` fails in its own setup: `git add -- .ops/staging` is rejected ("The following paths are ignored by one of your .gitignore files: .ops"), so the legacy `.ops/staging` copy the test plants can never be tracked.
2. `tests/test_store_writes.py::TestStoreCommitsAreScopedPerCommand::test_archive_hook_pushes_only_the_archived_task` fails with `STORE_WRITE_FAIL` ("paths are ignored: .ops") when the archive path stages the move's `.ops/staging` copy.

Both pre-date task 551 (they fail with only move.py reverted). The store now ignores `.ops`, so any add of an existing-but-untracked `.ops` path fails, and `commit_task_paths`' `_stageable` guard only checks disk-or-index existence, not ignore rules.
