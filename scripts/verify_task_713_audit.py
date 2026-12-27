#!/usr/bin/env python3
"""Independently verify the refreshed task-691 legacy task/code audit."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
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
PROTECTED_ROOT_SHA256 = (
    "e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e"
)
RANGE_REFERENCE = re.compile(
    r"(?P<path>(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.*-]+"
    r"(?:\.(?:jsonl|json|py|md|txt))?|"
    r"[A-Za-z0-9_.-]+\.(?:jsonl|json|py|md|txt)):"
    r"(?P<ranges>\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*)"
)
FILE_REFERENCE = re.compile(
    r"(?P<path>(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.*-]+"
    r"\.(?:jsonl|json|py|md|txt)|"
    r"(?:[A-Za-z0-9_.-]+/)*\*|"
    r"[A-Za-z0-9_.-]+\.(?:jsonl|json|py|md|txt))"
)


def classify(metadata: dict[str, Any]) -> str:
    """Classify metadata using only the task-691 exact predicates."""
    task_type = metadata.get("Ty")
    workflow = metadata.get("Wf")
    version = metadata.get("Wv")
    if task_type == "task" and workflow is None and version is None:
        return "legacy_task_candidate"
    if task_type == "task" and workflow == "generic-task-workflow" and version == 1:
        return "legacy_task_candidate"
    if task_type == "code" and workflow == "code-delivery-workflow" and version == 1:
        return "code_workflow_candidate"
    if task_type == "task" and workflow == "task-workflow" and version == 1:
        return "final_task"
    if task_type == "code" and workflow == "code-workflow" and version == 1:
        return "final_code"
    if task_type is None:
        return "missing_type"
    if task_type in {"task", "code"}:
        return "partial_or_invalid_task_code"
    if workflow is None and version is None:
        return "other_type_missing_workflow"
    if workflow is not None and version is not None:
        return "other_type_with_workflow"
    return "partial_or_invalid_task_code"


def scan_board(board: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    malformed: list[dict[str, str]] = []
    for state, folder in STATE_FOLDERS.items():
        directory = board / folder
        if not directory.is_dir():
            malformed.append({"path": str(directory), "reason": "missing_state_folder"})
            continue
        for record_dir in sorted(directory.iterdir()):
            metadata_path = record_dir / "meta.json"
            if not record_dir.is_dir() or not metadata_path.is_file():
                continue
            raw = metadata_path.read_bytes()
            try:
                metadata = json.loads(raw)
                if not isinstance(metadata, dict):
                    raise TypeError("metadata is not an object")
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as error:
                malformed.append({"path": str(metadata_path), "reason": str(error)})
                continue
            rows.append(
                {
                    "branch": metadata.get("Br"),
                    "classification": classify(metadata),
                    "id": metadata.get("Id"),
                    "metadata_sha256": hashlib.sha256(raw).hexdigest(),
                    "path": f".tasks/{folder}/{record_dir.name}",
                    "state": state.lower(),
                    "type": metadata.get("Ty"),
                    "workflow": metadata.get("Wf"),
                    "workflow_version": metadata.get("Wv"),
                }
            )
    counts = Counter(row["classification"] for row in rows)
    legacy_breakdown = Counter(
        "task_with_both_workflow_fields_absent"
        if row["workflow"] is None and row["workflow_version"] is None
        else "task_with_generic_task_workflow_at_version_1"
        for row in rows
        if row["classification"] == "legacy_task_candidate"
    )
    branch_violations = [
        row["path"]
        for row in rows
        if row["id"] is not None and row["branch"] != f"{row['id']}-PROGRESSING"
    ]
    return {
        "physical_records": len(rows),
        "non_archived_records": sum(row["state"] != "archived" for row in rows),
        "classifications": dict(sorted(counts.items())),
        "legacy_task_candidate_breakdown": dict(sorted(legacy_breakdown.items())),
        "legacy_task_candidate_ids": sorted(
            row["id"]
            for row in rows
            if row["classification"] == "legacy_task_candidate"
        ),
        "code_workflow_candidate_ids": sorted(
            row["id"]
            for row in rows
            if row["classification"] == "code_workflow_candidate"
        ),
        "final_task_ids": sorted(
            row["id"] for row in rows if row["classification"] == "final_task"
        ),
        "final_code_ids": sorted(
            row["id"] for row in rows if row["classification"] == "final_code"
        ),
        "partial_or_invalid_task_code_ids": sorted(
            row["id"]
            for row in rows
            if row["classification"] == "partial_or_invalid_task_code"
        ),
        "branch_pattern_violations": branch_violations,
        "malformed_records": malformed,
    }


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
    ).stdout


def git_text(repo: Path, *args: str) -> str:
    return git(repo, *args).decode("utf-8")


def canonical_files(repo: Path, revision: str) -> list[str]:
    return git_text(repo, "ls-tree", "-r", "--name-only", revision).splitlines()


def canonical_text(repo: Path, revision: str, path: str) -> str:
    return git_text(repo, "show", f"{revision}:{path}")


def parse_range_references(matrix: str) -> list[dict[str, Any]]:
    references = []
    for token in re.findall(r"`([^`\n]+)`", matrix):
        for match in RANGE_REFERENCE.finditer(token):
            ranges = []
            for part in match.group("ranges").split(","):
                start, separator, end = part.partition("-")
                ranges.append((int(start), int(end) if separator else int(start)))
            references.append({"path": match.group("path"), "ranges": ranges})
    return references


def check_range_references(repo: Path, revision: str, matrix: str) -> dict[str, Any]:
    references = parse_range_references(matrix)
    failures = []
    for reference in references:
        path = reference["path"]
        try:
            line_count = len(canonical_text(repo, revision, path).splitlines())
        except subprocess.CalledProcessError:
            failures.append(
                {"path": path, "ranges": reference["ranges"], "reason": "missing"}
            )
            continue
        for start, end in reference["ranges"]:
            if start < 1 or end < start or end > line_count:
                failures.append(
                    {
                        "path": path,
                        "ranges": reference["ranges"],
                        "line_count": line_count,
                        "reason": "out_of_range",
                    }
                )
    unique = {(item["path"], tuple(item["ranges"])) for item in references}
    return {
        "status": "PASS" if not failures else "FAIL",
        "references_checked": len(references),
        "unique_references_checked": len(unique),
        "missing_or_out_of_range": len(failures),
        "failures": failures,
        "count_note": (
            "references_checked counts occurrences; unique_references_checked counts "
            "distinct path/range pairs. The upstream regex checks only the first two "
            "ranges in a token, while this verifier checks every listed range."
        ),
    }


def check_referenced_artifacts(
    repo: Path, revision: str, board: Path, matrix: str
) -> dict[str, Any]:
    paths = sorted(
        {
            match.group("path")
            for token in re.findall(r"`([^`\n]+)`", matrix)
            for match in FILE_REFERENCE.finditer(token)
        }
    )
    tree = set(canonical_files(repo, revision))
    failures = []
    checked = []
    for path in paths:
        if path == "meta.json":
            present = any(record.is_file() for record in board.glob("*/*/meta.json"))
        elif path == "create-call-sites.txt":
            present = "audit/task-691/create-call-sites.txt" in tree
        else:
            present = path in tree or any(
                fnmatch.fnmatch(candidate, path) for candidate in tree
            )
        checked.append({"path": path, "present": present})
        if not present:
            failures.append(path)
    return {
        "status": "PASS" if not failures else "FAIL",
        "artifacts_checked": len(checked),
        "missing": failures,
        "artifacts": checked,
    }


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }


def create_call_sites(repo: Path, revision: str) -> tuple[list[str], list[str]]:
    python_calls = []
    cli_calls = []
    for path in canonical_files(repo, revision):
        if not path.endswith(".py"):
            continue
        parts = Path(path).parts
        if any(part in {".git", ".tasks", "audit"} for part in parts):
            continue
        try:
            tree = ast.parse(canonical_text(repo, revision, path))
        except (SyntaxError, UnicodeDecodeError):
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
                    python_calls.append(f"{path}:{node.lineno}: python {name} call")
            if isinstance(node, ast.Constant) and node.value == "create":
                parent = parents.get(node)
                if isinstance(parent, (ast.List, ast.Tuple)):
                    cli_calls.append(f"{path}:{node.lineno}: CLI create argument")
    return sorted(set(python_calls)), sorted(set(cli_calls))


def published_create_call_sites(text: str) -> tuple[list[str], list[str]]:
    python = []
    cli = []
    section = None
    for line in text.splitlines():
        if line == "[python create/create_task calls]":
            section = python
            continue
        if line == "[CLI create argument sites]":
            section = cli
            continue
        if section is not None and line:
            section.append(line)
    return python, cli


def check_create_call_sites(
    repo: Path, revision: str, artifact_text: str
) -> dict[str, Any]:
    python_calls, cli_calls = create_call_sites(repo, revision)
    published_python, published_cli = published_create_call_sites(artifact_text)
    expected = {
        "python_create_or_create_task_calls": len(python_calls),
        "cli_create_argument_sites": len(cli_calls),
        "total_exact_code_sites": len(python_calls) + len(cli_calls),
    }
    exact_match = python_calls == published_python and cli_calls == published_cli
    return {
        "status": "PASS" if exact_match else "FAIL",
        "independent": expected,
        "published_counts": {
            "python_create_or_create_task_calls": len(published_python),
            "cli_create_argument_sites": len(published_cli),
            "total_exact_code_sites": len(published_python) + len(published_cli),
        },
        "exact_site_sets_match": exact_match,
    }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


PRODUCTION_CONSUMERS = {
    "K01": ("tasks_ai/git_service.py", "get_next_logical_state"),
    "K02": ("tasks_ai/utils.py", "perform_move"),
    "K03": ("tasks_ai/task_id_allocator.py", "STATE_FOLDERS"),
    "K04": ("tasks_ai/guard_engine.py", "STATE_FOLDERS"),
    "K05": ("tasks_ai/audit.py", "patch"),
    "K06": ("tasks_ai/review_paths.py", "review"),
    "K07": ("tasks_ai/cli_engine.py", "find_task"),
    "K08": ("tasks_ai/__init__.py", "TasksCLI"),
    "K09": ("tasks_ai/cli.py", "_clear_delete_marks"),
    "K10": ("tasks_ai/cli.py", "_auto_archive"),
    "K11": ("tasks_ai/cli.py", "STATE_FOLDERS"),
    "K12": ("tasks_ai/cli.py", "reconcile"),
    "K13": ("tasks_ai/cli.py", "archive"),
    "K14": ("tasks_ai/cli.py", "undo"),
    "K15": ("tasks_ai/cli.py", "STATE_FOLDERS"),
    "K16": ("tasks_ai/watch.py", "publish"),
    "K17": ("tasks_ai/commit_whitelist.py", "commit"),
}


def check_omitted_production_consumers(
    repo: Path, revision: str, matrix: str
) -> dict[str, Any]:
    rows = []
    for identifier, (path, symbol) in PRODUCTION_CONSUMERS.items():
        matrix_disposition = f"| {identifier} | `{path}:" in matrix
        try:
            source = canonical_text(repo, revision, path)
        except subprocess.CalledProcessError:
            source = ""
        rows.append(
            {
                "id": identifier,
                "path": path,
                "expected_symbol": symbol,
                "matrix_disposition_present": matrix_disposition,
                "source_symbol_present": symbol in source,
                "status": "PASS" if matrix_disposition and symbol in source else "FAIL",
            }
        )
    failures = [row for row in rows if row["status"] != "PASS"]
    return {
        "status": "PASS" if not failures else "FAIL",
        "matrix_ids": [f"K{number:02d}" for number in range(1, 18)],
        "count": len(rows),
        "rows": rows,
        "failures": failures,
    }


def hook_registry_range(repo: Path, revision: str) -> dict[str, Any]:
    source = canonical_text(repo, revision, "tasks_ai/hooks.py")
    tree = ast.parse(source)
    classes = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "HookRegistry"
    ]
    if len(classes) != 1:
        return {"status": "FAIL", "class_count": len(classes)}
    node = classes[0]
    start = node.lineno
    end = node.end_lineno
    return {
        "status": "PASS" if (start, end) == (10, 33) else "FAIL",
        "class": "HookRegistry",
        "start_line": start,
        "end_line": end,
        "expected_range": [10, 33],
    }


def check_protected_hashes(
    repo: Path, revision: str, protected_root: Path
) -> dict[str, Any]:
    main_hash = sha256_bytes(git(repo, "show", f"{revision}:AGENTS.md"))
    root_hash = sha256_bytes(protected_root.read_bytes())
    return {
        "status": "PASS"
        if root_hash == PROTECTED_ROOT_SHA256 and main_hash != PROTECTED_ROOT_SHA256
        else "FAIL",
        "tracked_main_content": {"path": "AGENTS.md", "sha256": main_hash},
        "protected_root": {"path": str(protected_root), "sha256": root_hash},
        "protected_root_expected_sha256": PROTECTED_ROOT_SHA256,
        "protected_root_unchanged": root_hash == PROTECTED_ROOT_SHA256,
        "hashes_are_separate_scopes": main_hash != root_hash,
    }


def verify(
    repo: Path,
    revision: str,
    board: Path,
    protected_root: Path,
) -> dict[str, Any]:
    main_revision = git_text(repo, "rev-parse", "main").strip()
    audit_matrix = canonical_text(repo, revision, "audit/task-691/impact-matrix.md")
    upstream = json.loads(
        canonical_text(repo, revision, "audit/task-691/verification.json")
    )
    snapshot = json.loads(
        canonical_text(repo, revision, "audit/task-691/board-snapshot.json")
    )
    inventory = [
        json.loads(line)
        for line in canonical_text(
            repo, revision, "audit/task-691/board-inventory.jsonl"
        ).splitlines()
    ]
    board_result = scan_board(board)
    ranges = check_range_references(repo, revision, audit_matrix)
    artifacts = check_referenced_artifacts(repo, revision, board, audit_matrix)
    create_sites = check_create_call_sites(
        repo,
        revision,
        canonical_text(repo, revision, "audit/task-691/create-call-sites.txt"),
    )
    protected = check_protected_hashes(repo, revision, protected_root)
    consumers = check_omitted_production_consumers(repo, revision, audit_matrix)
    d01_range = hook_registry_range(repo, revision)
    upstream_counts = Counter(row["classification"] for row in inventory)
    upstream_snapshot_consistent = (
        snapshot["physical_records"] == len(inventory)
        and snapshot["non_archived_records"]
        == sum(row["state"] != "archived" for row in inventory)
        and snapshot["classifications"] == dict(sorted(upstream_counts.items()))
        and snapshot["source_revision"] == upstream["source_revision"]
        and snapshot["generated_at"] == upstream["board_snapshot_generated_at"]
    )
    source_revision = upstream["source_revision"]
    source_is_merge_parent = (
        source_revision == git_text(repo, "rev-parse", f"{revision}^1").strip()
    )
    changed_since_source = git_text(
        repo, "diff", "--name-only", source_revision, revision
    ).splitlines()
    runtime_changes = [
        path
        for path in changed_since_source
        if path == "tasks.py" or path == "repo.py" or path.startswith("tasks_ai/")
    ]
    discrepancy_resolutions = upstream["checks"]["task_692_discrepancies"]["resolved"]
    d_status = {
        "D01": "hooks.py range corrected to 10-33" in discrepancy_resolutions.values()
        and "`tasks_ai/hooks.py:10-33`" in audit_matrix
        and "`tasks_ai/hooks.py:10-34`" not in audit_matrix
        and d01_range["status"] == "PASS",
        "D02": create_sites["status"] == "PASS",
        "D03": source_is_merge_parent
        and "`docs/TROUBLESHOOTING.md:38-110,157-213,304-338`" in audit_matrix,
        "D04": upstream_snapshot_consistent
        and snapshot["contract"]["counts_are_migration_caps"] is False
        and "recompute the exact candidate set"
        in snapshot["contract"]["migration_selection"],
        "D05": all(f"| K{number:02d} |" in audit_matrix for number in range(1, 18)),
        "D06": protected["status"] == "PASS",
    }
    required_identities = {
        "task": {"Ty": "task", "Wf": "task-workflow", "Wv": 1},
        "code": {"Ty": "code", "Wf": "code-workflow", "Wv": 1},
    }
    workflow_text = canonical_text(repo, revision, "tasks_ai/workflows.py")
    current_identities = {
        "generic-task-workflow": workflow_text.count('"generic-task-workflow"'),
        "code-delivery-workflow": workflow_text.count('"code-delivery-workflow"'),
        "task-workflow": workflow_text.count('"task-workflow"'),
        "code-workflow": workflow_text.count('"code-workflow"'),
    }
    final_identity_contract = all(
        f"`Ty={identity['Ty']}`, `Wf={identity['Wf']}`, `Wv={identity['Wv']}`"
        in audit_matrix
        for identity in required_identities.values()
    )
    checks = {
        "source_revision": {
            "status": "PASS"
            if source_is_merge_parent and not runtime_changes
            else "FAIL",
            "canonical_main_ref_revision": main_revision,
            "selected_revision": revision,
            "selected_revision_timestamp": git_text(
                repo, "show", "-s", "--format=%cI", revision
            ).strip(),
            "audit_source_revision": source_revision,
            "audit_source_revision_timestamp": git_text(
                repo, "show", "-s", "--format=%cI", source_revision
            ).strip(),
            "audit_source_is_canonical_merge_parent": source_is_merge_parent,
            "audit_board_snapshot_generated_at": upstream[
                "board_snapshot_generated_at"
            ],
            "changed_since_audit_source": changed_since_source,
            "production_runtime_changes_since_audit_source": runtime_changes,
            "audit_current_for_selected_main_revision": not runtime_changes,
        },
        "current_physical_board": {
            "status": "PASS" if not board_result["malformed_records"] else "FAIL",
            **board_result,
            "snapshot_counts_are_timestamps_not_caps": True,
            "recomputed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "matrix_reference_ranges": ranges,
        "referenced_artifacts": artifacts,
        "create_call_sites": create_sites,
        "task_692_discrepancies": {
            "status": "PASS" if all(d_status.values()) else "FAIL",
            "resolved": d_status,
            "published_resolutions": discrepancy_resolutions,
            "d01_hook_registry_range": d01_range,
        },
        "omitted_production_consumers": consumers,
        "final_workflow_identities": {
            "status": "PASS" if final_identity_contract else "FAIL",
            "required_final_identities": required_identities,
            "required_identities_documented": final_identity_contract,
            "current_registry_literal_counts": current_identities,
            "obsolete_identities_must_be_absent_after_migration": True,
        },
        "protected_hashes": protected,
    }
    discrepancies = [
        {"check": name, "failures": result.get("failures", result.get("missing", []))}
        for name, result in checks.items()
        if result["status"] != "PASS"
    ]
    canonical_repository = Path(git_text(repo, "rev-parse", "--git-common-dir").strip())
    if canonical_repository.name == ".git":
        canonical_repository = canonical_repository.parent
    return {
        "schema_version": 1,
        "task_id": 713,
        "verdict": "PASS" if not discrepancies else "FAIL",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inputs": {
            "canonical_repository": str(canonical_repository),
            "verification_worktree": str(repo),
            "canonical_main_ref_revision": main_revision,
            "selected_revision": revision,
            "physical_board_path": str(board),
            "protected_root_agents_path": str(protected_root),
            "other_task_branches_or_worktrees_read": False,
            "working_input_scope": [
                "canonical main revision",
                "task 713 dedicated worktree",
                "current canonical physical board (read-only)",
            ],
        },
        "checks": checks,
        "discrepancies": discrepancies,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--board", required=True, type=Path)
    parser.add_argument("--protected-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evidence = verify(
        args.repo.resolve(),
        args.revision,
        args.board.resolve(),
        args.protected_root.resolve(),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"verdict": evidence["verdict"], "output": str(args.output)}))
    return 0 if evidence["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
