1. Define and test the directory rule for REVIEW, PROVISIONING, DONE, and ARCHIVED.
2. Add a first-class WorktreeManager stage-transition operation that validates cleanliness, checks out the target branch, and uses git worktree move atomically.
3. Update path-resolution, cleanup, doctor, guard, current, and demotion consumers to agree on the moved path and actual checked-out branch.
4. Add regression tests for promotion, demotion, dirty/conflicting worktrees, concurrent tasks, dependency directories, CLI reporting, guard detection, and cleanup safety.