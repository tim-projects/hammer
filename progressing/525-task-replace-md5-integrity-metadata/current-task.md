---
Task: 525-task-replace-md5-integrity-metadata
---

- Progress: Implemented SHA-256-only approval (ApSha256), review receipts, and audit (patch_sha256); advanced RECORD_VERSION to 2 so legacy MD5 records fail closed. Updated fixtures and added format/tamper/legacy rejection coverage. Focused suite: 30 passed, 3 subtests passed. Lint, typecheck, and format pass. Full suite: 450 passed, 1 skipped, 13 unrelated failures in guard/prod-ready/store-writes/task-id/temp-cleanup/worktree-local-promotion; no changed module appears in those failures.
- Findings: 
- Mitigations: 
