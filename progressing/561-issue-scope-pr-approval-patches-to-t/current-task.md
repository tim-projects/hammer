---
Task: 561-issue-scope-pr-approval-patches-to-t
---

Canonical fix includes task 563's already-tested fixture stabilization to remove the circular validation blocker: every fixture Git setup command disables background maintenance and failures expose stderr. Focused combined suite: 12 passed, 3 subtests passed. Ruff lint/format clean.