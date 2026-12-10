1. 1. Build CLI fixtures for a normal board, an empty board, corrupt metadata, missing metadata, a state mismatch, duplicate IDs, a blocked task, and review-only artifacts.
2. 2. Assert the public `tasks status -j` summary, task rows, issues, stable ordering, and fast-path boundary.
3. 3. Assert `tasks show --all` still returns the same Kanban-facing fields and Markdown contents.
4. 4. Assert `tasks list -j` retains its state-keyed top-level contract while correcting artifact and corrupt-record classification.
5. 5. Run the focused reporting test file with the existing reporting suites.