# Legacy task-record migration

`scripts/migrate_legacy_task_records.py` converts legacy task-origin records to
final code-workflow metadata without changing folders, branches, worktrees,
Git refs, task content, or relationships.

The utility uses only the Python standard library. It never imports Hammer
internals, invokes Git, or changes repository state.

## Safety contract

- `--board` is required. The script never infers a board from the current
  directory.
- Dry-run is the default. Apply requires both `--apply` and
  `--confirm MIGRATE-LEGACY-TASKS`.
- Selection uses metadata only. Folder names, titles, and CLI output are not
  selection inputs.
- Only these records are candidates:
  - `Ty=task` with both `Wf` and `Wv` absent;
  - `Ty=task`, `Wf=generic-task-workflow`, `Wv=1`;
  - `Ty=code`, `Wf=code-delivery-workflow`, `Wv=1`.
- Partial, unknown, mismatched, malformed, duplicate-ID, and missing-type
  records are rejected and never inferred from their folder name.
- Task-origin candidates become `Ty=code`, `Wf=code-workflow`, `Wv=1` and get
  `LegacyOrigin={"Type":"task","Workflow":"generic-task-workflow"}`.
- Obsolete code candidates keep `Ty=code`, change to `Wf=code-workflow`,
  `Wv=1`, and get
  `LegacyOrigin={"Type":"code","Workflow":"code-delivery-workflow"}`.
- Every other metadata field, all sibling artifacts, and the historical
  folder and branch names are preserved.

Candidate totals are computed from the supplied board at execution time. Audit
inventory totals are evidence snapshots, not migration limits: the utility does
not hard-code candidate IDs or expected counts. It applies the exact metadata
predicates to every record found on the board supplied to it.

## Dry run

```bash
python3 scripts/migrate_legacy_task_records.py --board /path/to/.tasks
```

The JSON report contains sorted candidate, untouched, and rejection ledgers.
Each candidate includes its before/after SHA-256 and exact metadata delta.
Dry-run does not create `.hammer-lock` or write board files. It reports
`preservation_verified=false` until apply completes and explicitly records that
no Git command or Git path mutation occurred.

Review every rejection before applying. A rejection remains unchanged.

## Apply

Stop other board writers and take an independent board backup first. Then run:

```bash
python3 scripts/migrate_legacy_task_records.py \
  --board /path/to/.tasks \
  --apply \
  --confirm MIGRATE-LEGACY-TASKS
```

Apply uses the board's shared `.hammer-lock`, creates a verified backup outside
the live state folders, journals each transaction step, writes each `meta.json`
through a flushed temporary file plus atomic replace, and verifies the final
hashes. If a write or verification fails, already-written files are restored
from the backup and the command exits nonzero.

The JSON report identifies the backup path, backup-manifest SHA-256, and
rollback-journal path. Backups default to a sibling of the board named
`<board>.migration-backups`; use `--backup-root` to select another location.

## Rollback

Restore the exact original metadata bytes from an apply backup:

```bash
python3 scripts/migrate_legacy_task_records.py \
  --board /path/to/.tasks \
  --rollback /path/to/backups/run-...
```

Manual rollback refuses to overwrite metadata whose current hash is neither
the recorded before hash nor the recorded after hash.

## Git and worktree safety

The script has no Git integration. It does not read Git state as a selection
input and does not create, rename, delete, merge, push, fetch, checkout,
commit, amend, reset, rebase, or prune refs, branches, commits, or worktrees.
It changes only candidate `meta.json` files. The existing `Br` value remains
unchanged, so existing branch and worktree registrations remain valid.
