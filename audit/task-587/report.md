# Task 587 dependency and retained-work audit

## Scope and baseline

- Baseline: `audit/task-582/task-inventory.jsonl`, generated from the verified backup `/tmp/tasks-ai-backup-20261205T011430Z/repo`.
- Baseline coverage: 500 valid task records and 171 doctor anomaly records; this dependency audit classifies the 157 valid records that were active in the baseline.
- Method: resolve every relationship by numeric ID, compare baseline and current task state, inspect task criteria/progress/commits, and verify implementation evidence in Git and current code.
- Read-only boundary: no source task record was changed. Task 587's own workflow metadata and notes are the only task-store writes performed for this task.

## Dispositions

- retain: 45
- archive: 76
- supersede: 34
- remove: 0
- needs_decision: 2

`remove` is zero: every baseline-active record is a valid task record. Removal safety belongs to the structural audit (task 583), not this dependency audit.

## Relationship validation

- Relationships inspected: 288 (175 parent, 113 blocker).
- Stale blocker filenames: 19; numeric IDs still resolve to existing records.
- Missing numeric targets: 0.
- Rejected targets: 10.
- Redundant same-target parent/blocker pairs: 26.
- Blocker-only cycles: 0.
- Parent-only cycles: 0.
- Mixed-semantic components requiring repair review: 8.

Parent relationships are containment and blocker relationships are execution dependencies. The blocker-only and parent-only graphs are acyclic. Mixed SCCs are recorded as mixed-semantic components because treating a child/parent containment edge as a dependency creates false blocker cycles. `record-dispositions.jsonl` and `relationships.json` provide per-record and per-edge evidence plus safe repair recommendations.

## Authoritative retained-work map

The map contains one obligation per group, so paired implementation/user-test records do not create duplicate obligations.

- `hammer-wrapper-lint` — Restore lint-clean hammer wrapper — records 318, 319.
- `store-read-consistency` — Make shared-store reads observe committed state — records 362, 363.
- `scratch-cleanup` — Remove approved scratch and stale test artifacts — records 368, 369.
- `automation-only-cleanup` — Make archive and permanent deletion automation-only — records 378, 379.
- `doctor-worktree-repair` — Complete targeted doctor worktree repair — records 431, 432.
- `dirty-worktree-refusal` — Refuse promotion of dirty worktrees — records 493, 494.
- `vnext-release` — Close the vNext legacy-removal release contract — records 521, 522, 537.
- `dead-internal-code` — Remove unreferenced internal production code — records 565, 566.
- `dead-test-code` — Remove unreferenced test helpers — records 569, 570.
- `weekly-session-review` — Build privacy-conscious weekly session review — records 575, 576.
- `board-audit` — Audit and refine the legacy task board — records 581, 583, 584, 585, 586, 588, 589, 590.
- `epic-task-type` — Support epics without redundant partner tests — records 591, 592.
- `code-type-contract` — Rename the implementation type to code and migrate safely — records 593, 594, 595, 596, 597, 598.
- `native-validation` — Support native C/Meson validation — records 604, 605.
- `pinned-test-filtering` — Skip absent pinned pytest files — records 606, 607.
- `pytest-timeout-contract` — Align the pinned pytest timeout contract — records 608, 609.
- `full-suite-green` — Restore the full validation suite — records 612, 613.

Records marked `needs_decision` are excluded from the retained map until the owner resolves the compatibility decision. Superseded records identify their surviving implementation or decision owner. Archived records remain historical evidence.

## Verification

- Active baseline records classified exactly once: True.
- Disposition values valid: True.
- Retained records assigned exactly once: True.
- Retained groups contain no duplicate record: True.
- Canonical source task records unchanged during artifact generation: True.
- Source manifest scope: canonical task-record files excluding this task 587 and concurrently active task 591.
- Source manifest: `cbd2894dc99efadd996a1921b82ef8dd8717792617138d8cf7031aed0437977a` (4677 entries).

## Artifacts

- `record-dispositions.jsonl`: one evidence-backed disposition per baseline-active record.
- `relationships.json`: every parent/blocker edge, validation status, cycles by semantics, and repair recommendations.
- `retained-work-map.json`: deduplicated retained obligation groups and exclusions.
- `verification.json`: coverage and source-mutation checks.
