# Task 583 — structural task-record audit

## Scope and baseline

This is a read-only structural audit. It does not remove, move, rename, or edit any source task record.

- Audit baseline: `audit/task-582/task-inventory.jsonl`, generated from the verified backup `/tmp/tasks-ai-backup-20261205T011430Z/repo`.
- Baseline coverage: 500 task records and 171 persisted doctor anomaly records (671 rows).
- Every baseline task record is accounted for: 281 structurally suspicious task records are in `candidate-ledger.jsonl`; 219 records with no structural candidate are in `screened-task-records.jsonl`.
- Every one of the 171 doctor anomaly records is investigated in `candidate-ledger.jsonl`.
- Live evidence: `doctor-findings.json` (438 current doctor findings), `guard-findings.json` (69 structural guard findings), and `git-evidence.json` (local/remote refs and registered worktrees).
- Generator: `generate_audit.py`; regenerate with the command in `reproduce.sh`.

## Classification result

| Classification | Count | Meaning |
|---|---:|---|
| broken removal | 4 | A title-less rejected shell with no underlying work or surviving dependency. Removal is a proposal only. |
| superseded | 2 | The outcome survives in later task/code evidence. |
| archive | 19 | Historical terminal evidence whose remaining concern is orderly archival, not deletion. |
| completed evidence | 136 | A historical report or terminal record that remains useful as evidence. |
| needs decision | 291 | A live or unresolved branch/worktree/relationship issue whose canonical owner is not safe to infer. |

The ledger records, for every candidate: evidence, confidence, underlying-problem status, surviving replacement, dependencies, and safety condition.

## Safe removal candidates

Only four records meet the high-confidence `broken removal` bar:

| ID | State | Evidence | Underlying problem | Surviving replacement | Dependencies | Safety condition |
|---|---|---|---|---|---|---|
| 600 | REJECTED | `meta.json` only; no title/content/patch/activity; no local or remote branch; no worktree; no relationship | absent | none | none | Recheck all refs and preserve the task-582 backup before removal. |
| 601 | REJECTED | `meta.json` plus one `Cp` progress marker; no title/content/patch; no branch/worktree/relationship | absent | none | none | Recheck all refs and preserve the task-582 backup before removal. |
| 602 | REJECTED | `meta.json` only; no title/content/patch/activity; no local or remote branch; no worktree; no relationship | absent | none | none | Recheck all refs and preserve the task-582 backup before removal. |
| 603 | REJECTED | `meta.json` only; no title/content/patch/activity; no local or remote branch; no worktree; no relationship | absent | none | none | Recheck all refs and preserve the task-582 backup before removal. |

Task 599 is deliberately **not** a removal candidate. It is `DONE` but has no title, content, patch, activity, branch, worktree, or dependency evidence. A terminal state may itself be the only completion evidence, so it is `needs decision` pending owner confirmation.

## Superseded records

- **Task 53** explicitly says it is a duplicate of task 54. The surviving replacement is `54-task-fix-all-pyright-type-errors`.
- **Task 158** is a title-less rejected shell whose linked test task 175 is also rejected. Its intended verification-gate outcome survives in task 46 (tests-passed gate before REVIEW) and task 239 (verifiable patch review gate). It should not be removed until task 175 is dispositioned and both surviving implementations are confirmed.

## Archive and completed evidence

- Nineteen archived-history candidates are classified `archive`; they are not broken records and must not be deleted merely because a branch is absent or a worktree path is historical.
- One hundred nineteen persisted doctor reports are `completed evidence`: the underlying metadata/state/patch defect is no longer present in current source records. These files are historical reports, not task records.
- The other generated doctor reports classify as `needs decision` only where the same branch, worktree, or identity defect remains live.

## Needs-decision findings

The important unresolved class is Git identity and lifecycle evidence, not task-folder duplication:

- Current guard evidence reports duplicate local ids, duplicate remote ids, nonconformant branches, orphan worktrees, and worktree path drift.
- The source store currently has **no duplicate task id in two state folders** and **no malformed task `meta.json`** in the task-582 baseline. Historical anomaly files that claim state duplication or malformed metadata are not current structural defects.
- Doctor's `GUARD_BRANCH_MISSING` output is inflated by its per-task `TESTING` verdict probe. A missing historical branch is therefore classified from source state and work evidence, not accepted as proof that a record is broken.
- Stale blocker filenames are recorded as relationship defects. Numeric target ids are used only as investigation leads; they do not authorize changing a relationship.
- No branch or worktree is removed by this audit. Before cleanup, the canonical owner must be identified, unique commits and uncommitted work must be compared with main, the task-582 backup must remain available, and the owner must approve the action.

## Safety and rollback conditions

1. Preserve `/tmp/tasks-ai-backup-20261205T011430Z/repo` until every proposed cleanup is accepted.
2. Verify each numeric id against all local and remote refs, tags, reflogs where available, and registered worktrees immediately before cleanup.
3. Never infer a canonical branch solely from numeric id, age, title, or worktree path.
4. Compare candidate commits with main and the surviving task branch; preserve unique commits and uncommitted work.
5. Snapshot the shared task store before and after any cleanup and prove that only explicitly approved records changed.
6. Use pipeline transitions for record decisions; do not delete source directories directly.

## Artifacts

- `candidate-ledger.jsonl` — 452 investigated candidates with required decision fields.
- `screened-task-records.jsonl` — 219 baseline task records screened out as having no structural candidate.
- `summary.json` — counts and invariant results.
- `doctor-findings.json` — captured live doctor output.
- `guard-findings.json` — captured live guard output.
- `git-evidence.json` — captured refs and worktrees.
- `source-mutation-verification.json` — proves this audit changed no source task record.
- `generate_audit.py` / `reproduce.sh` — reproducible ledger generation and checks.
