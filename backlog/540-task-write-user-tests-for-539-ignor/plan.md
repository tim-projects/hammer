1. Add `/.ops/` to the `# Local validation and logs` block of `TASKS_GITIGNORE_TEMPLATE` in `tasks_ai/constants.py`.
2. Regenerate `.tasks/.gitignore` by running any store-writing command (the reconcile runs on init/store-write paths).
3. Add tests to `tests/test_tasks_gitignore.py`: the template contains `/.ops/`, `.ops/staging/<task>/reviews.json` is check-ignored, and a hand-added line survives re-init once.
4. Run `python3 -m pytest tests/test_tasks_gitignore.py`, then `./hammer check lint typecheck test`.