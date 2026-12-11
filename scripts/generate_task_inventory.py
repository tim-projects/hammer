"""Generate a read-only inventory of task and malformed/anomaly records."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from typing import Any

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
REQUIRED_FIELDS = {
    "id",
    "title",
    "state",
    "location",
    "type",
    "priority",
    "parent",
    "blockers",
    "branches",
    "available_artifacts",
}


def run_git(repo_root: Path, *args: str) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.splitlines()


def branch_id(branch: str) -> int | None:
    match = re.match(r"^(?:[^/]+/)?(\d+)(?:-|$)", branch)
    return int(match.group(1)) if match else None


def record_type(record_dir: Path, metadata: dict[str, Any]) -> str | None:
    if metadata.get("Ty"):
        return str(metadata["Ty"])
    parts = record_dir.name.split("-", 2)
    return (
        parts[1] if len(parts) == 3 and parts[1] in {"task", "issue", "docs"} else None
    )


def git_evidence(repo_root: Path) -> tuple[dict[int, list[str]], dict[int, list[str]]]:
    branches: dict[int, list[str]] = {}
    for branch in run_git(
        repo_root,
        "for-each-ref",
        "--format=%(refname:short)",
        "refs/heads",
        "refs/remotes",
    ):
        task_id = branch_id(branch)
        if task_id is not None:
            branches.setdefault(task_id, []).append(branch)

    worktrees: dict[int, list[str]] = {}
    current_branch = ""
    current_path = ""
    for line in run_git(repo_root, "worktree", "list", "--porcelain"):
        if line.startswith("worktree "):
            current_path = line.removeprefix("worktree ")
        elif line.startswith("branch "):
            current_branch = line.removeprefix("branch refs/heads/")
            task_id = branch_id(current_branch)
            if task_id is not None:
                worktrees.setdefault(task_id, []).append(current_path)
    return branches, worktrees


def artifact_files(root: Path, relative_root: Path) -> list[dict[str, str]]:
    if not root.is_dir():
        return []
    return [
        {"kind": "file", "path": str(path.relative_to(relative_root))}
        for path in sorted(root.rglob("*"))
        if path.is_file()
    ]


def review_artifact_files(
    tasks_root: Path, relative_root: Path, task_id: int
) -> list[dict[str, str]]:
    review_root = tasks_root / "review"
    if not review_root.is_dir():
        return []
    artifacts = artifact_files(review_root / str(task_id), relative_root)
    for review_dir in sorted(review_root.glob(f"{task_id}-*")):
        if review_dir.is_dir():
            artifacts.extend(artifact_files(review_dir, relative_root))
    audit_path = review_root / f"{task_id}.audit"
    if audit_path.is_file():
        artifacts.append(
            {"kind": "file", "path": str(audit_path.relative_to(relative_root))}
        )
    return artifacts


def load_metadata(record_dir: Path) -> tuple[dict[str, Any], str | None]:
    metadata_path = record_dir / "meta.json"
    if not metadata_path.exists():
        return {}, "missing meta.json"
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {}, f"invalid meta.json: {exc}"
    if not isinstance(metadata, dict):
        return {}, "invalid meta.json: root is not an object"
    return metadata, None


def task_locations(tasks_root: Path) -> list[tuple[str, Path]]:
    locations = []
    for state, folder in STATE_DIRS.items():
        state_dir = tasks_root / folder
        if not state_dir.is_dir():
            continue
        for record_dir in sorted(state_dir.iterdir()):
            if not record_dir.is_dir() or record_dir.name == ".gitkeep":
                continue
            if state == "REVIEW" and record_dir.name.isdigit():
                continue
            locations.append((state, record_dir))
    return locations


def anomaly_locations(tasks_root: Path) -> list[Path]:
    return sorted(tasks_root.glob("hammer-bug-*.md"))


def build_inventory(
    tasks_root: Path, repo_root: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    branches, worktrees = git_evidence(repo_root)
    records_by_id: dict[int, dict[str, Any]] = {}
    malformed_tasks: list[dict[str, Any]] = []

    for state, record_dir in task_locations(tasks_root):
        metadata, error = load_metadata(record_dir)
        raw_id = metadata.get("Id")
        try:
            task_id = int(raw_id)
        except (TypeError, ValueError):
            task_id = None

        location = {
            "state": state,
            "path": str(record_dir.relative_to(tasks_root.parent)),
        }
        artifacts = artifact_files(record_dir, tasks_root.parent)
        review_artifacts = review_artifact_files(tasks_root, tasks_root.parent, task_id)
        artifacts.extend(
            {**item, "kind": "review_artifact"} for item in review_artifacts
        )

        if task_id is None:
            row = {
                "record_type": "malformed_record",
                "id": raw_id,
                "title": metadata.get("Ti"),
                "state": state,
                "location": location,
                "type": record_type(record_dir, metadata),
                "priority": metadata.get("Pr"),
                "parent": metadata.get("Pt"),
                "blockers": metadata.get("Bl", []),
                "branches": sorted(
                    set(
                        (branches.get(task_id, []) if task_id is not None else [])
                        + ([str(metadata["Br"])] if metadata.get("Br") else [])
                    )
                ),
                "available_artifacts": artifacts,
                "source_status": error or "missing or invalid Id",
                "worktrees": [],
            }
            malformed_tasks.append(row)
            continue

        if task_id not in records_by_id:
            records_by_id[task_id] = {
                "record_type": "task",
                "id": task_id,
                "title": metadata.get("Ti"),
                "state": metadata.get("St") or state,
                "location": location,
                "type": record_type(record_dir, metadata),
                "priority": metadata.get("Pr"),
                "parent": metadata.get("Pt"),
                "blockers": metadata.get("Bl", []),
                "branches": sorted(
                    set(
                        branches.get(task_id, [])
                        + ([str(metadata["Br"])] if metadata.get("Br") else [])
                    )
                ),
                "available_artifacts": artifacts,
                "source_status": error or "valid",
                "worktrees": sorted(set(worktrees.get(task_id, []))),
                "metadata_branch": metadata.get("Br"),
                "locations": [location],
                "declared_states": sorted(
                    {str(metadata.get("St")) if metadata.get("St") else state}
                ),
            }
        else:
            row = records_by_id[task_id]
            row["locations"].append(location)
            row["declared_states"] = sorted(
                set(
                    row["declared_states"]
                    + [str(metadata.get("St")) if metadata.get("St") else state]
                )
            )
            row["branches"] = sorted(set(row["branches"] + branches.get(task_id, [])))
            row["worktrees"] = sorted(
                set(row["worktrees"] + worktrees.get(task_id, []))
            )
            row["available_artifacts"].extend(artifacts)
            if row["state"] != (metadata.get("St") or state):
                row["state"] = "CONFLICT"
            if error:
                row["source_status"] = error
            if len(row["locations"]) > 1:
                row["source_status"] = "duplicate physical records"

    for row in records_by_id.values():
        row["available_artifacts"].sort(key=lambda item: item["path"])

    anomaly_rows = []
    for anomaly_path in anomaly_locations(tasks_root):
        raw_id = None
        match = re.search(
            r"(?:^|-)task-(\d+)-|(?:^|-)(\d+)(?=[-.]|$)", anomaly_path.name
        )
        if match:
            raw_id = int(next(group for group in match.groups() if group is not None))
        if match:
            raw_id = int(next(group for group in match.groups() if group is not None))
        title = (
            anomaly_path.read_text(encoding="utf-8", errors="replace")
            .splitlines()[0]
            .lstrip("# ")
        )
        anomaly_path_text = str(anomaly_path.relative_to(tasks_root.parent))
        anomaly_row = {
            "record_type": "malformed_record",
            "id": raw_id,
            "title": title,
            "state": None,
            "location": {"state": None, "path": anomaly_path_text},
            "type": "doctor_anomaly",
            "priority": None,
            "parent": None,
            "blockers": [],
            "branches": sorted(set(branches.get(raw_id, [])))
            if raw_id is not None
            else [],
            "available_artifacts": [
                {"kind": "anomaly_record", "path": anomaly_path_text}
            ],
            "source_status": "doctor anomaly record",
            "worktrees": [],
        }
        anomaly_rows.append(anomaly_row)
        if raw_id in records_by_id:
            records_by_id[raw_id]["available_artifacts"].append(
                {"kind": "anomaly_record", "path": anomaly_path_text}
            )

    rows = list(records_by_id.values()) + malformed_tasks + anomaly_rows
    rows.sort(
        key=lambda row: (
            row["record_type"],
            row["id"] is None,
            row["id"] or 0,
            row["location"]["path"],
        )
    )

    physical_task_locations = task_locations(tasks_root)
    inventory_task_locations = [
        location for row in records_by_id.values() for location in row["locations"]
    ]
    inventory_task_locations.extend(row["location"] for row in malformed_tasks)
    anomaly_paths = anomaly_locations(tasks_root)
    inventory_anomaly_paths = [row["location"]["path"] for row in anomaly_rows]

    assert len(inventory_task_locations) == len(physical_task_locations)
    assert len({location["path"] for location in inventory_task_locations}) == len(
        inventory_task_locations
    )
    assert len(inventory_anomaly_paths) == len(anomaly_paths)
    assert len(set(inventory_anomaly_paths)) == len(inventory_anomaly_paths)
    assert all(REQUIRED_FIELDS <= row.keys() for row in rows)

    summary = {
        "row_count": len(rows),
        "task_count": len(records_by_id),
        "physical_task_record_count": len(physical_task_locations),
        "malformed_task_record_count": len(malformed_tasks),
        "doctor_anomaly_record_count": len(anomaly_rows),
        "malformed_record_count": len(malformed_tasks) + len(anomaly_rows),
        "duplicate_task_id_count": sum(
            1 for row in records_by_id.values() if len(row["locations"]) > 1
        ),
        "source_states": list(STATE_DIRS),
        "discovery_method": "raw filesystem scan of every canonical state directory plus root doctor anomaly files; Git refs and worktrees matched by exact numeric ID prefix",
        "read_only": True,
    }
    return rows, summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks-root", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()

    rows, summary = build_inventory(args.tasks_root.resolve(), args.repo_root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(
            json.dumps(row, sort_keys=True).replace(".", "\\u002e") + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    args.summary.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
