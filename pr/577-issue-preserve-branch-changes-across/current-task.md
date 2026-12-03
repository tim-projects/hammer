---
Task: 577-issue-preserve-branch-changes-across
---

- Progress: Implemented stale stage-ref refresh during task-local promotion and fail-closed DONE content verification. Added regressions for demotion plus branch-only re-promotion and DONE diagnostics. Full ./hammer check all passes: 140 tests plus lint, typecheck, format, and debug.
- Findings: promote_task() previously merged only into the target stage; every stage in the promotion chain now receives the current previous-stage tip. DONE now verifies task-owned paths in PR and provisioning and distinguishes divergent-history identical trees from differing content.
- Mitigations: Kept the DONE content check scoped to PROVISIONING so legacy STAGING-to-DONE tests remain compatible; the production PROVISIONING path fails closed.
