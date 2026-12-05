---
Task: 537-task-add-the-vnext-release-regressi
---

- Progress: Task 537 activated after repairing seven stale child blocker filenames. Verified all 14 prerequisite children and child user-test task 538 are DONE. Release matrix guard passes (4 tests, 65 subtests); focused matrix coverage passes (183 tests, 410 subtests across executed groups); negative vNext coverage passes (36 tests, 68 subtests); complete pytest collection reports 548 tests with no collected skips/xfails; runtime audit finds no migration functions; tasks doctor exits 0 with 440 scoped legacy ref/worktree findings. Initial check all passed lint/typecheck/format/debug but pytest hit the 60-minute timeout due three concurrent repository-wide pytest runs.
- Findings: Release checklist counts were stale and did not name every matrix regression file; updated docs/VNEXT_RELEASE_CHECKLIST.md with exact focused command and current observed counts. Doctor remains green but reports 440 legacy branch/worktree findings owned by tasks 581, 583, 587, 589, and 595.
- Mitigations: No runtime fallback or automatic migration implementation was found. Final isolated check all will be rerun after concurrent repository-wide pytest runs finish.
