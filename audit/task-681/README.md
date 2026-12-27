# Task 681 — revised prioritized epics and staged cleanup proposal

## Status

This is a read-only revised proposal. It does **not** authorize or execute any
task-record, relationship, branch, or worktree mutation. Independent re-review must
confirm the revised hashes and exact coverage before the owner may approve any
cleanup batch or dependency repair explicitly.

## Evidence and preserved source artifacts

The revision consumes the independently validated artifacts from tasks 584, 586,
and 588. It does not classify records by title, age, directory name, or filename.

- Task 584 validated all 671 structural rows and confirmed tasks 600–603 as the
  only broken-removal candidates. It also corrected two generic doctor reports to
  `needs decision`.
- Task 586 validated 53 legacy/superseded records and found 33 removal or
  supersession candidates, while preserving surviving implementation evidence.
- Task 588 rebuilt all 288 relationship edges, validated every baseline-active
  disposition, and resolved the current active retained set into 15 obligation
  groups containing 35 unique records.

The original task-589 proposal remains unchanged under `audit/task-589/`. Its source
artifact hashes are:

- `README.md`: `aa1c9a9f9c319efec3211cfa10279a711b08040649f16cc2fa335187650ae026`
- `cleanup-plan.json`: `0c14d7f4ba6ccd395765da7b042ae9d01d2b2b97486206f7e63ce651e99fc1b1`
- `epic-plan.json`: `8249a387cd897115536dcf7ac049971fbce0b84dd7a349a899220fa3cbef13c8`

Exact source paths and SHA-256 hashes for the validated task-584/586/588 evidence are
recorded in `cleanup-plan.json`. Revised artifact hashes are published in
`artifact-hashes.json`.

## Proposed epics

The 35 audited active retained records map exactly once to seven outcome-oriented
epics. The unchanged epic contract is preserved in `epic-plan.json`:

| Priority | Epic | Outcome | Records |
|---:|---|---|---|
| 1 | Board governance and safe cleanup | Approve and safely execute legacy-board cleanup | 581, 586, 588, 589, 590 |
| 1 | Shared-store and worktree safety | Make shared-store and worktree operations safe | 362, 363, 431, 432, 494 |
| 1 | Release and validation contract | Close the vNext release and validation contract | 521, 522, 537, 605, 608, 609, 613 |
| 1 | Automation-only lifecycle | Make record archival and deletion automation-only | 378, 379 |
| 2 | Maintenance hygiene | Reduce repository noise and dead code safely | 318, 319, 368, 369, 565, 566, 569, 570 |
| 2 | Weekly session review | Deliver privacy-conscious weekly workflow review | 575, 576 |
| 3 | Type-contract migration | Rename the implementation type to code and migrate safely | 593–598 |

## Explicit exclusions

The proposal does not infer cleanup permission from a filename or age.

- Tasks 567 and 568 remain `needs decision` until the owner resolves public-API
  compatibility.
- The 25 current active records created after the task-582 baseline were outside
  task 588's validation baseline and require a later audited disposition.
- Task 584's 355 structural `needs decision` rows receive no heuristic cleanup.
- Terminal audit records remain historical evidence rather than active work.
- Task 593 explicitly defers the breaking type migration for the current cleanup
  effort; it stays visible but is not a prerequisite.
- Task 368's protected documentation and per-group approval gates remain binding.
- Every file under `docs/`, including `docs/HAMMER_VOICE.md`, is protected.

Task 522 has an explicit conflict: task 586 recommends supersession after task 537
is DONE, while task 588 retains task 522 in the active vNext group. The proposal
retains it now and requires separate approval after task 537 completes.

## Cleanup actions

`cleanup-plan.json` enumerates every proposed action with its evidence sources,
rationale, safety condition, and rollback:

- 12 `remove` candidates;
- 93 `archive` candidates;
- 44 `supersede` candidates;
- 208 `retain` decisions, including the 35 active retained records;
- 23 validated relationship repairs.

The ten task-586/task-588 archive-versus-supersede conflicts
(425, 426, 442, 540, 542, 544, 546, 548, 550, 552) have one reconciled ledger disposition:
`archive`. Each has a matching `cleanup_actions` entry and batch-2 archive
membership. No conflict is silently excluded.

Every relationship repair has an exact `operation` of `remove` or `replace`.
Replace operations name a numeric `replacement_target_id`; remove operations have
no replacement target. Independent re-review and exact owner approval are required
before any edge changes.

## Ordered batches and rollback

1. **Freeze and approve.** Independent re-review confirms the revised hashes and
   exact coverage; the owner approves exact action IDs and edges; task-store,
   backup, refs, worktrees, and uncommitted state are snapshotted.
2. **Repair relationships.** Apply only named, approved `remove`/`replace`
   operations; verify every numeric replacement target resolves numerically. Task
   431 keeps its blocker through task 590 completion.
3. **Archive and supersede.** Apply the 93 named archive and
   44 named supersede actions only after batch 1. Task 522
   is excluded until task 537 is DONE.
4. **Remove.** Apply the 12 named removals only after task
   521/522 and 537 are DONE and after canonical-ref, unique-commit,
   uncommitted-work, worktree-ownership, and backup checks. Removal is
   automation/grace-period based, never an ad hoc manual delete.
5. **Final reconciliation.** Re-run focused checks and relationship validation;
   run the tasks-ai full suite only when the exclusive validation slot is free.
   Restore the last verified snapshot if reconciliation fails.

## Focused validation

```bash
python3 -m unittest tests/test_task_681_audit_artifacts.py
```

The tests verify exact one-to-one retained-record coverage, required epic fields,
source hashes, action evidence and rollback fields, complete repair-edge coverage,
the ten conflict dispositions and batch membership, executable repair operations,
README/ledger/batch count agreement, published revised hashes, and read-only status.
