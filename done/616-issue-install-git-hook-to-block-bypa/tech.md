Current vulnerability: Users can bypass all Hammer pipeline gates (stage ref validation, regression checks, audit integrity, PR approval) by using `git cherry-pick <commit> main` or `git merge <task-branch>` directly on the main branch. The pipeline only validates when using `hammer tasks move` commands, but git itself allows any direct manipulation of refs.

Solution: Install a git pre-receive hook (server-side) or pre-push/pre-commit hook (client-side) that:
1. Detects when commits are being added to protected branches (main, provisioning, testing, staging)
2. Verifies the commit comes from a valid Hammer pipeline transition (checks for task-local stage refs, audit hashes, etc.)
3. Rejects direct pushes/merges that bypass the pipeline

The hook should be installed via `hammer init` or a new `hammer hooks install` command.
