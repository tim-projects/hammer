1. 1. Create a safe task-store fixture with two folders containing the same task ID and conflicting state.
2. 2. Run doctor --fix and observe that the current implementation refuses to choose safely.
3. 3. Supply or derive enough metadata, history, and Git evidence to identify the canonical record.
4. 4. Run the supported repair and verify one canonical record remains, history is preserved, and guard cache is refreshed.