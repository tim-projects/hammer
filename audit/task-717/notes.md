# Task 717 audit notes

## Scope and safety

- Dedicated worktree verified as
  `/home/vscode/git/tasks-ai/.task-worktrees/717-PROGRESSING`.
- Protected `/home/vscode/git/tasks-ai/AGENTS.md` verified at SHA-256
  `e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e`.
- Audit operations were read-only outside this dedicated worktree.
- The prior session's accidental deletion of `380-PROGRESSING` was restored
  exactly before this audit continued. No further Git mutation was performed.

## Key answers

- **Does promotion create a new worktree?** No. It creates/switches refs and
  checks out the stage branch inside the existing task directory. The directory
  remains named from the initial branch.
- **Why are DONE worktrees retained?** Explicitly to permit demotion. Removal is
  deferred to ARCHIVED.
- **Why does cleanup miss them?** Branch deletion is attempted before worktree
  removal; checked-out stage branches cannot be deleted first. The manager also
  masks the checked-out branch with the directory basename.
- **Why does automatic archival miss old DONE tasks?** The pipeline hook only
  evaluates during entry into DONE. The list-time fallback parses obsolete
  activity-log formatting.
- **Is the requested `/tmp/hammer-agent/` shared build folder implemented?** No.
  Hammer Agent builds under each checkout's `build/` by default. The
  `/tmp/hammer-agent-*` directories are process/e2e scratch directories.

## Artifacts

- `audit/task-717/report.md` — findings, evidence, classifications, design, and
  follow-up tasks.
- `audit/task-717/inventory.json` — exact repository, worktree, task-state,
  cache/build path, size, link, and structural-group inventory.
- `audit/task-717/progress.md` — completion checklist.

## Measurement caveats

- Structural duplicate groups compare relative file set, file kind, file size,
  and symlink target. They are not represented as byte-for-byte identity.
- Exact byte hashing all dependency trees was attempted but exceeded 16 minutes;
  it was stopped without changing any files. Exact shared symlink targets are
  identified explicitly.
- Repository/worktree counts are a live snapshot. Other agents created or
  removed worktrees during the audit, so the JSON timestamp is authoritative for
  the recorded snapshot.
