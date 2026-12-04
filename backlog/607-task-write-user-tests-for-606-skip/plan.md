1. 1. Add a shared helper that filters pinned pytest file arguments by existence under the target project root.
2. 2. Use the helper in both `tasks_ai/validator.py` and `check.py` without changing the supported pytest tool contract.
3. 3. Add regression coverage for an external temporary repository with no tasks-ai-specific test paths.
4. 4. Run the focused regression tests and the repository's validation checks.