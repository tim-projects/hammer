## Story
As a tasks-ai maintainer, I need the configured secondary lint tool available in task worktrees so full validation can complete without an environment-only false failure.

## Technical
Task 719's serialized primary Ruff check passed, but `hammer check -j all` reported the configured `repo.lint_secondary=unref` tool missing from both PATH and the worktree venv. The pinned pytest suite also exceeded the wrapper's 90-minute timeout under shared-host load, although a direct serialized run completed with 149 tests and 82 subtests passing. Do not disable or modify validation configuration; restore/install the supported unref executable in the task-local environment and re-evaluate the pytest timeout budget.

## Criteria
- [ ] `unref` is available to configured tasks-ai validation in a fresh task worktree
- [ ] `hammer check -j all` completes successfully without bypassing lint or test checks
- [ ] The pytest timeout behavior is measured and documented under the supported validation environment

## Plan
1. Reproduce the missing unref executable in an isolated task worktree.
2. Restore the supported unref installation without changing validation configuration.
3. Run serialized task-local lint and test validation.
4. Record the successful validation evidence.

## Repro
1. Open a tasks-ai task worktree.
2. Run `./hammer check -j lint`.
3. Observe `Tool 'unref' not found in PATH or venv. Install it or disable repo.lint_secondary.`
