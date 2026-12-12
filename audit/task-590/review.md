# Task 590 — final review of the prioritized epic and cleanup proposal

## Decision

**DO NOT APPROVE cleanup batches yet.** The read-only proposal is structurally safe in
several important respects, but it is not internally complete enough to serve as the
exact approval ledger described by its own README. No cleanup mutation was executed
during this review.

## Evidence reviewed

Source proposal (unchanged):

- `.task-worktrees/589-PROGRESSING/audit/task-589/epic-plan.json`
  - SHA-256: `8249a387cd897115536dcf7ac049971fbce0b84dd7a349a899220fa3cbef13c8`
- `.task-worktrees/589-PROGRESSING/audit/task-589/cleanup-plan.json`
  - SHA-256: `0c14d7f4ba6ccd395765da7b042ae9d01d2b2b97486206f7e63ce651e99fc1b1`
- `.task-worktrees/589-PROGRESSING/audit/task-589/README.md`
  - SHA-256: `aa1c9a9f9c319efec3211cfa10279a711b08040649f16cc2fa335187650ae026`

Validated source artifacts named and hash-checked by the proposal were also inspected
directly under `.task-worktrees/589-PROGRESSING/audit/task-{584,586,588}/`. All eight
recorded SHA-256 values matched the files.

## Verified findings

### 1. Retained active work has exact one-to-one epic coverage — PASS

- The task-588 corrected retained map contains 35 unique records across 15 obligation
  groups.
- The seven proposed epics contain the same 35 IDs, with no missing or duplicate ID.
- The epic-plan coverage declaration also records count 35, empty `missing`, empty
  `duplicates`, and `exactly_once: true`.
- Every one of the 35 records is represented by a `retain` cleanup action; no retained
  record is also assigned an archive, supersede, or remove action.

### 2. Every ledger action has evidence, a safety condition, and rollback — PASS

- The cleanup ledger contains 347 unique actions: 12 remove, 83 archive, 44 supersede,
  and 208 retain.
- Every action has nonempty `source_refs`, `rationale`, `safety_condition`, and
  `rollback`.
- For every action whose cited source is present, the cited source contains a matching
  disposition for that record.
- All 139 mutating actions appear exactly once in the ordered batches: 83 archive and
  44 supersede in batch 2, and 12 remove in batch 3. The 23 relationship repairs are
  batch 1. Retain actions propose no mutation.

### 3. Ordering, snapshots, and rollback are safe in structure — PASS

- Batches are ordered 0 freeze/approve, 1 relationship repairs, 2 archive/supersede,
  3 removals, and 4 reconciliation.
- Batch 0 requires task-590 review, explicit owner approval of exact action IDs and
  repairs, and task-store, task-582 backup, refs, worktree-registry, and
  uncommitted-change snapshots.
- Batch 3 requires tasks 521/522 and 537 to be DONE, repaired relationships, ref and
  commit uniqueness checks, uncommitted-work and worktree-ownership checks, backup
  verification, and per-removal owner approval.
- Each batch has a rollback procedure. The proposal does not itself authorize or run
  archive, supersede, remove, unlink, branch, or worktree mutations.

### 4. Read-only status and explicit owner approval are explicit — PASS

- Both JSON artifacts have `status:
  "proposal_requires_explicit_owner_approval"` and `mutation_executed: false`.
- The README says the proposal authorizes no mutation and requires task-590 review plus
  owner approval for every cleanup batch and dependency repair.
- Batch 0 requires exact-ID approval, and batch 3 separately requires approval for each
  removal ID.

## Blocking findings

### Finding 1 — ten stated archive choices are absent from the action ledger and batch

**Severity: blocking for owner approval.**

`cleanup-plan.json` records archive-versus-supersede conflicts for these ten IDs:

`425, 426, 442, 540, 542, 544, 546, 548, 550, 552`

Each conflict says:

> Task 586 says supersede while task 588 says archive; the reconciled proposal chooses
> archive to preserve historical evidence. The alternative disposition remains an
> owner decision.

However, none of those ten IDs has a `cleanup_actions` entry, and none appears in
batch 2's archive list. Task 588's validated disposition for all ten is `archive`, so
the omission contradicts the stated reconciled choice and makes the README's promised
exact action-ID approval ledger incomplete.

This also explains the count mismatch: task 584 has 19 archive dispositions and task
588 has 76, with no overlap, for 95 archive-or-conflict records. The proposal selects
83 archive actions, excludes 64 and 76 for removal, and silently excludes the ten
conflict records while describing them as archive choices.

**Required correction:** reconcile all ten records explicitly. Add evidence-backed
archive actions and include the IDs in batch 2 if archive is the proposed default, or
change the conflict text to state that the disposition is unresolved and excluded from
all batches pending an owner choice. The README counts and approval language must
then match the machine-readable ledger.

### 2. Ten relationship repairs do not specify an executable replacement or removal

**Severity: blocking for batch-1 approval.**

The proposal has 23 dependency repairs matching the 23 task-588
`published_recommended_action == "repair"` edges exactly. Ten repairs use the generic
recommendation:

> Remove or replace the invalid relationship after confirming the surviving owner from
> the record disposition.

The affected source IDs are `151, 158, 163, 165, 168, 250, 355, 377, 403, 572`.
Unlike the other 13 repairs, these entries do not name whether the old edge is removed
or replaced, and they do not name a surviving replacement target. Batch 1's
precondition says “Verify every replacement target numerically resolves before
unlinking the old edge,” but there is no replacement target to verify for these ten.
Their generic safety condition also says not to remove containment needed by an active
epic, while the owner cannot approve an exact repair operation from the proposal.

**Required correction:** for each of the ten edges, state the exact approved operation
and target (remove the edge, or replace it with a specific numeric target), then retain
the existing owner-approval, numeric-resolution, active-epic containment, snapshot, and
rollback conditions.

## Approval conditions

Before any cleanup batch is approved, task 589's proposal must be revised so that:

1. all ten archive-versus-supersede conflicts have one explicit ledger disposition and
   matching batch membership or explicit exclusion;
2. all ten ambiguous relationship repairs name their exact operation and replacement
   target;
3. the README counts, conflict descriptions, action ledger, and batch lists agree;
4. task 590 rechecks the revised hashes and exact set/batch coverage; and
5. the owner separately approves each batch and each exact edge/action after that
   recheck.

Until then, this review approves neither archive, supersede, removal, relationship
repair, branch cleanup, nor worktree cleanup.
