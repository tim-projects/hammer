---
Task: 499-task-run-prod-ready-checks-before-m
---

- Progress: Implemented the DONE production-readiness gate. It creates a detached worktree at the exact origin/<default> commit, merges the exact provisioning commit, runs the merged check.py all, removes the temporary worktree on every path, and only then merges/pushes that exact validated tree into the default branch under the shared merge lock. PROVISIONING->DONE no longer uses the legacy testing/staging/main merge path. Failed hooks now roll back the staged task record so the task remains PROVISIONING.
- Findings: The original DONE transition merged main before enter hooks ran, so an enter-hook could not fail closed. A post-check pull could also merge unvalidated remote changes if origin/main advanced during the long check.
- Mitigations: The gate records the validated base and provisioning SHAs, rechecks both after validation, disables pull for the real merge, and passes expected SHAs to the merge operation. Added red, green, bootstrap, concurrent-remote-change, and atomic-state regression tests. Focused pipeline suite: 20 passed plus 7 subtests. Full ./hammer check all passed lint, tests, typecheck, and format.
