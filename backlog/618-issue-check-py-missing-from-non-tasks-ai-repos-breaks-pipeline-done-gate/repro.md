1. Use a repo that uses tasks-ai pipeline tooling but does NOT have check.py in its root (e.g. hammer-factory before the workaround).
2. Create a task with a branch and merge it through PROGRESSING → TESTING → REVIEW → STAGING → PR → PROVISIONING.
3. Approve the task (`hammer tasks modify <id> --approve`).
4. Run `hammer tasks move <id> done`.
5. ProdReadyCheckHook creates a worktree, merges provisioning, attempts to run <worktree>/check.py all.
6. check.py does not exist → CHECK_TOOL_MISSING → sys.exit(1) → task remains in PROVISIONING.

Expected: done transition proceeds with validation running against merged provisioning worktree using repo's configured tools.
