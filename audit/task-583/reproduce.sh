#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."

python3 audit/task-583/generate_audit.py \
  --baseline audit/task-582/task-inventory.jsonl \
  --doctor audit/task-583/doctor-findings.json \
  --guard audit/task-583/guard-findings.json \
  --git-evidence audit/task-583/git-evidence.json \
  --output audit/task-583/candidate-ledger.jsonl \
  --screened audit/task-583/screened-task-records.jsonl \
  --summary audit/task-583/summary.json

python3 - <<'PY'
import json
from pathlib import Path

summary = json.loads(Path("audit/task-583/summary.json").read_text())
ledger = [json.loads(line) for line in Path("audit/task-583/candidate-ledger.jsonl").read_text().splitlines()]
screened = [json.loads(line) for line in Path("audit/task-583/screened-task-records.jsonl").read_text().splitlines()]
required = {
    "evidence", "confidence", "underlying_problem_status",
    "surviving_replacement", "dependencies", "safety_condition",
}
assert summary["all_task_records_accounted_for"]
assert summary["candidate_task_records"] + summary["screened_non_candidates"] == 500
assert len(ledger) == 452
assert len(screened) == 219
assert all(required <= row.keys() for row in ledger)
assert {row["task_id"] for row in ledger if row["classification"] == "broken removal"} == {600, 601, 602, 603}
print("task-583 audit assertions passed")
PY
