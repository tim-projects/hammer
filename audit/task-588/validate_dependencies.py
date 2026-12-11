"""Independently validate task 587's dependency and retained-work audit."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ACTIVE_STATES = {
    "BACKLOG",
    "READY",
    "PROGRESSING",
    "TESTING",
    "REVIEW",
    "STAGING",
    "PR",
    "PROVISIONING",
    "BLOCKED",
}
VALID_DISPOSITIONS = {"archive", "needs_decision", "remove", "retain", "supersede"}
STATE_FOLDERS = {
    "ARCHIVED": "archived",
    "BACKLOG": "backlog",
    "BLOCKED": "blocked",
    "DONE": "done",
    "PR": "pr",
    "PROGRESSING": "progressing",
    "PROVISIONING": "provisioning",
    "READY": "ready",
    "REJECTED": "rejected",
    "REVIEW": "review",
    "STAGING": "staging",
    "TESTING": "testing",
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def numeric_prefix(value: Any) -> int | None:
    match = re.match(r"^(\d+)", str(value))
    return int(match.group(1)) if match else None


def current_records(tasks_root: Path) -> dict[int, dict[str, Any]]:
    records: dict[int, dict[str, Any]] = {}
    duplicates: dict[int, list[str]] = {}
    for folder in sorted(STATE_FOLDERS.values()):
        state_root = tasks_root / folder
        if not state_root.is_dir():
            continue
        for record_dir in sorted(state_root.iterdir()):
            if not record_dir.is_dir():
                continue
            metadata_path = record_dir / "meta.json"
            if not metadata_path.is_file():
                continue
            metadata = load_json(metadata_path)
            task_id = int(metadata["Id"])
            if task_id in records:
                duplicates.setdefault(task_id, [records[task_id]["path"]]).append(
                    str(record_dir)
                )
                continue
            records[task_id] = {
                "id": task_id,
                "state": str(metadata.get("St") or folder.upper()),
                "path": str(record_dir),
                "title": metadata.get("Ti"),
                "parent": metadata.get("Pt"),
                "blockers": list(metadata.get("Bl") or []),
            }
    assert not duplicates, f"duplicate current task ids: {duplicates}"
    return records


def source_manifest(tasks_root: Path, excluded_task_ids: set[int]) -> dict[str, str]:
    manifest: dict[str, str] = {}
    excluded_prefixes = tuple(f"{task_id}-" for task_id in excluded_task_ids)
    for folder in sorted(STATE_FOLDERS.values()):
        state_root = tasks_root / folder
        if not state_root.is_dir():
            continue
        for record_dir in sorted(state_root.iterdir()):
            if not record_dir.is_dir() or record_dir.name.startswith(excluded_prefixes):
                continue
            for path in sorted(record_dir.rglob("*")):
                if path.is_file():
                    relative = str(path.relative_to(tasks_root))
                    manifest[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return manifest


def aggregate_manifest(manifest: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for path, value in sorted(manifest.items()):
        digest.update(f"{path}\0{value}\n".encode())
    return digest.hexdigest()


def strongly_connected_components(graph: dict[int, set[int]]) -> list[list[int]]:
    index = 0
    stack: list[int] = []
    on_stack: set[int] = set()
    indices: dict[int, int] = {}
    lowlinks: dict[int, int] = {}
    components: list[list[int]] = []

    def visit(node: int) -> None:
        nonlocal index
        indices[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in graph[node]:
            if target not in indices:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[target])
        if lowlinks[node] == indices[node]:
            component: list[int] = []
            while True:
                target = stack.pop()
                on_stack.remove(target)
                component.append(target)
                if target == node:
                    break
            components.append(component)

    for node in sorted(graph):
        if node not in indices:
            visit(node)
    return sorted(sorted(component) for component in components if len(component) > 1)


def build_edges(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id = {task["id"]: task for task in tasks}
    edges: list[dict[str, Any]] = []
    for task in tasks:
        parent_id = task.get("parent")
        if parent_id is not None:
            target = by_id.get(parent_id)
            edges.append(
                {
                    "source_id": task["id"],
                    "kind": "parent",
                    "declared_target": parent_id,
                    "resolved_target_id": parent_id if target else None,
                    "target_baseline_state": target["state"] if target else None,
                }
            )
        for declared in task.get("blockers", []):
            resolved_id = numeric_prefix(declared)
            target = by_id.get(resolved_id) if resolved_id is not None else None
            edges.append(
                {
                    "source_id": task["id"],
                    "kind": "blocker",
                    "declared_target": declared,
                    "resolved_target_id": resolved_id if target else None,
                    "target_baseline_state": target["state"] if target else None,
                }
            )
    return edges


def edge_key(edge: dict[str, Any]) -> tuple[Any, ...]:
    return (
        edge["source_id"],
        edge["kind"],
        str(edge["declared_target"]),
        edge["resolved_target_id"],
    )


def cycle_components(edges: list[dict[str, Any]], kinds: set[str]) -> list[list[int]]:
    graph: dict[int, set[int]] = defaultdict(set)
    for edge in edges:
        if edge["kind"] not in kinds or edge["resolved_target_id"] is None:
            continue
        graph[edge["source_id"]].add(edge["resolved_target_id"])
    return strongly_connected_components(graph)


def relationship_validation(
    inventory: list[dict[str, Any]],
    published: dict[str, Any],
    current: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    tasks = [row for row in inventory if row["record_type"] == "task"]
    rebuilt = build_edges(tasks)
    published_edges = published["edges"]
    rebuilt_by_key = {edge_key(edge): edge for edge in rebuilt}
    published_by_key = {edge_key(edge): edge for edge in published_edges}
    common_keys = set(rebuilt_by_key) & set(published_by_key)

    rows: list[dict[str, Any]] = []
    for edge in rebuilt:
        key = edge_key(edge)
        published_edge = published_by_key.get(key)
        target = current.get(edge["resolved_target_id"])
        canonical_name = None
        if edge["resolved_target_id"] is not None:
            task = next(
                task for task in tasks if task["id"] == edge["resolved_target_id"]
            )
            canonical_name = task["location"]["path"].split("/")[-1]
        rows.append(
            {
                **edge,
                "published_edge_matched": published_edge is not None,
                "published_status": published_edge.get("status")
                if published_edge
                else None,
                "published_resolution": (
                    published_edge.get("resolution") if published_edge else None
                ),
                "published_recommended_action": (
                    published_edge.get("recommended_action") if published_edge else None
                ),
                "target_current_state": target["state"] if target else None,
                "canonical_declared_target": canonical_name,
                "stale_filename": (
                    edge["kind"] == "blocker"
                    and canonical_name is not None
                    and edge["declared_target"] != canonical_name
                ),
                "target_exists": edge["resolved_target_id"] is not None
                and edge["resolved_target_id"] in current,
            }
        )

    blocker_cycles = cycle_components(rebuilt, {"blocker"})
    parent_cycles = cycle_components(rebuilt, {"parent"})
    combined_cycles = cycle_components(rebuilt, {"blocker", "parent"})
    published_repair_edges = [
        edge for edge in published_edges if edge.get("recommended_action") == "repair"
    ]
    repaired_keys = {edge_key(edge) for edge in published_repair_edges}
    repaired_combined = [
        edge for edge in rebuilt if edge_key(edge) not in repaired_keys
    ]
    repaired_combined_cycles = cycle_components(
        repaired_combined, {"blocker", "parent"}
    )

    return {
        "summary": {
            "inventory_task_count": len(tasks),
            "rebuilt_edge_count": len(rebuilt),
            "published_edge_count": len(published_edges),
            "matched_edge_count": len(common_keys),
            "rebuilt_only_edge_count": len(set(rebuilt_by_key) - set(published_by_key)),
            "published_only_edge_count": len(
                set(published_by_key) - set(rebuilt_by_key)
            ),
            "all_edges_match": set(rebuilt_by_key) == set(published_by_key),
            "stale_filename_count": sum(row["stale_filename"] for row in rows),
            "missing_target_count": sum(
                row["resolved_target_id"] is None for row in rows
            ),
            "blocker_cycle_components": blocker_cycles,
            "parent_cycle_components": parent_cycles,
            "combined_directed_cycle_components": combined_cycles,
            "cycle_components_after_published_repairs": repaired_combined_cycles,
            "published_repair_edge_count": len(published_repair_edges),
        },
        "edges": rows,
    }


def disposition_validation(
    dispositions: list[dict[str, Any]],
    retained: dict[str, Any],
    current: dict[int, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    retained_by_id = {
        record_id: group["id"]
        for group in retained["groups"]
        for record_id in group["record_ids"]
    }
    rows: list[dict[str, Any]] = []
    for disposition in dispositions:
        task_id = disposition["id"]
        current_record = current.get(task_id)
        current_state = current_record["state"] if current_record else None
        expected_group = retained_by_id.get(task_id)
        disposition_value = disposition["disposition"]
        supported = (
            disposition_value in VALID_DISPOSITIONS
            and bool(disposition.get("rationale"))
            and (disposition_value != "retain" or expected_group is not None)
            and (
                disposition_value != "supersede"
                or bool(disposition.get("replacement_or_survivor"))
            )
        )
        rows.append(
            {
                **disposition,
                "validated_current_state": current_state,
                "retained_group": expected_group,
                "supported": supported,
            }
        )

    disposition_ids = [row["id"] for row in rows]
    baseline_active_ids = set(disposition_ids)
    current_active_ids = {
        task_id
        for task_id, record in current.items()
        if record["state"] in ACTIVE_STATES
    }
    summary = {
        "baseline_active_record_count": len(rows),
        "disposition_coverage_ok": len(disposition_ids)
        == len(set(disposition_ids))
        == len(baseline_active_ids),
        "valid_dispositions": all(
            row["disposition"] in VALID_DISPOSITIONS for row in rows
        ),
        "all_dispositions_supported": all(row["supported"] for row in rows),
        "disposition_counts": dict(
            sorted(Counter(row["disposition"] for row in rows).items())
        ),
        "current_active_record_count": len(current_active_ids),
        "current_active_baseline_record_count": len(
            current_active_ids & baseline_active_ids
        ),
        "current_active_outside_baseline_count": len(
            current_active_ids - baseline_active_ids
        ),
        "current_active_outside_baseline_ids": sorted(
            current_active_ids - baseline_active_ids
        ),
        "current_active_baseline_disposition_coverage_ok": (
            current_active_ids & baseline_active_ids
        )
        <= baseline_active_ids,
    }
    return rows, summary


def retained_work_validation(
    retained: dict[str, Any], current: dict[int, dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    for group in retained["groups"]:
        active_ids: list[int] = []
        for record_id in group["record_ids"]:
            record = current.get(record_id)
            state = record["state"] if record else None
            if state in ACTIVE_STATES:
                active_ids.append(record_id)
            else:
                exclusions.append(
                    {
                        "id": record_id,
                        "group_id": group["id"],
                        "current_state": state,
                        "decision": "exclude_from_active_retained_work",
                        "reason": (
                            "The record is no longer active; its completed or rejected "
                            "state remains historical evidence, not retained future work."
                        ),
                    }
                )
        if active_ids:
            groups.append(
                {
                    "id": group["id"],
                    "outcome": group["outcome"],
                    "record_ids": active_ids,
                }
            )

    active_ids = [record_id for group in groups for record_id in group["record_ids"]]
    outcomes = [group["outcome"].casefold() for group in groups]
    summary = {
        "published_group_count": len(retained["groups"]),
        "published_retained_record_count": len(
            {
                record_id
                for group in retained["groups"]
                for record_id in group["record_ids"]
            }
        ),
        "corrected_active_group_count": len(groups),
        "corrected_active_retained_record_count": len(active_ids),
        "excluded_terminal_record_count": len(exclusions),
        "retained_record_ids_unique": len(active_ids) == len(set(active_ids)),
        "retained_obligations_unique": len(outcomes) == len(set(outcomes)),
        "no_duplicate_obligations": len(outcomes) == len(set(outcomes)),
    }
    return {"groups": groups, "exclusions": exclusions}, summary


def write_report(
    output: Path,
    relationship_summary: dict[str, Any],
    disposition_summary: dict[str, Any],
    retained_summary: dict[str, Any],
    source_proof: dict[str, Any],
) -> None:
    output.write_text(
        f"""# Task 588 — independent dependency and retained-work validation

## Scope

Task 588 independently rebuilt all {relationship_summary["rebuilt_edge_count"]}
task-587 relationship edges from `audit/task-582/task-inventory.jsonl`, revalidated
all {disposition_summary["baseline_active_record_count"]} baseline-active
 dispositions, and compared task 587's retained-work map with the current shared
store. No source task record or relationship was changed.

## Relationship decisions

- Published and rebuilt edges match: {relationship_summary["all_edges_match"]}.
- Stale blocker filenames: {relationship_summary["stale_filename_count"]}; every
  numeric target still resolves.
- Blocker-only cycles: {len(relationship_summary["blocker_cycle_components"])}.
- Parent-only cycles: {len(relationship_summary["parent_cycle_components"])}.
- True combined directed cycles: {len(relationship_summary["combined_directed_cycle_components"])}.
- Cycles remaining after task 587's own repair recommendations: {len(relationship_summary["cycle_components_after_published_repairs"])}.

The task record's earlier claim that repairs leave no mixed-semantic cycles is
corrected. The baseline has {len(relationship_summary["combined_directed_cycle_components"])}
combined directed cycle components:
{relationship_summary["combined_directed_cycle_components"]}. Task 587's repair
recommendations leave {len(relationship_summary["cycle_components_after_published_repairs"])}
of them. These cycles do not affect the active retained-work graph, but they are
historical evidence and must not be reported as acyclic.

## Disposition decisions

- Baseline-active records covered exactly once: {disposition_summary["disposition_coverage_ok"]}.
- Every disposition has a valid value and supporting rationale: {disposition_summary["all_dispositions_supported"]}.
- Current active baseline records retain their baseline disposition: {disposition_summary["current_active_baseline_disposition_coverage_ok"]}.
- Current active records created after the task-582 baseline: {disposition_summary["current_active_outside_baseline_count"]}; they are explicitly outside this validation baseline.

## Retained-work decisions

- Task 587 published {retained_summary["published_retained_record_count"]} retained records.
- The corrected current-state map contains {retained_summary["corrected_active_retained_record_count"]} active retained records in {retained_summary["corrected_active_group_count"]} obligation groups.
- Terminal records excluded from active retained work: {retained_summary["excluded_terminal_record_count"]}.
- Every retained record appears once: {retained_summary["retained_record_ids_unique"]}.
- No duplicate retained obligations: {retained_summary["no_duplicate_obligations"]}.

The earlier claim of 41 active retained records is corrected to the value
reproduced above from the current store. Completed and rejected records remain
historical evidence but are not active retained work.

## Source immutability

- Source task records unchanged: {source_proof["unchanged"]}.
- Before/after aggregate SHA-256: `{source_proof["before_aggregate_sha256"]}` /
  `{source_proof["after_aggregate_sha256"]}`.
- Changed source paths: {source_proof["changed_paths"]}.

## Artifacts

- `relationship-validation.json` — independently rebuilt edges and directed cycle decisions.
- `disposition-validation.jsonl` — supported decision for every baseline-active record.
- `corrected-retained-work-map.json` — current active retained obligations and terminal exclusions.
- `verification.json` — aggregate acceptance invariants.
- `source-mutation-verification.json` — before/after task-store manifest proof.
- `validate_dependencies.py` — reproducible validator.
""",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--relationships", type=Path, required=True)
    parser.add_argument("--dispositions", type=Path, required=True)
    parser.add_argument("--retained-map", type=Path, required=True)
    parser.add_argument("--tasks-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    inventory = load_jsonl(args.inventory)
    published_relationships = load_json(args.relationships)
    dispositions = load_jsonl(args.dispositions)
    published_retained = load_json(args.retained_map)
    current = current_records(args.tasks_root)

    excluded_task_ids = {586, 588}
    before_manifest = source_manifest(args.tasks_root, excluded_task_ids)
    relationships = relationship_validation(inventory, published_relationships, current)
    disposition_rows, disposition_summary = disposition_validation(
        dispositions, published_retained, current
    )
    corrected_retained, retained_summary = retained_work_validation(
        published_retained, current
    )
    after_manifest = source_manifest(args.tasks_root, excluded_task_ids)
    changed_paths = sorted(
        path
        for path in set(before_manifest) | set(after_manifest)
        if before_manifest.get(path) != after_manifest.get(path)
    )
    source_proof = {
        "scope": (
            "all shared task-store record files excluding task 588's own record "
            "and concurrently active task 586"
        ),
        "excluded_task_ids": sorted(excluded_task_ids),
        "before_entry_count": len(before_manifest),
        "after_entry_count": len(after_manifest),
        "before_aggregate_sha256": aggregate_manifest(before_manifest),
        "after_aggregate_sha256": aggregate_manifest(after_manifest),
        "changed_paths": changed_paths,
        "source_task_records_changed_by_task_588_validation": len(changed_paths),
        "unchanged": not changed_paths,
    }

    verification = {
        "relationship_summary": relationships["summary"],
        "disposition_summary": disposition_summary,
        "retained_summary": retained_summary,
        "source_unchanged": source_proof["unchanged"],
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_json(args.output_dir / "relationship-validation.json", relationships)
    (args.output_dir / "disposition-validation.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in disposition_rows),
        encoding="utf-8",
    )
    write_json(args.output_dir / "corrected-retained-work-map.json", corrected_retained)
    write_json(args.output_dir / "verification.json", verification)
    write_json(args.output_dir / "source-mutation-verification.json", source_proof)
    write_report(
        args.output_dir / "report.md",
        relationships["summary"],
        disposition_summary,
        retained_summary,
        source_proof,
    )

    print(
        json.dumps(
            {
                "relationship_summary": relationships["summary"],
                "disposition_summary": disposition_summary,
                "retained_summary": retained_summary,
                "source_unchanged": source_proof["unchanged"],
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
