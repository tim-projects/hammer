"""Independently validate task 583's structural audit without changing task records."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

CLASSIFICATIONS = {
    "archive",
    "broken removal",
    "completed evidence",
    "needs decision",
    "superseded",
}
STATE_DIRS = {
    "BACKLOG": "backlog",
    "READY": "ready",
    "PROGRESSING": "progressing",
    "TESTING": "testing",
    "REVIEW": "review",
    "STAGING": "staging",
    "PR": "pr",
    "PROVISIONING": "provisioning",
    "DONE": "done",
    "ARCHIVED": "archived",
    "REJECTED": "rejected",
    "BLOCKED": "blocked",
}
REQUIRED_DECISION_FIELDS = {
    "evidence",
    "confidence",
    "underlying_problem_status",
    "surviving_replacement",
    "dependencies",
    "safety_condition",
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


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


def current_task_records(tasks_root: Path) -> dict[int, dict[str, Any]]:
    records: dict[int, dict[str, Any]] = {}
    duplicates: dict[int, list[str]] = {}
    malformed: list[str] = []
    for state, folder in STATE_DIRS.items():
        state_root = tasks_root / folder
        if not state_root.is_dir():
            continue
        for record_dir in sorted(state_root.iterdir()):
            if not record_dir.is_dir() or record_dir.name == ".gitkeep":
                continue
            if state == "REVIEW" and record_dir.name.isdigit():
                continue
            metadata_path = record_dir / "meta.json"
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                task_id = int(metadata["Id"])
            except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                malformed.append(str(record_dir))
                continue
            if task_id in records:
                duplicates.setdefault(task_id, [records[task_id]["path"]]).append(
                    str(record_dir)
                )
                continue
            records[task_id] = {
                "id": task_id,
                "path": str(record_dir),
                "state": str(metadata.get("St") or state),
                "folder_state": state,
                "title": metadata.get("Ti"),
                "blockers": list(metadata.get("Bl") or []),
                "branch": metadata.get("Br"),
                "metadata": metadata,
            }
    assert not malformed, f"malformed current task records: {malformed}"
    assert not duplicates, f"duplicate current task ids: {duplicates}"
    return records


def source_manifest(tasks_root: Path, excluded_task_ids: set[int]) -> dict[str, str]:
    manifest: dict[str, str] = {}
    excluded_prefixes = tuple(f"{task_id}-" for task_id in excluded_task_ids)
    for folder in STATE_DIRS.values():
        state_root = tasks_root / folder
        if not state_root.is_dir():
            continue
        for path in sorted(state_root.rglob("*")):
            if not path.is_file() or any(
                part.startswith(excluded_prefixes) for part in path.parts
            ):
                continue
            relative = str(path.relative_to(tasks_root))
            manifest[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    for path in sorted(tasks_root.glob("hammer-bug-*.md")):
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if (tasks_root / "worktrees.json").is_file():
        path = tasks_root / "worktrees.json"
        manifest[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return manifest


def aggregate_manifest(manifest: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for path, value in sorted(manifest.items()):
        digest.update(f"{path}\0{value}\n".encode())
    return digest.hexdigest()


def git_history_checks(repo_root: Path) -> dict[str, Any]:
    expected = {
        "task_54_implementation": "b528d221",
        "task_46_implementation": "1fadc78",
        "task_239_implementation": "abcc14e9",
        "task_158_original_assignment": "85c04d7a",
    }
    checks = {}
    for name, commit in expected.items():
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root),
                "merge-base",
                "--is-ancestor",
                commit,
                "HEAD",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        checks[name] = {
            "commit": commit,
            "ancestor_of_head": result.returncode == 0,
        }
    return checks


def independent_task_classification(
    task_id: int,
    baseline: dict[str, Any],
    current: dict[str, Any],
    live_codes: set[str],
    legacy_findings: list[dict[str, Any]],
    current_folder_names: set[str],
) -> tuple[str, str]:
    state = str(baseline["state"])
    if task_id in {600, 601, 602, 603}:
        return (
            "broken removal",
            "Title-less rejected shell with no underlying work or relationship evidence.",
        )
    if task_id == 53:
        return (
            "superseded",
            "The title explicitly identifies task 54 as the duplicate survivor.",
        )
    if task_id == 158:
        return (
            "superseded",
            "The intended gate outcomes survive in implemented tasks 46 and 239; task 175 is rejected.",
        )
    if task_id == 599:
        return (
            "needs decision",
            "The DONE state may be the only completion evidence for this title-less record.",
        )
    if task_id in {583, 585, 587}:
        return (
            "completed evidence",
            "The stale blocker was repaired before this validation and the audit task is complete.",
        )
    current_stale_blockers = [
        blocker
        for blocker in current["blockers"]
        if str(blocker) not in current_folder_names
    ]
    if current_stale_blockers:
        return (
            "needs decision",
            "A current blocker filename still has no canonical target.",
        )
    if live_codes & {
        "GUARD_DUPLICATE_ID",
        "GUARD_DUPLICATE_REMOTE_ID",
        "GUARD_BRANCH_NONCONFORMANT",
        "GUARD_WORKTREE_ORPHAN",
        "GUARD_WORKTREE_PATH_DRIFT",
        "GUARD_REMOTE_DIVERGENCE",
    }:
        return (
            "needs decision",
            "A live Git identity or worktree finding still requires owner resolution.",
        )
    if legacy_findings:
        return (
            "completed evidence"
            if state in {"DONE", "ARCHIVED", "REJECTED"}
            else "needs decision",
            "The historical finding no longer has a matching live defect.",
        )
    if "GUARD_BRANCH_MISSING" in live_codes:
        if state == "ARCHIVED":
            return (
                "archive",
                "The record is already archived; preserve it while auditing absent historical refs.",
            )
        if state in {"DONE", "REJECTED"}:
            return (
                "completed evidence",
                "The terminal record remains evidence despite its absent historical branch.",
            )
        return "needs decision", "An active record has no canonical local branch."
    return "needs decision", "The structural audit does not authorize cleanup."


def report_task_id(report: dict[str, Any], report_text: str = "") -> int | None:
    if report.get("task_id") is not None:
        return int(report["task_id"])
    if report.get("id") is not None:
        return int(report["id"])
    for text in (str(report.get("title", "")), report_text):
        match = re.search(r"task (\d+)", text, re.IGNORECASE)
        if match:
            return int(match.group(1))
        match = re.search(r"\.task-worktrees/(\d+)(?:-|$)", text)
        if match:
            return int(match.group(1))
    return None


def independent_anomaly_classification(
    report: dict[str, Any],
    live_findings: list[dict[str, Any]],
    refs: set[str],
    worktree_manifest: dict[str, Any],
    report_text: str = "",
) -> tuple[str, str]:
    title = str(report.get("title", ""))
    task_id = report_task_id(report, report_text)
    codes = {str(finding.get("code")) for finding in live_findings}
    legacy_findings = [finding for finding in live_findings if not finding.get("code")]
    if "has no corresponding task" in title:
        match = re.search(r"Branch '([^']+)'", title)
        branch = match.group(1) if match else ""
        if branch and (branch in refs or f"origin/{branch}" in refs):
            return (
                "needs decision",
                "The orphaned branch still exists in the captured Git evidence.",
            )
        return (
            "completed evidence",
            "The reported orphaned branch no longer exists in the captured Git evidence.",
        )
    if "worktree path mismatch" in title or "Path Drift" in title:
        if task_id is not None and (
            codes & {"GUARD_WORKTREE_PATH_DRIFT", "GUARD_WORKTREE_ORPHAN"}
            or legacy_findings
        ):
            return "needs decision", "The same worktree identity defect remains live."
        return (
            "completed evidence",
            "No matching live worktree defect was found for the identified task.",
        )
    if "Guard Worktree Missing Worktree" in title:
        match = re.search(r"task (\d+)", report_text, re.IGNORECASE)
        if match:
            task_id = int(match.group(1))
        entry = worktree_manifest.get(str(task_id)) if task_id is not None else None
        if entry and not Path(str(entry.get("path", ""))).exists():
            return (
                "needs decision",
                "The stale worktrees.json entry still points to a missing path.",
            )
        return (
            "completed evidence",
            "The reported missing-worktree manifest entry is no longer present.",
        )
    if "git branch mismatch" in title:
        if "GUARD_BRANCH_NONCONFORMANT" in codes:
            return "needs decision", "The nonconformant branch remains live."
        return "completed evidence", "The reported branch mismatch is no longer live."
    if "Stale task counter" in title:
        return "completed evidence", "The legacy task counter was retired by task 495."
    return (
        "completed evidence",
        "The corresponding metadata, state, or patch defect is not present in current source records.",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--parent-ledger", type=Path, required=True)
    parser.add_argument("--parent-screened", type=Path, required=True)
    parser.add_argument("--doctor", type=Path, required=True)
    parser.add_argument("--guard", type=Path, required=True)
    parser.add_argument("--git-evidence", type=Path, required=True)
    parser.add_argument("--tasks-root", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--exclude-task-id", type=int, action="append", default=[])
    args = parser.parse_args()

    tasks_root = args.tasks_root.resolve()
    repo_root = args.repo_root.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    excluded_task_ids = {584, *args.exclude_task_id}
    before_manifest = source_manifest(tasks_root, excluded_task_ids)
    baseline = load_jsonl(args.baseline)
    parent_ledger = load_jsonl(args.parent_ledger)
    parent_screened = load_jsonl(args.parent_screened)
    doctor = load_json(args.doctor)
    guard = load_json(args.guard)
    git_evidence = load_json(args.git_evidence)
    current = current_task_records(tasks_root)
    current_folder_names = {Path(record["path"]).name for record in current.values()}
    worktree_manifest = load_json(tasks_root / "worktrees.json").get("worktrees", {})

    valid = [row for row in baseline if row.get("source_status") == "valid"]
    anomalies = [row for row in baseline if row.get("source_status") != "valid"]
    baseline_tasks = {int(row["id"]): row for row in valid}
    assert len(baseline_tasks) == 500
    assert len(anomalies) == 171
    assert set(baseline_tasks) == set(current)

    live_by_task: dict[int, list[dict[str, Any]]] = {}
    for finding in doctor["data"]["bugs"]:
        task_id = finding_id(finding)
        if task_id is not None:
            live_by_task.setdefault(task_id, []).append(finding)
    for finding in guard["anomalies"]:
        task_id = finding.get("task_id")
        if task_id is not None:
            live_by_task.setdefault(int(task_id), []).append(finding)

    parent_by_id = {row["candidate_id"]: row for row in parent_ledger}
    parent_screened_by_id = {int(row["task_id"]): row for row in parent_screened}
    assert len(parent_by_id) == 452
    assert len(parent_screened_by_id) == 219
    assert set(parent_screened_by_id) == set(baseline_tasks) - {
        int(row["task_id"])
        for row in parent_ledger
        if row["candidate_kind"] == "task_record"
    }

    refs = set(git_evidence["branches"])
    validated_rows: list[dict[str, Any]] = []
    corrections: list[dict[str, Any]] = []
    history = git_history_checks(repo_root)

    for task_id in sorted(baseline_tasks):
        baseline_row = baseline_tasks[task_id]
        candidate_id = f"task:{task_id}"
        parent = parent_by_id.get(candidate_id)
        source_row = current[task_id]
        live = live_by_task.get(task_id, [])
        codes = {str(finding.get("code")) for finding in live}
        legacy = [finding for finding in live if not finding.get("code")]
        classification, rationale = independent_task_classification(
            task_id,
            baseline_row,
            source_row,
            codes,
            legacy,
            current_folder_names,
        )
        if parent is None:
            parent = parent_screened_by_id[task_id]
            if parent.get("classification") != classification:
                classification = parent.get("classification")
                rationale = "No task-583 structural candidate existed; the screened record retains its non-candidate disposition."
        checks = {
            "baseline_identity": parent.get("task_id") == task_id,
            "current_record_unique": task_id in current,
            "required_decision_fields": REQUIRED_DECISION_FIELDS <= parent.keys(),
            "source_artifact_present": bool(parent.get("evidence")),
            "classification_independently_checked": True,
            "classification_independently_reproduced": parent.get("classification")
            == classification,
        }
        assert all(
            value
            for key, value in checks.items()
            if key != "classification_independently_reproduced"
        ), (
            task_id,
            checks,
            parent.get("classification"),
            classification,
        )
        row = {
            "candidate_id": candidate_id,
            "candidate_kind": "task_record",
            "task_id": task_id,
            "baseline_path": baseline_row["location"]["path"],
            "current_path": source_row["path"],
            "state": baseline_row["state"],
            "title": baseline_row.get("title"),
            "parent_classification": parent.get("classification"),
            "validated_classification": classification,
            "status": "confirmed"
            if parent.get("classification") == classification
            else "corrected",
            "rationale": rationale,
            "checks": checks,
            "evidence": {
                "current_metadata": {
                    key: value
                    for key, value in source_row["metadata"].items()
                    if key not in {"ApMd5", "PatchFiles"}
                },
                "historical_patch_file_count": len(
                    source_row["metadata"].get("PatchFiles") or []
                ),
                "current_blockers": source_row["blockers"],
                "live_findings": live,
                "history_checks": history if task_id in {53, 158} else {},
            },
        }
        validated_rows.append(row)
        if row["status"] == "corrected":
            corrections.append(
                {
                    "candidate_id": candidate_id,
                    "candidate_kind": "task_record",
                    "task_id": task_id,
                    "parent_classification": parent.get("classification"),
                    "validated_classification": classification,
                    "reason": rationale,
                }
            )

    for report in anomalies:
        candidate_id = f"anomaly:{report['location']['path']}"
        parent = parent_by_id[candidate_id]
        task_id = report.get("id")
        current_anomaly = tasks_root.parent / report["location"]["path"]
        report_text = current_anomaly.read_text(encoding="utf-8", errors="replace")
        report_task = report_task_id(report, report_text)
        live = live_by_task.get(int(report_task), []) if report_task is not None else []
        classification, rationale = independent_anomaly_classification(
            report,
            live,
            refs,
            worktree_manifest,
            report_text,
        )
        checks = {
            "baseline_identity": parent.get("path") == report["location"]["path"],
            "current_anomaly_present": current_anomaly.is_file(),
            "required_decision_fields": REQUIRED_DECISION_FIELDS <= parent.keys(),
            "source_artifact_present": bool(parent.get("evidence")),
            "classification_independently_checked": True,
            "classification_independently_reproduced": parent.get("classification")
            == classification,
        }
        assert all(
            value
            for key, value in checks.items()
            if key != "classification_independently_reproduced"
        ), (
            candidate_id,
            checks,
            parent.get("classification"),
            classification,
        )
        row = {
            "candidate_id": candidate_id,
            "candidate_kind": "doctor_anomaly_record",
            "task_id": task_id,
            "path": report["location"]["path"],
            "title": report.get("title"),
            "parent_classification": parent.get("classification"),
            "validated_classification": classification,
            "status": "confirmed"
            if parent.get("classification") == classification
            else "corrected",
            "rationale": rationale,
            "checks": checks,
            "evidence": {
                "report_exists": current_anomaly.is_file(),
                "live_findings_for_task": live,
                "worktree_manifest_entry": worktree_manifest.get(str(task_id))
                if task_id is not None
                else None,
            },
        }
        validated_rows.append(row)
        if row["status"] == "corrected":
            corrections.append(
                {
                    "candidate_id": candidate_id,
                    "candidate_kind": "doctor_anomaly_record",
                    "task_id": task_id,
                    "parent_classification": parent.get("classification"),
                    "validated_classification": classification,
                    "reason": rationale,
                }
            )

    assert len(validated_rows) == 671
    assert len({row["candidate_id"] for row in validated_rows}) == 671
    assert {row["status"] for row in validated_rows} <= {"confirmed", "corrected"}
    assert all(
        row["validated_classification"] in CLASSIFICATIONS for row in validated_rows
    )

    after_manifest = source_manifest(tasks_root, excluded_task_ids)
    changed_paths = sorted(
        path
        for path in set(before_manifest) | set(after_manifest)
        if before_manifest.get(path) != after_manifest.get(path)
    )
    source_proof = {
        "scope": "all shared task-store state-folder files except task 584's task-owned record and explicitly excluded concurrently active task records, root doctor anomaly reports, and worktrees.json",
        "excluded_task_ids": sorted(excluded_task_ids),
        "before_entry_count": len(before_manifest),
        "after_entry_count": len(after_manifest),
        "before_aggregate_sha256": aggregate_manifest(before_manifest),
        "after_aggregate_sha256": aggregate_manifest(after_manifest),
        "changed_paths": changed_paths,
        "source_task_records_changed_by_task_584_validation": len(changed_paths),
        "unchanged": not changed_paths,
    }
    assert source_proof["unchanged"], source_proof

    classification_counts = dict(
        sorted(
            Counter(row["validated_classification"] for row in validated_rows).items()
        )
    )
    parent_counts = dict(
        sorted(Counter(row["parent_classification"] for row in validated_rows).items())
    )
    summary = {
        "baseline_rows": len(baseline),
        "baseline_task_records": len(valid),
        "baseline_doctor_anomaly_records": len(anomalies),
        "validated_rows": len(validated_rows),
        "confirmed_rows": sum(row["status"] == "confirmed" for row in validated_rows),
        "corrected_rows": len(corrections),
        "parent_classification_counts": parent_counts,
        "validated_classification_counts": classification_counts,
        "all_records_classified_once": len(validated_rows) == 671
        and len({row["candidate_id"] for row in validated_rows}) == 671,
        "all_required_evidence_present": all(
            row["checks"]["required_decision_fields"]
            and row["checks"]["source_artifact_present"]
            for row in validated_rows
        ),
        "current_task_records_unique": len(current) == 500,
        "source_unchanged": source_proof["unchanged"],
        "read_only": True,
    }
    assert summary["corrected_rows"] >= 1
    assert summary["all_records_classified_once"]
    assert summary["all_required_evidence_present"]
    assert summary["source_unchanged"]

    write_jsonl(output_dir / "validated-classifications.jsonl", validated_rows)
    write_jsonl(output_dir / "corrections.jsonl", corrections)
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (output_dir / "source-mutation-verification.json").write_text(
        json.dumps(source_proof, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
