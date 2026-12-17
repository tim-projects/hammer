---
Task: 717-issue-audit-one-worktree-per-task-li
---

COO correction: the canonical task worktree path convention is , not . Desired invariant: exactly one stable directory per task; promotion switches its checked-out branch in place; cleanup identifies it reliably. Research also extends to common dependency/cache directories and build outputs: classify safe shared caches versus unsafe writable dependencies, and design build outputs under  for deterministic cleanup. Incident: the first researcher accidentally deleted and immediately restored stale branch  at its exact original SHA; that session was stopped and is not accepted as clean evidence. A replacement auditor must perform read-only inspection only.