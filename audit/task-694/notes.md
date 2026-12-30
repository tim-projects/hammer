# Task 694 notes

## Independent test boundary

- `tests/test_legacy_task_migration_user.py` imports no Hammer or migration
  internals. It invokes the script with `sys.executable`, the script path, and
  public CLI arguments, then inspects the JSON report and resulting board
  files.
- Fixtures create isolated temporary boards with the required state folders.
  They never use the repository's live `.tasks` store.
- The Git-non-interference test supplies a failing fake `git` executable on
  `PATH`; apply still succeeds and the fake executable is never called. A
  separate sentinel repository proves refs, worktree registration, and status
  are unchanged.

## Coverage notes

- The dynamic-count fixture creates 337 candidates, exceeding the historical
  audit snapshot count without treating any count as a cap.
- The rollback fixture checks exact original bytes, manifest hashes, journal
  steps, and refusal to overwrite externally changed metadata.
- The atomicity fixture makes the second candidate directory unwritable. The
  first write succeeds, the second write fails, and the CLI reports that the
  migration was rolled back; both originals are restored.
- Historical folder names, non-metadata artifacts, `Br`, `Pt`, `Bl`, unknown
  metadata fields, all state-folder locations, and a sentinel branch/worktree
  remain unchanged.

## Compatibility and documentation

The existing `docs/LEGACY_TASK_MIGRATION.md` already gives dry-run, apply, and
rollback examples plus the preservation and Git-safety guarantees. No
documentation change was needed.
