---
Task: 528-task-write-user-tests-for-527-remov
---

- Progress: Added black-box user tests covering legacy LIVE rejection without move/delete, preservation of legacy counters and worktree manifests, doctor rejection of legacy slug branches, no rewrite of rejected legacy stores or records, and current delete-mark confirmation. Focused migration/doctor suite: 14 passed. Full hammer check all: lint, test, typecheck, format, and debug passed.
- Findings: Task 527 implementation already rejects legacy live layouts, legacy record versions, and slug branches. The missing layer was black-box verification that rejected public commands leave the complete legacy store unchanged and that current delete confirmation still works.
- Mitigations: Used isolated per-test dev stores and SHA-256 tree snapshots; invoked only public CLI commands; made no production-code changes.
