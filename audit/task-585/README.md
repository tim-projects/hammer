# Task 585 — obsolete legacy and superseded work audit

## Scope and baseline

- Baseline: task 582's verified inventory (`audit/task-582/task-inventory.jsonl`) and backup (`/tmp/tasks-ai-backup-20261205T011430Z/repo`).
- Assessed 51 records: all 30 records in the vNext/migration-era cohort (IDs 521–550) and 21 earlier records whose intended outcome was legacy-only, explicitly duplicated, explicitly redundant, or explicitly superseded.
- The 171 doctor anomaly/malformed records are not silently ignored: their structural disposition is owned by task 583 and validation task 584. General active-work/dependency disposition is owned by task 587/588.
- This was a read-only source audit. No source task record was altered. Recommendations require explicit owner approval; task 589 owns cleanup batching.

## Result

{'keep active': 2, 'keep as completed evidence': 17, 'remove as obsolete legacy': 7, 'supersede': 25}

- 32 records are recommended for eventual supersession/removal. Every recommendation names surviving task/epic IDs and explicit evidence.
- 17 completed implementation records remain useful historical evidence.
- Tasks 521 and 537 remain active until the release epic closes; age and title were not removal evidence.

## Principal findings

### 1. The shared-store migration is complete

Task 541 and children 542–548, 550 describe one-time work already executed. Store commits `526589de`, `e3bbd03f`, `bcb68b77`, `7ccb56b9`, `10539691`, `62e84c7b`, `4924508e`, and `857c467a` migrated records by state and removed loose legacy review artifacts. Task 549 separately migrated active records in `07ad2a12` and `3836d6fe`. Task 538 records the final audit: 494 records at migration time, all `Rv: 2`, unique IDs, and no tracked loose review artifacts. The current read-only scan finds 500 unique records and all 500 carry `Rv: 2`.

**Recommendation:** supersede 541–548 and 550 after task 537 closes, repairing child links and the stale blocker to 589. Task 538 and task 549 are the surviving implementation evidence; epic 581/589 owns approved cleanup.

### 2. The vNext implementation umbrella is nearly complete but not closed

Tasks 523–536 and 538 are completed implementation/test evidence for the version contract, SHA-256 integrity, runtime migration removal, synthetic-patch removal, canonical resolution, dead-code removal, and the manual guide. Task 537 remains the active release regression/checklist owner.

**Recommendation:** retain 523–536, 538, and 539 as completed evidence; retain 521 and 537 while 537 is active; supersede 522 and 540 because 537/538 and 539 already own those outcomes.

### 3. Explicit legacy outcomes are obsolete by design

- Tasks 69, 80, 182, 183, 185, and 236 target removed LIVE migration, `repo promote`, mutable-counter protection, or MD5 review behavior. Current owners are tasks 527/528/535, 533/534, 495/509/511, and 525/526/441 respectively.
- Task 64 proposed removing `St`; vNext deliberately retains and validates authoritative state metadata under 523/545/547/538.

### 4. Explicitly superseded/duplicated records have surviving owners

- 249 → 312/313 (the source record explicitly says “superseded by task 312”).
- 325 → 324 and `tests/test_require_task_id.py` (the source record explicitly says its tests were delivered in 324).
- 317 → 316 and `tests/test_unlink.py`.
- 376/377/442 → 441 and current receipt-bound review tests.
- 402/403 → 410/411 and current central-store tests.
- 425/426 → 423 and current no-default-branch behavior.
- 230 → 348/349 plus 527/531.

## Safety and dependency conditions

1. Do not execute cleanup in this audit. Task 589 must stage and roll back approved batches.
2. Close task 537 before removing 521/522 or the 541–550 migration records.
3. Repair parent/blocker references before removing 541, 545, 547, 549, 376, 402, 425, and their children.
4. Preserve completed implementation records 523–538 and 549 as evidence; removal recommendations target stale duplicate obligations, not the underlying implementations.
5. Task 583/584 owns malformed records. Task 587/588 owns retained active work and dependency corrections.
6. Task 586 must independently validate every row before cleanup approval.

## Artifacts

- `audit-summary.json` — counts and invariant checks.
- `legacy-superseded-findings.jsonl` — one row per assessed candidate with evidence, survivor IDs, and safety condition.
- `removal-recommendations.json` — approved-cleanup candidate subset.
- `source-mutation-verification.json` — before/after proof that non-task-585 source metadata was unchanged.

## Validation

Focused release-matrix tests, migration-guide tests, version-contract tests, and artifact invariant checks must pass before promotion. The full project validation gate is recorded in task 585's progress notes.
