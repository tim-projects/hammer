---
Task: 647-issue-bug-fix-task-worktree-paths-so
---

Remaining focused failure fixed in dc6858fc after preserved fix b83ea204. Root causes: tests cached the old PROGRESSING worktree path after correct stage relocation; DONE returned before merging the active checked-out stage into main; archive checks still used original Br instead of active Wb. Production now merges the active stage into main before relocating to DONE and verifies the active stage branch during archive. Focused validation: relocation 10 passed; worktree/PR integration 8 passed + 3 subtests; auto-archive and conflict regressions 2 passed; Ruff lint/format and git diff --check passed. No repository-wide/full-suite validation run per PM instruction.