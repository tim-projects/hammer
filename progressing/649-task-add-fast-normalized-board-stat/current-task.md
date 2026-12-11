---
Task: 649-task-add-fast-normalized-board-stat
---

Implementation commits: `1f81ca4f` (normalized board status reporting), `e89c4823` (remove obsolete task corruption flag), `ed1240f7` (advertise `tasks status`), and `0d2b6dde` (document `tasks status` in the JSON flag matrix). Main-sync commits are `a768ad53` and `c7a6dac5`.

Focused evidence:
- `python3 -m pytest -q tests/test_status_reporting.py tests/test_show_all.py tests/test_show_complete.py` -> `18 passed in 873.88s (0:14:33)`.
- Later focused rerun after the validation fixes -> `18 passed in 341.49s (0:05:41)`.
- `./hammer check lint` -> PASS; `./hammer check typecheck` -> PASS; `./hammer check format` -> PASS; `./hammer check debug` -> PASS.
- `git diff --check` -> clean before each commit.

Final standard validation:
- Before starting, no tasks-ai `check.py all`, task-worktree `check.py all`, or repository-wide pytest process remained.
- `./hammer check all` from `.task-worktrees/649-PROGRESSING` completed in 27m05s with no competing validator.
- Exact result: `CHECK lint: PASS`, `CHECK test: PASS`, `CHECK typecheck: PASS`, `CHECK format: PASS`, `CHECK debug: PASS`.
- The branch remained clean and preserved commits `ed1240f7` and `0d2b6dde`.

Earlier validation attempts and infrastructure failures remain recorded in task 649's criteria/progress history, `activity.log`, and `.tasks/logs/BUGS.md` as BUG-9 (shared `packed-refs.lock` race), BUG-10 (non-atomic shared validation-slot ownership), and BUG-11 (authorized isolated validator externally killed). No force, bypass, shared validation-configuration change, or unrelated worktree mutation was used. No transition was started by this final validation run.
