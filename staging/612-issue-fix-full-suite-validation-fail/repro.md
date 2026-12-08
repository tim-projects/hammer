1. 1. Check out a task branch based on the same commit as task 582.
2. 2. Run `./hammer check all` and observe lint/format report Ruff missing from PATH.
3. 3. Run `python3 -m pytest -q` and observe 31 unrelated failures in tests/test_tasks.py, tests/test_audit_verify_integration.py, and the merge-conflict assertion.
4. 4. Run the failing tests individually to capture their current next-step errors.