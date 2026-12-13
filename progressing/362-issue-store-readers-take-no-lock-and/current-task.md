---
Task: 362-issue-store-readers-take-no-lock-and
---

- Progress: Implemented shared store_lock reads across find_task, list/current/show, checkpoint sync, and guard refresh; added focused reader-during-writer, checkpoint attribution, guard cache, and nested-lock regressions. Focused validation: 9 concurrency tests passed; Ruff, format, and unref passed. Repository-wide validation deferred to the PM slot as instructed.
- Findings: Readers now block on LOCK_SH while store mutations hold LOCK_EX; writer command boundaries hold the exclusive lock across the full mutation transaction.
- Mitigations: No validation configuration changed; no dependency added; existing unref baseline reused.
