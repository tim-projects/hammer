---
Task: 715-issue-hammer-bug-prod-check-worktree
---

PM correction: tasks-ai board ownership only. Prior criteria requiring completion of epic-sales-desk tasks were excluded. Local acceptance is the tasks-ai implementation, focused/scratch verification, and normal tasks-ai pipeline promotion. Existing implementation is preserved in the dedicated worktree, but it is based on an older main and requires reconciliation, revalidation, commit, and promotion. Validation evidence is currently non-conclusive because the repository check exceeded its 90-minute test timeout under overlapping host load, and task 733 owns restoring unref in temporary production worktrees.