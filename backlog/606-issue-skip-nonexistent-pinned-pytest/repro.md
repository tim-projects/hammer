1. 1. Create or enter a Python repository that does not contain `tests/test_cli_robustness.py`.
2. 2. Configure `repo.test` as `pytest` and run `hammer check` or the promotion test check.
3. 3. Observe pytest exit code 4 with `ERROR: file or directory not found: tests/test_cli_robustness.py`.
4. 4. Confirm the same failure can occur for the other repository-specific paths in `PINNED_PYTEST_ARGS`.