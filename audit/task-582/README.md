# Task 582 audit artifacts

## Backup

- Repository backup: `/tmp/tasks-ai-backup-20261205T011430Z/repo`
- Verification evidence: `backup-verification.json`
- Method: recursively compare sorted path, entry type, regular-file size, SHA-256 digest, and symlink target for the source repository and backup.
- Result: verified; source and backup each contain 106,065 entries, including 92,712 regular files totaling 712,086,185 bytes.

## Inventory

- Machine-readable inventory: `task-inventory.jsonl` (one JSON object per line)
- Summary: `inventory-summary.json`
- Generator: `../../scripts/generate_task_inventory.py`
- Coverage: 500 task rows plus 171 doctor anomaly/malformed-record rows, 671 unique rows total.
- Discovery: raw scan of every canonical state directory plus root-level `hammer-bug-*.md` records. Git branches and worktrees are matched by exact numeric task ID.
- Fields: ID, title, state, location, type, priority, parent, blockers, branches, available artifacts, source status, and worktrees.
- Mutation evidence: `source-mutation-verification.json` records the SHA-256 digest of the non-582 baseline manifest and the post-baseline comparison result.

The generator only reads the shared task store and Git metadata. It normalizes duplicate physical records in the inventory view without modifying source records.
