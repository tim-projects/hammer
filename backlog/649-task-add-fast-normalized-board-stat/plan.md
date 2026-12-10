1. 1. Freeze compatibility contracts with tests for `tasks show --all` and the existing state-keyed `tasks list -j` shape.
2. Add a small read-only store inventory that identifies canonical task records, fallback identities for malformed records, duplicate IDs, declared/physical state mismatches, and artifact directories without running deep scans.
3. Implement `hammer tasks status -j` with the versioned summary/tasks/issues schema and cheap per-task progress, blocker, gate, worktree, and next-action facts.
4. Update `tasks list -j` to use the shared inventory while preserving its existing top-level shape and making corrupt records visible.
5. Document the JSON contract and progressive reporting workflow; add focused corruption, artifact, blocker, and performance regression tests.
6. Run the focused reporting suites, then `./hammer check all`; verify `show --all` remains compatible with the Kanban parser.