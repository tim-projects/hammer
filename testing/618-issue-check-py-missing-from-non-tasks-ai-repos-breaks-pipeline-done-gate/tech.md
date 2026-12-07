Bug: `ProdReadyCheckHook` (tasks_ai/pipeline_hooks.py:348-460) calls `cli.run_tool("all", cwd=worktree_path, script_path=<worktree>/check.py)` at line 447-451. `run_tool` executes `<worktree>/check.py all` via subprocess. `check.py` only exists in the tasks-ai checkout, not in downstream repos like hammer-factory. When absent, `cli.error("CHECK_TOOL_MISSING", ...)` raises and `sys.exit(1)` blocks the transition.

Root cause: `check.py` is pipeline infrastructure, not repo-specific code, yet it is expected in every repo's root.

Fix location: `tasks_ai/pipeline_hooks.py` `ProdReadyCheckHook.execute()` — make `check.py` optional; when missing, fall back to running the repo's configured validation tools directly, or locate `check.py` from the tasks-ai installation path.

Reproduction:
1. Use a repo (e.g. hammer-factory) without `check.py` in its root.
2. Merge a task branch through PROVISIONING.
3. Run `hammer tasks move <id> done`.
4. `ProdReadyCheckHook` fires → `CHECK_TOOL_MISSING` → blocked.
