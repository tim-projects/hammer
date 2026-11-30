1. 1. `python3 -m pytest tests/test_store_writes.py -q` on current main (task 551's fix stashed).
2. 2. `test_move_clears_legacy_ops_copy` fails at its own `git add -- .ops/staging` (ignored path).
3. 3. `test_archive_hook_pushes_only_the_archived_task` fails with STORE_WRITE_FAIL on `.ops`.