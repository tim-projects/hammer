1. 1. Create and promote a task through PR.
2. 2. Demote it to STAGING or REVIEW.
3. 3. Add a commit containing a unique file change only on the original task branch.
4. 4. Re-promote through TESTING, STAGING, and PR.
5. 5. Observe that the existing stage ref can remain an ancestor of the task branch without containing the branch-only commit.
6. 6. The final PR or provisioning tree can omit the unique change while the promotion otherwise succeeds.