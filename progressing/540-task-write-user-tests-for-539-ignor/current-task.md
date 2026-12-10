---
Task: 540-task-write-user-tests-for-539-ignor
---

- Progress:
  - Added paired user coverage in `tests/test_tasks_gitignore.py` for the task 539 contract.
  - Directly verified `TASKS_GITIGNORE_TEMPLATE` contains `/.ops/`.
  - Proved `git check-ignore --no-index` ignores `.ops/staging/<task>/reviews.json` in the task store.
  - Proved a hand-added `/.ops/` rule is reconciled to exactly one occurrence by re-init.
  - Focused result: `python3 -m pytest tests/test_tasks_gitignore.py -q` → 7 passed.
  - Validation results: `./hammer check lint` PASS; `./hammer check typecheck` PASS; `./hammer check test` PASS (22m 13s).
