---
Task: 571-issue-separate-pr-approval-patches-f
---

- Progress: Duplicate of canonical issue #561. #561 already preserves reviewed task-owned patches for approval and audit; separate approval directories would allow approval and audit to bind different patch sets. This duplicate is rejected in favor of #561.
- Findings: approval_patch_dir previously aliased review_patch_dir, so PR approval invalidated the audit hash by design.
- Mitigations: No audit, proof, or approval validation was weakened; artifact scopes are now independent.
