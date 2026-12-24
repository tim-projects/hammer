# Task 589 — prioritized epics and staged cleanup proposal

## Status

This is a read-only proposal. It does **not** authorize or execute any task-record,
relationship, branch, or worktree mutation. Task 590 must review it and the owner
must approve each cleanup batch and dependency repair explicitly.

## Evidence

The proposal consumes the independently validated artifacts from tasks 584, 586,
and 588. It does not classify records by title, age, directory name, or filename.

- Task 584 validated all 671 structural rows and confirmed tasks 600–603 as the
  only broken-removal candidates. It also corrected two generic doctor reports to
  `needs decision`.
- Task 586 validated 53 legacy/superseded records and found 33 removal or
  supersession candidates, while preserving surviving implementation evidence.
- Task 588 rebuilt all 288 relationship edges, validated every baseline-active
  disposition, and resolved the current active retained set into 15 obligation
  groups containing 35 unique records.

Exact source paths and SHA-256 hashes are recorded in `epic-plan.json` and
`cleanup-plan.json`.

## Proposed epics

The 35 audited active retained records map exactly once to seven outcome-oriented
epics:

| Priority | Epic | Outcome | Records |
|---:|---|---|---|
| 1 | Board governance and safe cleanup | Approve and safely execute legacy-board cleanup | 581, 586, 588, 589, 590 |
| 1 | Shared-store and worktree safety | Make shared-store and worktree operations safe | 362, 363, 431, 432, 494 |
| 1 | Release and validation contract | Close the vNext release and validation contract | 521, 522, 537, 605, 608, 609, 613 |
| 1 | Automation-only lifecycle | Make record archival and deletion automation-only | 378, 379 |
| 2 | Maintenance hygiene | Reduce repository noise and dead code safely | 318, 319, 368, 369, 565, 566, 569, 570 |
| 2 | Weekly session review | Deliver privacy-conscious weekly workflow review | 575, 576 |
| 3 | Type-contract migration | Rename the implementation type to code and migrate safely | 593–598 |

Each epic records its dependencies, child tasks, exclusions, acceptance criteria,
validation requirements, and rationale in `epic-plan.json`.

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
- 83 `archive` candidates;
- 44 `supersede` candidates;
- 208 validated `retain`/completed-evidence decisions, including the 35 active retained records;
- 23 validated relationship repairs.

Where task 586 and task 588 disagree between archive and supersede, the proposal
chooses archive to preserve historical evidence and records the conflict as an
owner decision. The eight legacy-removal candidates that differ from task 584's
structural status remain conditional on task 586's safety checks plus live
ref/worktree reconciliation.

## Ordered batches and rollback

1. **Freeze and approve.** Task 590 reviews the proposal; the owner approves exact
   action IDs and edges; task-store, backup, refs, worktrees, and uncommitted state
   are snapshotted.
2. **Repair relationships.** Apply only named, approved repairs; verify every
   replacement target resolves numerically. Task 431 keeps its blocker through
   task 590 completion.
3. **Archive and supersede.** Preserve surviving evidence owners and restore each
   record's directory, prior state, and metadata from the batch snapshot if the
   batch fails. Task 522 is excluded until task 537 is DONE.
4. **Remove.** Run only after task 521/522 and 537 are DONE, after all relationships
   are repaired, and after canonical-ref, unique-commit, uncommitted-work,
   worktree-ownership, and backup checks. Removal is automation/grace-period based,
   never an ad hoc manual delete.
5. **Final reconciliation.** Re-run focused checks and relationship validation;
   run the tasks-ai full suite only when the exclusive validation slot is free.
   Restore the last verified snapshot if reconciliation fails.

## Focused validation

```bash
python3 -m unittest tests/test_task_589_audit_artifacts.py
```

The tests verify exact one-to-one retained-record coverage, required epic fields,
source hashes, action evidence and rollback fields, complete repair-edge coverage,
batch ordering, explicit exclusions, and read-only status.
