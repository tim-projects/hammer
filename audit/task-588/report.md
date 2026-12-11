# Task 588 — independent dependency and retained-work validation

## Scope

Task 588 independently rebuilt all 288
task-587 relationship edges from `audit/task-582/task-inventory.jsonl`, revalidated
all 157 baseline-active
 dispositions, and compared task 587's retained-work map with the current shared
store. No source task record or relationship was changed.

## Relationship decisions

- Published and rebuilt edges match: True.
- Stale blocker filenames: 19; every
  numeric target still resolves.
- Blocker-only cycles: 0.
- Parent-only cycles: 0.
- True combined directed cycles: 3.
- Cycles remaining after task 587's own repair recommendations: 1.

The task record's earlier claim that repairs leave no mixed-semantic cycles is
corrected. The baseline has 3
combined directed cycle components:
[[453, 455, 457, 459, 461], [521, 522, 523, 524, 525, 526, 527, 528, 529, 530, 531, 532, 533, 534, 535, 536, 537, 538], [581, 582, 583, 584, 585, 586, 587, 588, 589, 590, 591, 592]]. Task 587's repair
recommendations leave 1
of them. These cycles do not affect the active retained-work graph, but they are
historical evidence and must not be reported as acyclic.

## Disposition decisions

- Baseline-active records covered exactly once: True.
- Every disposition has a valid value and supporting rationale: True.
- Current active baseline records retain their baseline disposition: True.
- Current active records created after the task-582 baseline: 25; they are explicitly outside this validation baseline.

## Retained-work decisions

- Task 587 published 45 retained records.
- The corrected current-state map contains 35 active retained records in 15 obligation groups.
- Terminal records excluded from active retained work: 10.
- Every retained record appears once: True.
- No duplicate retained obligations: True.

The earlier claim of 41 active retained records is corrected to the value
reproduced above from the current store. Completed and rejected records remain
historical evidence but are not active retained work.

## Source immutability

- Source task records unchanged: True.
- Before/after aggregate SHA-256: `7b4efa13c79164e7f9086120a40018894171960bf07e8a89fa734efd8cf8ed06` /
  `7b4efa13c79164e7f9086120a40018894171960bf07e8a89fa734efd8cf8ed06`.
- Changed source paths: [].

## Artifacts

- `relationship-validation.json` — independently rebuilt edges and directed cycle decisions.
- `disposition-validation.jsonl` — supported decision for every baseline-active record.
- `corrected-retained-work-map.json` — current active retained obligations and terminal exclusions.
- `verification.json` — aggregate acceptance invariants.
- `source-mutation-verification.json` — before/after task-store manifest proof.
- `validate_dependencies.py` — reproducible validator.
