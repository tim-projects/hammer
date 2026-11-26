---
Task: 499-task-run-prod-ready-checks-before-m
---

- Progress: Implemented the DONE production-readiness gate. It creates a detached worktree at origin/<default>, merges provisioning, runs the merged check.py all, removes the temporary worktree on every path, and only then merges/pushes provisioning into the default branch under the shared merge lock. PROVISIONING->DONE no longer uses the legacy testing/staging/main merge path. Failed hooks now roll back the staged task record so the task remains PROVISIONING.
- Findings: The original DONE transition merged main before enter hooks ran, so an enter-hook could not fail closed. The production check must execute the merged tree's check.py rather than the installer copy.
- Mitigations: Added red, green, bootstrap, and atomic-state regression tests. Focused pipeline suite: 19 passed plus 7 subtests. Full ./hammer check all passed lint, tests, typecheck, and format.
