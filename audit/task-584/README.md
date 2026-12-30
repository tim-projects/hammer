# Task 584 — independent validation of task 583

## Scope

Task 584 independently checked task 583's structural audit against:

- task 582's verified 671-row inventory (500 task records and 171 doctor anomaly records);
- task 583's candidate ledger, screened-record ledger, summary, captured doctor/guard findings, Git evidence, and source-mutation proof;
- the current shared task store, current metadata, `worktrees.json`, local and remote refs, registered worktrees, Git history, current implementation, and surviving tasks.

No source task record, branch, worktree, patch, or activity file was changed. The validation only publishes task-owned files under `audit/task-584/`.

## Result

All 671 baseline records were checked exactly once. The validated set contains:

| Classification | Task 583 | Validated |
|---|---:|---:|
| archive | 19 | 19 |
| broken removal | 4 | 4 |
| completed evidence | 293 | 291 |
| needs decision | 353 | 355 |
| superseded | 2 | 2 |

669 classifications were confirmed. Two classifications were corrected:

1. `.tasks/hammer-bug-guard-worktree-missing-worktree.md` — changed from `completed evidence` to `needs decision`. The report's task 364 entry still exists in `worktrees.json`, but its registered path does not exist.
2. `.tasks/hammer-bug-guard-worktree-path-drift.md` — changed from `completed evidence` to `needs decision`. The report's task 403 path mismatch remains live in task 403's worktree findings.

These corrections are recommendations, not cleanup authorization. The affected refs and worktrees must be reconciled under owner approval.

## Confirmed high-risk classifications

- Tasks 600–603 remain the only `broken removal` candidates. Each is a title-less `REJECTED` shell with no underlying work or relationship evidence.
- Task 599 remains `needs decision`; its `DONE` state may be its only completion evidence.
- Task 53 remains `superseded` by task 54. The duplicate is explicit in its title, and task 54's implementation commit is in current history.
- Task 158 remains `superseded`. Task 175 is rejected, while the intended outcomes survive in implemented tasks 46 and 239.
- Tasks 46 and 239 remain `needs decision` for separate live Git-identity findings; their completion evidence does not authorize ref cleanup.

## Artifacts

- `validated-classifications.jsonl` — one independently checked row for each of the 671 baseline records, including parent and validated classifications, evidence, checks, rationale, and status.
- `corrections.jsonl` — the two corrected classifications.
- `summary.json` — coverage, correction, evidence, uniqueness, and source-immutability invariants.
- `source-mutation-verification.json` — before/after SHA-256 manifest proof.
- `validate_audit.py` — reproducible validator.
- `test_validate_audit.py` — focused artifact invariants.

## Reproduce

From the repository root:

```bash
python3 audit/task-584/validate_audit.py \
  --baseline audit/task-582/task-inventory.jsonl \
  --parent-ledger audit/task-583/candidate-ledger.jsonl \
  --parent-screened audit/task-583/screened-task-records.jsonl \
  --doctor audit/task-583/doctor-findings.json \
  --guard audit/task-583/guard-findings.json \
  --git-evidence audit/task-583/git-evidence.json \
  --tasks-root ../../.tasks \
  --repo-root . \
  --output-dir audit/task-584 \
  --exclude-task-id 586 \
  --exclude-task-id 591

python3 -m unittest audit/task-584/test_validate_audit.py
```

The excluded task IDs are active concurrent pipelines, not audit evidence. Their records are outside the source-immutability comparison because they changed independently while this validation ran.

## Safety

Task 584 validates classifications; it does not remove or rewrite any source record. Cleanup remains gated on owner approval, canonical-branch identification, comparison with main, preservation of unique commits and uncommitted work, retention of the task-582 backup, and a fresh before/after source snapshot.
