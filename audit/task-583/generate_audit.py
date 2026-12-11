"""Generate task 583's read-only structural audit ledger from captured evidence."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

CLASSIFICATIONS = {
    "broken removal",
    "superseded",
    "archive",
    "completed evidence",
    "needs decision",
}
TERMINAL_STATES = {"DONE", "ARCHIVED", "REJECTED"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def finding_id(finding: dict[str, Any]) -> int | None:
    task_id = finding.get("task_id")
    if task_id is not None:
        return int(task_id)
    detail = str(finding.get("detail", ""))
    match = re.search(r"branch '(\d+)-", detail)
    if match:
        return int(match.group(1))
    identifier = str(finding.get("id", ""))
    match = re.search(r"(?:^|-)([0-9]+)(?:-|$)", identifier)
    return int(match.group(1)) if match else None


def surviving_replacement(task: dict[str, Any]) -> list[str]:
    if task.get("id") == 53:
        return ["54-task-fix-all-pyright-type-errors"]
    if task.get("id") == 158:
        return [
            "46-task-enforce-tests-passed-before-mo",
            "239-task-verifiable-patch-review-gate-a",
        ]
    return []


def classify_task(
    task: dict[str, Any],
    live_findings: list[dict[str, Any]],
    stale_blocker: bool,
    blocker_repaired: bool,
) -> tuple[str, str, str, list[str], list[str], str]:
    task_id = int(task["id"])
    state = str(task.get("state"))
    codes = {str(finding.get("code")) for finding in live_findings}
    legacy_findings = [finding for finding in live_findings if not finding.get("code")]
    replacements = surviving_replacement(task)

    if task_id in {600, 601, 602, 603}:
        return (
            "broken removal",
            "high",
            "absent",
            [],
            [],
            "Remove only after rechecking all refs for the id and preserving the task-582 backup; no title, content, branch, worktree, patch, or dependency evidence exists.",
        )
    if task_id == 599:
        return (
            "needs decision",
            "high",
            "unresolved",
            [],
            [],
            "DONE claims completion but the record contains no title, content, patch, activity, branch, worktree, or dependency evidence; confirm with the owner whether the terminal state is evidence before any cleanup.",
        )
    if task_id == 158:
        return (
            "superseded",
            "medium",
            "resolved",
            replacements,
            ["175-task-write-user-tests-for-158-4-tas"],
            "Retain until rejected task 175 is dispositioned and tasks 46/239 are confirmed to preserve the intended verification-gate behavior.",
        )
    if task_id == 53:
        return (
            "superseded",
            "high",
            "resolved",
            replacements,
            [],
            "Retain the rejected record as history or archive it; do not treat its duplicate title as an active obligation.",
        )
    if stale_blocker and not blocker_repaired:
        return (
            "needs decision",
            "high",
            "unresolved",
            [],
            [str(value) for value in task.get("blockers") or []],
            "Repair or remove the stale relationship only after confirming the intended blocker by numeric id and validating that the target is still relevant.",
        )
    if stale_blocker and blocker_repaired:
        return (
            "completed evidence",
            "high",
            "resolved",
            [],
            [str(value) for value in task.get("blockers") or []],
            "Retain the historical record; the stale blocker filename has already been repaired.",
        )
    if codes & {
        "GUARD_DUPLICATE_ID",
        "GUARD_DUPLICATE_REMOTE_ID",
        "GUARD_BRANCH_NONCONFORMANT",
        "GUARD_WORKTREE_ORPHAN",
        "GUARD_WORKTREE_PATH_DRIFT",
        "GUARD_REMOTE_DIVERGENCE",
    }:
        return (
            "needs decision",
            "high",
            "unresolved",
            [],
            [str(value) for value in task.get("blockers") or []],
            "Before any ref or worktree cleanup, identify the canonical branch, verify unique commits and uncommitted work, preserve both in the task-582 backup, and obtain owner approval.",
        )
    if legacy_findings:
        return (
            "needs decision" if state not in TERMINAL_STATES else "completed evidence",
            "high",
            "unresolved" if state not in TERMINAL_STATES else "resolved_for_history",
            [],
            [str(value) for value in task.get("blockers") or []],
            "Do not move or remove the worktree until its path and branch ownership are reconciled with Git.",
        )
    if "GUARD_BRANCH_MISSING" in codes:
        if state == "ARCHIVED":
            return (
                "archive",
                "high",
                "resolved_for_history",
                [],
                [str(value) for value in task.get("blockers") or []],
                "Archive is already represented by the source state; preserve the record and audit the absent historical branch before cleanup.",
            )
        if state in TERMINAL_STATES:
            return (
                "completed evidence",
                "high",
                "resolved_for_history",
                [],
                [str(value) for value in task.get("blockers") or []],
                "Retain as completion evidence; confirm the completed outcome is merged before treating the absent branch as cleanup residue.",
            )
        return (
            "needs decision",
            "high",
            "unresolved",
            [],
            [str(value) for value in task.get("blockers") or []],
            "Recreate or restore the task branch only if active work is absent from main and the remote; otherwise retain the current state and record the intended continuation.",
        )
    return (
        "needs decision",
        "medium",
        "unresolved",
        replacements,
        [str(value) for value in task.get("blockers") or []],
        "Retain pending the dependency/retained-work audit; this structural audit does not authorize cleanup.",
    )


def anomaly_classification(
    anomaly: dict[str, Any],
    live_findings: list[dict[str, Any]],
    refs: set[str],
) -> tuple[str, str, str, list[str], list[str], str]:
    title = str(anomaly.get("title"))
    task_id = anomaly.get("id")
    task_findings = [
        finding for finding in live_findings if finding.get("task_id") == task_id
    ]
    codes = {str(finding.get("code")) for finding in task_findings}
    legacy_findings = [finding for finding in task_findings if not finding.get("code")]

    if "has no corresponding task" in title:
        match = re.search(r"Branch '([^']+)'", title)
        branch = match.group(1) if match else ""
        if branch and (branch in refs or f"origin/{branch}" in refs):
            return (
                "needs decision",
                "high",
                "unresolved",
                [],
                [branch],
                "Do not delete the branch until its commits are compared with the canonical id branch and main; preserve any unique content before cleanup.",
            )
        return (
            "completed evidence",
            "high",
            "resolved",
            [],
            [branch] if branch else [],
            "Retain the generated report as audit evidence; the referenced branch no longer exists.",
        )
    if "worktree path mismatch" in title or "Path Drift" in title:
        if task_id is not None and (
            codes & {"GUARD_WORKTREE_PATH_DRIFT", "GUARD_WORKTREE_ORPHAN"}
            or legacy_findings
        ):
            return (
                "needs decision",
                "high",
                "unresolved",
                [],
                [str(task_id)],
                "Reconcile the registered worktree and branch owner before moving or removing either path.",
            )
        return (
            "completed evidence",
            "medium",
            "resolved",
            [],
            [str(task_id)] if task_id is not None else [],
            "Retain the report as historical evidence; no matching live worktree defect was found for the identified task.",
        )
    if "git branch mismatch" in title:
        if "GUARD_BRANCH_NONCONFORMANT" in codes:
            return (
                "needs decision",
                "high",
                "unresolved",
                [],
                [str(task_id)] if task_id is not None else [],
                "Choose and document the canonical branch, preserve unique commits, and rename or recreate only under owner approval.",
            )
        return (
            "completed evidence",
            "high",
            "resolved",
            [],
            [str(task_id)] if task_id is not None else [],
            "Retain the report as historical evidence; the reported branch mismatch is no longer live.",
        )
    if "Stale task counter" in title:
        return (
            "completed evidence",
            "high",
            "resolved",
            ["495-task-retire-the-legacy-task-counter"],
            [],
            "Retain the report as evidence of the retired counter issue.",
        )
    return (
        "completed evidence",
        "high",
        "resolved",
        [],
        [str(task_id)] if task_id is not None else [],
        "Retain the generated report as audit evidence; the corresponding metadata, state, or patch defect is not present in current source records.",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--doctor", type=Path, required=True)
    parser.add_argument("--guard", type=Path, required=True)
    parser.add_argument("--git-evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--screened", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()

    rows = load_jsonl(args.baseline)
    doctor = load_json(args.doctor)
    guard = load_json(args.guard)
    git_evidence = load_json(args.git_evidence)
    findings = doctor["data"]["bugs"]
    refs = set(git_evidence["branches"])

    valid = [row for row in rows if row.get("source_status") == "valid"]
    anomalies = [row for row in rows if row.get("source_status") != "valid"]
    tasks = {int(row["id"]): row for row in valid}
    folders = {Path(str(row["location"]["path"])).name for row in valid}
    task_ids = set(tasks)

    findings_by_task: dict[int, list[dict[str, Any]]] = {}
    for finding in findings:
        task_id = finding_id(finding)
        if task_id is not None:
            findings_by_task.setdefault(task_id, []).append(finding)

    guard_findings = guard["anomalies"]
    for finding in guard_findings:
        task_id = finding.get("task_id")
        if task_id is not None:
            findings_by_task.setdefault(int(task_id), []).append(finding)

    stale_blockers: set[int] = set()
    for task in valid:
        for blocker in task.get("blockers") or []:
            if str(blocker) not in folders:
                stale_blockers.add(int(task["id"]))
                break

    repaired_blocker_tasks = {583, 585, 587}
    candidate_tasks = (
        set(findings_by_task) | stale_blockers | {158, 53, 599, 600, 601, 602, 603}
    ) & task_ids

    ledger: list[dict[str, Any]] = []
    for task_id in sorted(candidate_tasks):
        task = tasks.get(task_id)
        if task is None:
            continue
        live = findings_by_task.get(task_id, [])
        classification, confidence, problem, replacement, dependencies, safety = (
            classify_task(
                task,
                live,
                task_id in stale_blockers,
                task_id in repaired_blocker_tasks,
            )
        )
        ledger.append(
            {
                "candidate_id": f"task:{task_id}",
                "candidate_kind": "task_record",
                "task_id": task_id,
                "path": task["location"]["path"],
                "title": task.get("title"),
                "state": task.get("state"),
                "classification": classification,
                "confidence": confidence,
                "underlying_problem_status": problem,
                "surviving_replacement": replacement,
                "dependencies": dependencies,
                "safety_condition": safety,
                "evidence": {
                    "baseline_inventory": str(args.baseline),
                    "metadata_branch": task.get("metadata_branch"),
                    "blockers": task.get("blockers") or [],
                    "branches": task.get("branches") or [],
                    "worktrees": task.get("worktrees") or [],
                    "available_artifacts": task.get("available_artifacts") or [],
                    "live_doctor_findings": live,
                },
            }
        )

    for anomaly in anomalies:
        task_id = anomaly.get("id")
        live = findings_by_task.get(task_id, []) if task_id is not None else []
        classification, confidence, problem, replacement, dependencies, safety = (
            anomaly_classification(anomaly, live, refs)
        )
        ledger.append(
            {
                "candidate_id": f"anomaly:{anomaly['location']['path']}",
                "candidate_kind": "doctor_anomaly_record",
                "task_id": task_id,
                "path": anomaly["location"]["path"],
                "title": anomaly.get("title"),
                "state": anomaly.get("state"),
                "classification": classification,
                "confidence": confidence,
                "underlying_problem_status": problem,
                "surviving_replacement": replacement,
                "dependencies": dependencies,
                "safety_condition": safety,
                "evidence": {
                    "baseline_inventory": str(args.baseline),
                    "report_title": anomaly.get("title"),
                    "live_findings_for_task": live,
                },
            }
        )

    assert all(row["classification"] in CLASSIFICATIONS for row in ledger)
    assert len({row["candidate_id"] for row in ledger}) == len(ledger)
    assert len(ledger) == len(candidate_tasks) + len(anomalies)
    assert all(
        {
            "evidence",
            "confidence",
            "underlying_problem_status",
            "surviving_replacement",
            "dependencies",
            "safety_condition",
        }
        <= row.keys()
        for row in ledger
    )

    args.output.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in ledger),
        encoding="utf-8",
    )
    screened = [
        {
            "task_id": task["id"],
            "path": task["location"]["path"],
            "state": task["state"],
            "title": task.get("title"),
            "classification": "completed evidence"
            if task["state"] in TERMINAL_STATES
            else "needs decision",
            "confidence": "high",
            "underlying_problem_status": "no structural defect found",
            "surviving_replacement": [],
            "dependencies": task.get("blockers") or [],
            "safety_condition": "Retain; this record had no task-583 structural candidate.",
            "evidence": {"baseline_inventory": str(args.baseline)},
        }
        for task in valid
        if int(task["id"]) not in candidate_tasks
    ]
    args.screened.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in screened),
        encoding="utf-8",
    )
    summary = {
        "baseline_task_records": len(valid),
        "baseline_doctor_anomaly_records": len(anomalies),
        "baseline_rows": len(rows),
        "candidate_task_records": len(candidate_tasks),
        "candidate_doctor_anomaly_records": len(anomalies),
        "candidate_ledger_rows": len(ledger),
        "screened_non_candidates": len(screened),
        "all_task_records_accounted_for": len(candidate_tasks) + len(screened)
        == len(valid),
        "live_doctor_findings": len(findings),
        "live_guard_findings": len(guard_findings),
        "classification_counts": dict(
            sorted(Counter(row["classification"] for row in ledger).items())
        ),
        "classification_vocabulary": sorted(CLASSIFICATIONS),
        "removal_candidates": [
            row["candidate_id"]
            for row in ledger
            if row["classification"] == "broken removal"
        ],
        "read_only": True,
        "source_records_modified_by_audit": 0,
    }
    args.summary.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
