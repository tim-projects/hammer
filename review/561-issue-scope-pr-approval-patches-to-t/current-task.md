---
Task: 561-issue-scope-pr-approval-patches-to-t
---

- Progress: Canonical fix verified in task worktree: PR approval reuses the fresh reviewed task-owned patch set; fallback generation is relative to the default branch and only when no reviewed set exists. Focused PR/approval tests: 10 passed, 3 subtests passed. Full ./hammer check all passed lint/test/typecheck/format/debug.
- Findings: The root cause was refresh_pr_patches writing provisioning-relative patches into the same canonical review directory used by the DONE audit. A concurrent provisioning advance therefore replaced reviewed task files with unrelated/reverse diffs and caused AUDIT_MISMATCH. The fix preserves reviewed content while retaining branch freshness and existing tamper checks. The unrelated store test test_move_clears_legacy_ops_copy remains pre-existing and is tracked by task 559.
- Mitigations: PR approval now reuses the reviewed set only when it is fresh against its recorded task or PR ref; a changed task branch stops with AUDIT_MISMATCH and requires a fresh review. Approval hashes and the DONE audit bind the same patch files. Focused regressions cover the concurrent provisioning advance, task-only approval hashes, audit integrity, and the unchanged edited-patch invalidation behavior.
