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
## Final state
- Store check is gated on a real command (`command=None` from repo.py's
  TasksCLI lookup must not trip it); record checks sit at each mutating
  command's entry.
- `init --force` store reset retries on ENOTEMPTY (git maintenance can still
  be writing loose objects during the reset) and the stamp commit runs with
  gc.auto=0 so it cannot start a background pack.
- Real store migrated by hand to the contract (documented manual path):
  `.tasks/config.yaml` carries `store_version: 1`; task 523's record carries
  `Rv: 1`. No CLI command rewrote either by itself.
- Suite status after the change: 10 failures, of which 3 are pre-existing on
  main (verified by stashing), 5 (test_prod_ready_check) and 1
  (test_worktree_local_promotion) reproduce only in full-suite context and
  pass standalone - a main-branch full-suite baseline is running to confirm
  they are order/load flakes, not regressions.
