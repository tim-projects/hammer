---
Task: 523-task-define-and-enforce-the-vnext-s
---

- Implemented the shared version source of truth in `tasks_ai/version.py`:
  `APP_VERSION` (CLI release version), `STORE_VERSION` (store config.yaml key
  `store_version`), `RECORD_VERSION` (record metadata key `Rv`).
- `tasks.py` now reports the release version from that module; `--version`
  works without a subcommand (previously it printed help).
- `TasksCLI.__init__` rejects a store whose `store_version` is missing or
  older before any file/ref/metadata mutation (`STORE_VERSION_UNSUPPORTED`).
  Repair commands (`init`, `restore`, `init-hooks`, `upgrade`, `config`) run
  on an unversioned store so the operator always has a way forward.
- Each mutating command (`move`, `modify`, `checkpoint`, `delete`, `link`,
  `unlink`, `verify`, `audit`, `undo`, `mount`, `reconcile <target>`) fails
  closed at entry on a record whose `Rv` is missing or older
  (`RECORD_VERSION_UNSUPPORTED`). No automatic migration anywhere.
- `init` stamps `store_version`; `create` stamps `Rv` on both the task and
  its paired test task. `tasks config set store_version <n>` is the
  documented manual store migration (key added to ALLOWED_CONFIG_KEYS).
- New error codes registered in data/errors.json and data/hints.json with
  actionable WHAT/WHY/HOW/CONSEQUENCE hints.
- Verified by hand in a scratch dev store: fresh init stamps the version,
  records carry Rv, old/missing store version and old/missing record version
  are rejected with zero file, ref or store-commit changes, and the manual
  repair path restores normal operation.
- Pre-existing failures unrelated to this task (verified by stash on a clean
  tree): tests/test_store_writes.py::test_move_clears_legacy_ops_copy,
  ::test_move_commits_the_audit_sibling,
  TestStoreCommitsAreScopedPerCommand::test_archive_hook_pushes_only_the_archived_task.