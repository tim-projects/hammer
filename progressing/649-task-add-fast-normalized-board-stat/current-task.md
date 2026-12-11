---
Task: 649-task-add-fast-normalized-board-stat
---

Implementation commits: `1f81ca4f` (normalized board status reporting), `e89c4823` (remove obsolete task corruption flag), `ed1240f7` (advertise `tasks status`), and `0d2b6dde` (document `tasks status` in the JSON flag matrix). Main-sync commits are `a768ad53` and `c7a6dac5`.

Focused evidence:
- `python3 -m pytest -q tests/test_status_reporting.py tests/test_show_all.py tests/test_show_complete.py` -> `18 passed in 873.88s (0:14:33)`.
- Later focused rerun after the validation fixes -> `18 passed in 341.49s (0:05:41)`.
- `./hammer check lint` -> PASS; `./hammer check typecheck` -> PASS; `./hammer check format` -> PASS; `./hammer check debug` -> PASS.
- `git diff --check` -> clean before each commit.

Standard-suite evidence:
- Attempt 1: lint found the task-owned obsolete `Task.corrupted` attribute; pytest timed out after 90 minutes while tasks 589, 575, and a hammer-agent transition ran concurrent validators.
- Attempt 2: lint/typecheck/format/debug passed; pytest timed out after 90 minutes while task 655 ran concurrently.
- Attempt 3: completed with `148 passed` and two failures: the advertised tasks command inventory omitted `status`, and `test_init_backup` observed a shared `/tmp/.tasks.backup` path under concurrency. Both passed in isolation after the command-inventory fix; the backup test was not task-owned.
- Attempt 4: completed with `148 passed` and one remaining task-owned failure: `docs/JSON_FLAG_MATRIX.md` omitted `tasks status`. The focused documentation and command-inventory tests then passed (`2 passed, 51 subtests passed`), and lint/typecheck/format/debug passed.
- Final single authorized isolated retry: all competing validators were confirmed absent first, but the task-649 validator and pytest were externally killed after 8m25s when another tasks-ai validator started. No result is inferred.

Infrastructure failures are recorded in task 649's `activity.log` and `.tasks/logs/BUGS.md` as BUG-9 (shared `packed-refs.lock` race), BUG-10 (non-atomic shared validation-slot ownership), and BUG-11 (authorized isolated validator externally killed). No force, bypass, shared validation-configuration change, or unrelated worktree mutation was used. Task 649 remains at PROGRESSING because the full-suite criterion is not yet genuinely satisfied.
