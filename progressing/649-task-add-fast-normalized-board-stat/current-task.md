---
Task: 649-task-add-fast-normalized-board-stat
---

Implementation commit: `1f81ca4f` (`Add normalized board status reporting`) on `649-PROGRESSING`, based on current `main` commit `8ea9c858`.

Focused evidence (exclusive full suite was not started because task 586 owns it):
- `python3 -m pytest -q tests/test_status_reporting.py tests/test_show_all.py tests/test_show_complete.py` -> `18 passed in 873.88s (0:14:33)`.
- `python3 -m ruff check tasks.py tasks_ai/cli.py tasks_ai/commands/list.py tasks_ai/commands/status.py tasks_ai/store_inventory.py tests/test_status_reporting.py` -> `All checks passed!`.
- `python3 -m ruff format --check tasks.py tasks_ai/cli.py tasks_ai/commands/list.py tasks_ai/commands/status.py tasks_ai/store_inventory.py tests/test_status_reporting.py` -> `6 files already formatted`.
- `git diff --check` -> clean before commit.

Implementation summary:
- Added versioned read-only `hammer tasks status [-j] [--all]` with actionable/all scopes, normalized task rows, state counts, blocker facts, criteria/gate facts, local integrity issues, and concise next actions.
- Added shared local store inventory used by `status` and `list`; review artifact directories are excluded, corrupt records retain fallback identities, and state mismatches/duplicate IDs produce issue entries.
- Preserved `tasks show --all` behavior and pinned its JSON shape in focused tests.
- Updated README and agent help for the progressive `status` -> `doctor` -> `guard scan` reporting workflow.

Infrastructure note: an initial focused run hit a temporary-clone `.git/HEAD.lock` fixture race before test bodies. It was recorded in `.tasks/progressing/649-task-add-fast-normalized-board-stat/activity.log` and `.tasks/logs/BUGS.md` as BUG-8; a single-test retry and the complete focused suite then passed.
