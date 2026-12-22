# Task 693 notes

## Design decisions

- The utility is standard-library-only and has no `tasks_ai`, Hammer CLI, or
  subprocess integration.
- Selection predicates use metadata only. Folder names and titles never make a
  record a candidate.
- Candidate counts are computed at execution time. Audit totals are evidence
  snapshots and are not hard-coded limits or expected values.
- Apply mutates only candidate `meta.json` files. Folders, branches, worktrees,
  content, evidence, relationships, and all other metadata remain unchanged.
- `LegacyOrigin` is exact-match metadata. Doctor accepts the historical
  task-folder exception only for the exact task-origin marker and final code
  workflow identity.
- Rejected records remain in place and appear in the review ledger. They are
  never inferred or repaired by the migration.
- The utility does not inspect Git state. Git non-interference is established by
  the focused sentinel-repository fixture and the absence of Git execution code.

## Blocker

Task 713 independently verified the refreshed authoritative audit with a
`PASS` verdict and no discrepancies, and is merged into canonical main at
`4f2fe27a`. Task 701's refreshed audit is merged at `ec19d3ec`. Canonical
reconciliation confirms that the exact metadata-only predicates and fail-closed
safety contract are unchanged, and that audit totals are timestamped evidence
rather than migration caps. The blocker is removed.

## Compatibility

Task 693 is designed to run after the final workflow registry is deployed. The
standalone script itself can be developed and tested now against isolated
fixtures without touching the live board.
