1. 1. Establish the vNext version contract and fail-fast version gate.
2. 2. Replace MD5 integrity metadata with SHA-256-only formats.
3. 3. Remove runtime migrations and legacy task-store compatibility.
4. 4. Remove nonessential fallbacks, synthetic patch generation, and duplicate resolution paths.
5. 5. Remove deprecated commands, duplicate entrypoints, empty modules, and dead code.
6. 6. Publish the major-release manual migration guide.
7. 7. Add focused user and regression tests for every removed behavior.
8. 8. Run the complete suite, workflow matrix, and release validation; fix all regressions before closing the epic.