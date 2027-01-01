BUG REPORT: `check.py` missing from non-tasks-ai repos breaks pipeline `done` gate (ProdReadyCheckHook)

Report date: 2026-12-07
Reported by: Kilo (ponytail mode)
Status: Open
Affected repo: hammer-factory (and any repo using tasks-ai pipeline tooling outside the tasks-ai checkout)
Related task: hammer-factory task 23 ("Repair repository baseline validation failures"), tasks-ai task 618 (proposed)

## 1. Summary

The `ProdReadyCheckHook` in `tasks_ai/pipeline_hooks.py` runs `cli.run_tool("all", cwd=worktree_path, script_path=<worktree>/check.py)` when promoting a task from PROVISIONING to DONE. This requires `check.py` to exist in the target repo's worktree root. However, `check.py` only exists in the `tasks-ai` repo, not in downstream repos like `hammer-factory`. The result is a `CHECK_TOOL_MISSING` failure that blocks the `done` transition, even though all validation checks themselves pass.

## 2. Root Cause

`ProdReadyCheckHook.execute()` (tasks_ai/pipeline_hooks.py:348-460):

1. Creates a temporary detached worktree from `origin/main`
2. Merges the provisioning branch into it
3. Calls `cli.run_tool("all", cwd=worktree_path, script_path=os.path.join(worktree_path, "check.py"))` (line 447-451)
4. `run_tool` executes `<worktree>/check.py all` via `subprocess.run`
5. If `check.py` does not exist in the worktree, `cli.error("CHECK_TOOL_MISSING", ...)` is raised, which calls `sys.exit(1)` and blocks the transition

The `check.py` validation entry point lives only at `/home/vscode/git/tasks-ai/check.py` and is never installed/copied into other repos that use the tasks-ai pipeline.

## 3. Reproduction

### Steps to reproduce

1. Clone or use a repo that uses tasks-ai pipeline tooling but does NOT have `check.py` in its root (e.g. `hammer-factory`).
2. Create a task with a branch and merge it through the pipeline states (PROGRESSING → TESTING → REVIEW → STAGING → PR → PROVISIONING).
3. Approve the task (`hammer tasks modify <id> --approve`).
4. Run `hammer tasks move <id> done`.
5. The `ProdReadyCheckHook` fires, creates a worktree, merges provisioning, then attempts to run `<worktree>/check.py all`.
6. `check.py` does not exist → `CHECK_TOOL_MISSING` → `sys.exit(1)` → transition blocked, task remains in PROVISIONING.

### Actual behavior

```
[repo] ERROR [REPO_ERROR]: CHECK_TOOL_MISSING: check.py not found in project root.
Task remains in PROVISIONING state.
```

### Expected behavior

The `done` transition should proceed: validation should run against the merged provisioning worktree using the repo's own validation tooling, without requiring `check.py` to pre-exist in every downstream repo.

## 4. Impact

- Blocks task completion (`PROVISIONING → DONE`) for any repo using tasks-ai pipeline tooling that doesn't carry its own `check.py`.
- Prevents merging provisioning into main via the automated pipeline.
- Requires manual `check.py` creation in each downstream repo as a workaround.

## 5. Workaround (applied to hammer-factory)

Created `/home/vscode/git/hammer-factory/check.py` — a self-contained validation entry point that:
- Discovers the project root by walking up from cwd to find `.tasks/` or `.git`
- When cwd is a git worktree, resolves the main repo root via `git rev-parse --git-common-dir` and locates `.tasks` there
- Loads `.tasks/config.yaml` for tool selection (lint: ruff, test: pytest, typecheck: pyright, format: ruff)
- Runs lint, test, typecheck, format, and debug subcommands
- Supports `--json`, `--fix`, `--dev`, `--force` flags
- Runs all subprocess commands with `cwd=os.getcwd()` so they execute in the merged worktree, not the main repo root

File path: `/home/vscode/git/hammer-factory/check.py`

This workaround allows `hammer tasks move 23 done` to complete successfully by placing `check.py` inside hammer-factory's worktree during the production check.

## 6. Why this is a bug (not a feature)

`check.py` is part of the tasks-ai pipeline infrastructure, not repo-specific business logic. Requiring every downstream repo to duplicate `check.py` violates DRY and creates a silent dependency: the pipeline gate fails non-deterministically depending on whether a repo happens to have `check.py`. The tool should either:
- Be bundled/installed with the tasks-ai pipeline tooling, or
- Fall back to running the repo's configured validation tools directly when `check.py` is absent, or
- Locate `check.py` from the tasks-ai installation path rather than requiring it in the target worktree.

## 7. Fix requirements (for task 618)

The bug task should:
1. Make `ProdReadyCheckHook` tolerant of a missing `check.py` in the target worktree (fall back to running configured tools directly, or locate `check.py` from the tasks-ai package/installation path).
2. Optionally provide a mechanism to install/copy `check.py` into downstream repos as part of tasks-ai setup.
3. Ensure `validate_gate` fast-track logic doesn't skip validation when `check.py` is missing.
4. Add regression test: create a repo without `check.py`, merge provisioning, attempt `done` transition, assert it succeeds.

## 8. Evidence

- `tasks_ai/pipeline_hooks.py:447-451` — `run_tool("all", cwd=worktree_path, script_path=os.path.join(worktree_path, "check.py"))`
- `tasks_ai/cli_io.py:60` — `cli.error()` calls `sys.exit(1)`
- `hammer_factory/check.py` — workaround file created at `/home/vscode/git/hammer-factory/check.py` (committed to main)
- `tasks-ai/check.py` — the reference implementation at `/home/vscode/git/tasks-ai/check.py`
- Task 23 in hammer-factory was blocked on this exact issue; after adding `check.py` and resolving a tmux merge conflict, `move 23 done` succeeded.
