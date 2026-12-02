Observed while promoting task 468 after task 467's unref tests were already merged:

- `tests/hammer_test_base.py` runs `git checkout --detach` in the cloned fixture repository.
- Across three full pinned-suite runs, the same setup command failed with exit 128 in different tests: `tests/test_repo.py::TestRepo::test_repo_save_with_mock_remote`, `tests/test_cli_endpoints.py::TestCliEndpoints::test_tasks_doctor`, and `tests/test_cli_endpoints.py::TestCliEndpoints::test_tasks_create`.
- Each failing test passed immediately in isolation, indicating a fixture setup race/order issue rather than a product-code failure.
- Task 473 addressed some suite flakes but did not eliminate this deterministic setup failure.
- Captured stderr is currently hidden by `capture_output=True` plus `check=True`, so the fix should surface the underlying Git error and make clone/detach setup atomic or retryable.
