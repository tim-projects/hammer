1. 1. Reproduce: move any task to DONE and inspect `git -C .tasks status --porcelain` for dangling ' D review/<id>/patches/...' entries.
2. 2. Trace the DONE-path hook that removes review artifacts and find why the deletion bypasses the store commit (compare with the move path that task 334 fixed).
3. 3. Stage and commit the deletion in the same transaction, or let the existing scoped-commit helper own it.
4. 4. Add a regression test and run the pinned pytest suite.