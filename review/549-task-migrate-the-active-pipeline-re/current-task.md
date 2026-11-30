---
Task: 549-task-migrate-the-active-pipeline-re
---

Migration executed (this task, by hand per the 523 contract - no automatic migration path):

Batch 1 - READY, 16 records, store commit 07ad2a12:
  493, 510, 521, 522, 526, 528, 529, 530, 531, 532, 533, 534, 535, 536, 537, 538
Batch 2 - PROGRESSING, 2 records, store commit 3836d6fe:
  425, 431
Already current, untouched: 541 (READY), 527, 525 (PROGRESSING).

Evidence:
- Store was clean (porcelain empty) before each batch; after each batch the only
  delta was exactly the targeted meta.json files (asserted in the migration script).
- Each meta.json gained exactly "Rv": 1; existing keys unchanged. Appending a JSON
  key necessarily moves the trailing comma on the previous last key
  ("ApBase": "" -> "ApBase": ","); no value changed and the CLI's own writes
  produce the same shape.
- Post-migration verification: `tasks checkpoint 493` (a mutating command on a
  migrated record) succeeds - before the batch it was refused with
  RECORD_VERSION_UNSUPPORTED; `tasks show 521` succeeds.
- Store verification: every active-state record with Id > 400 now carries Rv
  (scan: none missing).

Pre-existing observations (NOT caused by this migration; for epic 541's children):
- `hammer guard scan`: 62 findings, all on ids <= 403 (42 duplicate-id,
  10 duplicate-remote-id, 5 worktree path drift, 2 orphan, 2 nonconformant,
  1 state duplicate). Nothing on 425/431/493/510/521-538.
- `hammer doctor`: 426 issues of the same legacy character (worktree path, Br and
  directory-name mismatches from the 30-char slug truncation rule). None introduced
  by this migration; the Rv stamp cannot change a directory name.
