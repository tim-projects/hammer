---
Task: 571-issue-separate-pr-approval-patches-f
---

- Progress: Added canonical .tasks/review/<id>/approval-patches directory and routed approval refresh/hash checks there. Added regression test proving approval refresh leaves audited review patch bytes unchanged. Focused PR tests: 10 passed, 3 subtests passed. Full ./hammer check all passed lint/test/typecheck/format/debug.
- Findings: approval_patch_dir previously aliased review_patch_dir, so PR approval invalidated the audit hash by design.
- Mitigations: No audit, proof, or approval validation was weakened; artifact scopes are now independent.
