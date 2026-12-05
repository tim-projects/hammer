---
Task: 537-task-add-the-vnext-release-regressi
---

- Progress: Consolidated the complete 22-file release matrix in one run: PASS (178 tests, 342 subtests). Checklist now records exact focused command and unique count. The remaining final requirement is an isolated complete pytest/check-all run; unrelated task validation runs are still active.
- Findings: Release checklist counts were stale and did not name every matrix regression file; updated docs/VNEXT_RELEASE_CHECKLIST.md with exact focused command and current observed counts. Doctor remains green but reports 440 legacy branch/worktree findings owned by tasks 581, 583, 587, 589, and 595.
- Mitigations: No runtime fallback or automatic migration implementation was found. Final isolated check all will be rerun after concurrent repository-wide pytest runs finish.
