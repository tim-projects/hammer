---
Task: 618-issue-check-py-missing-from-non-tasks-ai-repos-breaks-pipeline-done-gate
---

- Progress: Implemented fix in tasks_ai/validation.py run_tool(): when check.py is absent from the passed script_path (downstream repo worktree), fall back to install_dir/check.py (tasks-ai installation). If neither exists, keep the existing CHECK_TOOL_MISSING error. This keeps the PROVISIONING -> DONE gate running validation against the repo's configured tools.
- Added regression test test_run_tool_falls_back_to_installation_check_py_when_missing in tests/test_prod_ready_check.py verifying run_tool falls back to install_dir check.py when the passed path is missing.
- All tests in tests/test_prod_ready_check.py pass (15 passed). test_unref_lint.py failure is pre-existing (timeout value assertion, unrelated to this change).
- Verified criteria: (1) ProdReadyCheckHook no longer fails when check.py absent from worktree; (2) validation falls back to repo's configured tools via install_dir check.py; (3) regression test added; (4) check.py workaround no longer needed.
- BLOCKER: Pipeline promotion (move 618 -> TESTING) hangs at 0% CPU indefinitely. Root cause: the move-to-TESTING gate runs git push to origin (git@github.com:tim-projects/hammer.git), which is unreachable over SSH in this environment, so the process blocks forever waiting on the remote. This is a pre-existing environment limitation unrelated to the code change. Code change itself is complete and verified (lint passes, tests pass). Cannot advance to TESTING/REVIEW/STAGING/DONE without network access to the git remote.
