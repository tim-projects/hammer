#!/usr/bin/env python3
"""Regenerate the task 691 physical-board ledger and create-call-site inventory."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

STATE_FOLDERS = {
    "BACKLOG": "backlog",
    "READY": "ready",
    "PROGRESSING": "progressing",
    "TESTING": "testing",
    "REVIEW": "review",
    "STAGING": "staging",
    "PR": "pr",
    "PROVISIONING": "provisioning",
    "BLOCKED": "blocked",
    "DONE": "done",
    "ARCHIVED": "archived",
    "REJECTED": "rejected",
}
REFERENCE_PATTERN = re.compile(
    r"`([^`\n]+?):(\d+)(?:-(\d+))?(?:,(\d+)(?:-(\d+))?)?`"
)


def classify(metadata: dict[str, Any]) -> tuple[str, str]:
    task_type = metadata.get("Ty")
    workflow = metadata.get("Wf")
    version = metadata.get("Wv")
    if task_type == "task" and workflow is None and version is None:
        return "legacy_task_candidate", "Ty=task and Wf/Wv both absent"
    if task_type == "task" and workflow == "generic-task-workflow" and version == 1:
        return "legacy_task_candidate", "Ty=task and obsolete generic-task-workflow@1"
    if task_type == "code" and workflow == "code-delivery-workflow" and version == 1:
        return "code_workflow_candidate", "Ty=code and obsolete code-delivery-workflow@1"
    if task_type == "task" and workflow == "task-workflow" and version == 1:
        return "final_task", "Ty=task and final task-workflow@1"
    if task_type == "code" and workflow == "code-workflow" and version == 1:
        return "final_code", "Ty=code and final code-workflow@1"
    if task_type is None:
        return "missing_type", "Ty absent; filename inference forbidden"
    if task_type in {"task", "code"}:
        return (
            "partial_or_invalid_task_code",
            "partial, unknown, mismatched, or unsupported task/code workflow metadata",
        )
    if workflow is None and version is None:
        return "other_type_missing_workflow", "outside task/code migration scope"
    if workflow is not None and version is not None:
        return "other_type_with_workflow", "outside task/code migration scope"
    return (
        "partial_or_invalid_task_code",
        "partial, unknown, mismatched, or unsupported task/code workflow metadata",
    )


def build_inventory(board: Path) -> list[dict[str, Any]]:
    missing = [name for name in STATE_FOLDERS.values() if not (board / name).is_dir()]
    if missing:
        raise ValueError(f"board is missing state folders: {', '.join(missing)}")

    rows: list[dict[str, Any]] = []
    for state, folder in STATE_FOLDERS.items():
        for record_dir in sorted((board / folder).iterdir()):
            metadata_path = record_dir / "meta.json"
            if not record_dir.is_dir() or not metadata_path.is_file():
                continue
            raw = metadata_path.read_bytes()
            metadata = json.loads(raw)
            classification, reason = classify(metadata)
            rows.append(
                {
                    "branch": metadata.get("Br"),
                    "classification": classification,
                    "id": metadata.get("Id"),
                    "metadata_sha256": hashlib.sha256(raw).hexdigest(),
                    "path": f".tasks/{folder}/{record_dir.name}",
                    "reason": reason,
                    "state": state.lower(),
                    "type": metadata.get("Ty"),
                    "workflow": metadata.get("Wf"),
                    "workflow_version": metadata.get("Wv"),
                }
            )
    return rows


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }


def build_create_call_sites(root: Path) -> tuple[list[str], list[str]]:
    python_calls: list[str] = []
    cli_calls: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if any(part in {".git", ".tasks", "audit"} for part in relative.parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        parents = _parents(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                function = node.func
                name = (
                    function.attr
                    if isinstance(function, ast.Attribute)
                    else function.id
                    if isinstance(function, ast.Name)
                    else ""
                )
                if name in {"create", "create_task"}:
                    python_calls.append(f"{relative}:{node.lineno}: python {name} call")
            if isinstance(node, ast.Constant) and node.value == "create":
                parent = parents.get(node)
                if isinstance(parent, (ast.List, ast.Tuple)):
                    cli_calls.append(f"{relative}:{node.lineno}: CLI create argument")
    return sorted(set(python_calls)), sorted(set(cli_calls))


def write_snapshot_manifest(
    rows: list[dict[str, Any]],
    output: Path,
    source_revision: str,
    generated_at: str,
) -> None:
    counts = Counter(row["classification"] for row in rows)
    manifest = {
        "artifact_kind": "timestamped_board_evidence_snapshot",
        "source_revision": source_revision,
        "generated_at": generated_at,
        "board_path": ".tasks",
        "physical_records": len(rows),
        "non_archived_records": sum(row["state"] != "archived" for row in rows),
        "classifications": dict(sorted(counts.items())),
        "contract": {
            "counts_are_timestamped_evidence": True,
            "counts_are_invariant_totals": False,
            "counts_are_migration_caps": False,
            "migration_selection": (
                "At execution time, recompute the exact candidate set from each "
                "record's metadata using the exact predicates in impact-matrix.md "
                "section 4."
            ),
        },
    }
    output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def write_inventory(rows: list[dict[str, Any]], output: Path) -> None:
    output.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        encoding="utf-8",
    )


def write_create_call_sites(
    python_calls: list[str],
    cli_calls: list[str],
    output: Path,
    source_revision: str,
    generated_at: str,
) -> None:
    lines = [
        "Task 691 task-record creation call-site inventory",
        f"Source revision: {source_revision}",
        f"Generated at: {generated_at}",
        "Scope: Python calls named create/create_task plus CLI argv lists/tuples containing create.",
        "Excluded: branch-create commands, parser registrations, and non-CLI sets.",
        f"Python create/create_task calls: {len(python_calls)}",
        f"CLI create argument sites: {len(cli_calls)}",
        f"Total exact code sites: {len(python_calls) + len(cli_calls)}",
        "",
        "[python create/create_task calls]",
        *python_calls,
        "",
        "[CLI create argument sites]",
        *cli_calls,
        "",
    ]
    output.write_text("\n".join(lines), encoding="utf-8")


def matrix_reference_failures(matrix: str, root: Path) -> list[dict[str, Any]]:
    failures = []
    for match in REFERENCE_PATTERN.finditer(matrix):
        path = match.group(1)
        numbers = [int(value) for value in match.groups()[1:] if value is not None]
        candidate = root / path
        if not candidate.is_file():
            failures.append({"path": path, "numbers": numbers, "reason": "missing"})
            continue
        line_count = len(candidate.read_text(encoding="utf-8").splitlines())
        if max(numbers) > line_count:
            failures.append(
                {
                    "path": path,
                    "numbers": numbers,
                    "line_count": line_count,
                    "reason": "out_of_range",
                }
            )
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--board", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument(
        "--generated-at",
        help="UTC ISO-8601 snapshot timestamp; defaults to the current time",
    )
    args = parser.parse_args()
    generated_at = args.generated_at or datetime.now().astimezone().isoformat(
        timespec="seconds"
    )

    rows = build_inventory(args.board)
    python_calls, cli_calls = build_create_call_sites(Path(__file__).resolve().parents[1])
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_inventory(rows, args.output_dir / "board-inventory.jsonl")
    write_snapshot_manifest(
        rows,
        args.output_dir / "board-snapshot.json",
        args.source_revision,
        generated_at,
    )
    write_create_call_sites(
        python_calls,
        cli_calls,
        args.output_dir / "create-call-sites.txt",
        args.source_revision,
        generated_at,
    )
    counts = Counter(row["classification"] for row in rows)
    print(
        json.dumps(
            {
                "source_revision": args.source_revision,
                "generated_at": generated_at,
                "physical_records": len(rows),
                "non_archived_records": sum(row["state"] != "archived" for row in rows),
                "classifications": dict(sorted(counts.items())),
                "python_create_calls": len(python_calls),
                "cli_create_sites": len(cli_calls),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
