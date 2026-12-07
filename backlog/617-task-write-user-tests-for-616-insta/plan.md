1. 1. Design hook validation logic: check for task-id pattern in commit messages, verify stage refs exist
2. 2. Create pre-receive hook script for server-side enforcement
3. 3. Create pre-push hook for client-side enforcement (optional but recommended)
4. 4. Add `hammer hooks install` command to deploy hooks to .git/hooks/
5. 5. Integrate with hammer init to auto-install hooks
6. 6. Add tests for hook blocking direct cherry-pick/merge to main
7. 7. Document hook behavior and bypass procedure for emergencies