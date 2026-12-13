---
Task: 541-task-migrate-the-shared-task-store
---

Owner correction (this session): "no branch" is not a deletion reason - remote copies likely exist.
Verified against the store's git history:
- `origin/tasks` is a strict subset of the local store: 132 local-only commits, 0 remote-only
  (`git rev-list --left-right --count tasks...origin/tasks` -> 132 0). The remote holds nothing
  the local store does not already have.
- Of the 99 content-less records, 98 never held a single `.md` part in ANY ref (checked with one
  `git log --all --name-only` pass over the whole store). Exactly one record ever had content.
So restore-from-remote is not a path for these records; the keep-or-reject decision is per-record
and deliberate, exactly as the owner directed:
- BACKLOG never-actioned (10): the only keep-or-reject set - recreate or reject.
- Active-state shells (23 PROGRESSING/REVIEW with no content, no branch): child 2 fixes the label
  first, then the same decision.
- Terminal records (65 DONE/ARCHIVED/REJECTED with no content): kept, no restore, migrated by
  child 3. Not rejected.
Checklist regenerated as v2 with these buckets (1231 checkboxes) into this epic's criteria.md.
