---
Task: 524-task-write-user-tests-for-523-defin
---

- Black-box user tests in tests/test_version_contract_user.py, driven through
  the public CLI like a user: fresh store records the current version and
  operates normally (create + move to READY).
- Missing and older store versions are refused with STORE_VERSION_UNSUPPORTED
  before any file, ref, or metadata mutation (file digests, store HEAD, store
  status, main-repo refs and dev-repo refs all snapshot-identical).
- Missing and older record versions are refused with RECORD_VERSION_UNSUPPORTED
  the same way, across every mutating command (move, modify, checkpoint,
  link); nothing re-stamps the record.
- The documented manual migration is proven end to end: aging the store and the
  record, then 'tasks config set store_version 1' plus 'Rv: 1' in the record
  restores service.
- 'tasks --version' reports the release version from the shared source of truth.
- Real-world proof during this task's own promotion: the store gate refused
  task 524's pre-contract record with the actionable error, the documented
  manual migration (adding Rv) cleared it, and the move succeeded.
