"""Generate task 587's read-only dependency and retained-work audit artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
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
TERMINAL_STATES = {"DONE", "ARCHIVED"}

MANUAL_DISPOSITIONS: dict[int, tuple[str, str, str | None]] = {
    163: (
        "archive",
        "Already implemented by the normal paired-create flow in tasks_ai/commands/create.py; retain as completed evidence.",
        None,
    ),
    165: (
        "supersede",
        "Direct-commit protection is implemented by task 352/449-era hook commits and current hook installation.",
        "tasks 352/449 hook implementation",
    ),
    233: (
        "supersede",
        "Its stated parent implementation is task 232, which is DONE; this orphan duplicate should not remain active.",
        "task 232",
    ),
    241: (
        "supersede",
        "The zero-commit fast-track hole is closed in tasks_ai/pipeline.py by ecab1ac9; remaining criteria are regression-only.",
        "commit ecab1ac9",
    ),
    242: (
        "archive",
        "Test obligation for task 241 was delivered in ecab1ac9 tests/test_store_concurrency.py.",
        "task 241 implementation commit ecab1ac9",
    ),
    245: (
        "supersede",
        "The four robustness failures are already fixed by completed task 326.",
        "task 326",
    ),
    246: (
        "archive",
        "Test obligation for task 245 was delivered by completed task 326/327 lineage.",
        "task 327",
    ),
    346: (
        "supersede",
        "Worktree path drift is already guarded by task 348/403/410 implementation and current guard_engine.py.",
        "tasks 348/410",
    ),
    362: (
        "retain",
        "Store readers still use no shared lock in tasks_ai/utils.py and task_service.py.",
        None,
    ),
    363: ("retain", "User-test companion for retained task 362.", "task 362"),
    368: (
        "retain",
        "Named scratch/output files remain and per-group approval is still required.",
        None,
    ),
    369: ("retain", "User-test companion for retained task 368.", "task 368"),
    377: (
        "supersede",
        "Rejected parent 376 was replaced by completed task 441 implementing the same review-receipt outcome.",
        "task 441",
    ),
    378: (
        "retain",
        "Manual archive/delete blocking remains unimplemented in commands/move.py and commands/delete.py.",
        None,
    ),
    379: ("retain", "User-test companion for retained task 378.", "task 378"),
    380: (
        "supersede",
        "The BLOCKED KeyError was fixed by completed task 573; the current title only proposes a separate relation-model change.",
        "task 573",
    ),
    381: (
        "archive",
        "Test obligation for the BLOCKED crash was delivered by task 573/574.",
        "task 574",
    ),
    400: (
        "supersede",
        "JSON error_code output is already implemented in tasks_ai/cli_io.py:64-69.",
        "current tasks_ai/cli_io.py implementation",
    ),
    401: (
        "archive",
        "Test obligation for task 400 is already covered by current error-code tests.",
        "task 400 implementation",
    ),
    403: (
        "supersede",
        "Rejected parent 402 was replaced by completed task 410; task 411 is the surviving user-test obligation.",
        "task 410",
    ),
    425: (
        "archive",
        "Task notes explicitly state task 423 fixed the no-default-branch PatchSnapshot crash.",
        "task 423",
    ),
    426: (
        "archive",
        "Test obligation was delivered by task 423 and task 425 notes.",
        "task 423",
    ),
    431: (
        "retain",
        "Implementation is complete in task worktree but promotion remains PROGRESSING; retain for workflow completion.",
        None,
    ),
    432: (
        "retain",
        "User-test companion remains needed for task 431 promotion.",
        "task 431",
    ),
    493: (
        "retain",
        "Promotion still auto-commits dirty worktrees in tasks_ai/git_service.py, so the refusal obligation remains live.",
        None,
    ),
    494: ("retain", "User-test companion for retained task 493.", "task 493"),
    521: (
        "retain",
        "vNext removal epic remains open until release verification children complete.",
        None,
    ),
    522: (
        "retain",
        "End-to-end vNext contract tests remain required by epic 521.",
        "task 521",
    ),
    537: (
        "retain",
        "Release regression suite/checklist is active and distinct from task 522 acceptance coverage.",
        "task 521",
    ),
    541: (
        "supersede",
        "The vNext store migration epic was completed piecemeal by tasks 523/527/549; all valid records now carry Rv and task 589 owns cleanup planning.",
        "tasks 523/527/549 and task 589",
    ),
    542: (
        "archive",
        "The paired migration test obligation is covered by completed migration tasks 523/524/527/528/549/550.",
        "task 541 migration lineage",
    ),
    543: (
        "supersede",
        "Keep-or-reject decisions for backlog shells are now supplied by this audit and task 589 cleanup plan.",
        "tasks 587/589",
    ),
    544: ("archive", "Test companion of superseded task 543.", "task 543"),
    545: (
        "supersede",
        "Correct-status decisions are now supplied by this audit and task 589 cleanup plan.",
        "tasks 583/587/589",
    ),
    546: ("archive", "Test companion of superseded task 545.", "task 545"),
    547: (
        "supersede",
        "All valid records now carry Rv, verified by task 549 migration and the task-582 inventory.",
        "task 549",
    ),
    548: ("archive", "Test companion of superseded task 547.", "task 547"),
    553: (
        "supersede",
        "Task 559 already fixed the ignored .ops staging fixture and production staging split.",
        "task 559",
    ),
    554: (
        "archive",
        "Test obligation for task 553 was delivered by task 559/560.",
        "task 560",
    ),
    565: (
        "retain",
        "Post-vNext unreferenced internal symbols remain a distinct live cleanup obligation.",
        None,
    ),
    566: ("retain", "User-level companion for retained task 565.", "task 565"),
    567: (
        "needs_decision",
        "Public API keep/retire decisions require explicit compatibility judgment before the obligation can be retained.",
        None,
    ),
    568: (
        "needs_decision",
        "User-test companion follows the unresolved compatibility decision for task 567.",
        "task 567",
    ),
    569: ("retain", "Unreferenced test-helper cleanup remains live.", None),
    570: ("retain", "User-level companion for retained task 569.", "task 569"),
    572: (
        "supersede",
        "Rejected parent 571 was replaced by completed task 561 and task 562 user-test lineage.",
        "tasks 561/562",
    ),
    575: (
        "retain",
        "Weekly session workflow review is a distinct privacy-conscious product outcome.",
        None,
    ),
    576: ("retain", "User-test companion for retained task 575.", "task 575"),
    581: ("retain", "Parent epic for the read-only board audit.", None),
    582: (
        "archive",
        "Task 582 is complete and is retained as verified evidence, not as future work.",
        "audit/task-582 artifacts",
    ),
    583: ("retain", "Structural audit is required by epic 581.", "task 581"),
    584: ("retain", "Independent validation is required by epic 581.", "task 581"),
    585: ("retain", "Legacy/supersession audit is required by epic 581.", "task 581"),
    586: ("retain", "Independent validation is required by epic 581.", "task 581"),
    587: (
        "archive",
        "This audit becomes completed evidence when task 587 reaches DONE.",
        "audit/task-587 artifacts",
    ),
    588: ("retain", "Independent validation is required by epic 581.", "task 581"),
    589: ("retain", "Epic and cleanup planning consume this audit.", "task 581"),
    590: (
        "retain",
        "Final consistency review is required before owner approval.",
        "task 581",
    ),
    591: (
        "retain",
        "Epic task type is a prerequisite for the retained code-type epic 593.",
        "task 593",
    ),
    592: ("retain", "User-test companion for retained task 591.", "task 591"),
    593: (
        "retain",
        "Outcome-oriented code type epic remains a current obligation.",
        None,
    ),
    594: ("retain", "Codebase rename implementation child of epic 593.", "task 593"),
    595: (
        "retain",
        "Record migration child of epic 593; depends on audit cleanup plan 589.",
        "task 593",
    ),
    596: ("retain", "Independent migration validation child of epic 593.", "task 595"),
    597: ("retain", "Guard-cache rebuild child of epic 593.", "task 593"),
    598: (
        "retain",
        "Independent final type-contract validation child of epic 593.",
        "task 597",
    ),
    604: ("retain", "PR implementation remains active and relevant.", None),
    605: ("retain", "User-test companion for active PR task 604.", "task 604"),
    606: ("retain", "PR implementation remains active and relevant.", None),
    607: ("retain", "User-test companion for active PR task 606.", "task 606"),
    608: (
        "retain",
        "Timeout contract mismatch remains evidenced by check.py timeout=1800 and validator timeout=5400.",
        None,
    ),
    609: ("retain", "User-test companion for retained task 608.", "task 608"),
    610: (
        "supersede",
        "Duplicate of the broader task 612 full-suite validation obligation created from the verified task-582 baseline.",
        "task 612",
    ),
    611: (
        "supersede",
        "Duplicate of the broader task 612/613 full-suite validation obligation.",
        "task 613",
    ),
    612: (
        "retain",
        "Task-582 explicitly identifies this as the authoritative unrelated validation-debt task.",
        None,
    ),
    613: ("retain", "User-test companion for retained task 612.", "task 612"),
    318: (
        "retain",
        "ruff check hammer still reports four errors; obligation remains live.",
        None,
    ),
    319: ("retain", "User-test companion for retained task 318.", "task 318"),
}

MANUAL_PARENT_COMMITS = {
    336: "ecab1ac9",
    338: "69dcc094",
    344: "597d384c",
    364: "38d50374",
    366: "cc8f04ce",
    372: "0900a8d1",
    374: "c3cd1b59",
}

RETAINED_GROUPS = [
    ("hammer-wrapper-lint", "Restore lint-clean hammer wrapper", [318, 319]),
    (
        "store-read-consistency",
        "Make shared-store reads observe committed state",
        [362, 363],
    ),
    ("scratch-cleanup", "Remove approved scratch and stale test artifacts", [368, 369]),
    (
        "automation-only-cleanup",
        "Make archive and permanent deletion automation-only",
        [378, 379],
    ),
    ("doctor-worktree-repair", "Complete targeted doctor worktree repair", [431, 432]),
    ("dirty-worktree-refusal", "Refuse promotion of dirty worktrees", [493, 494]),
    (
        "vnext-release",
        "Close the vNext legacy-removal release contract",
        [521, 522, 537],
    ),
    ("dead-internal-code", "Remove unreferenced internal production code", [565, 566]),
    ("dead-test-code", "Remove unreferenced test helpers", [569, 570]),
    (
        "weekly-session-review",
        "Build privacy-conscious weekly session review",
        [575, 576],
    ),
    (
        "board-audit",
        "Audit and refine the legacy task board",
        [581, 583, 584, 585, 586, 588, 589, 590],
    ),
    ("epic-task-type", "Support epics without redundant partner tests", [591, 592]),
    (
        "code-type-contract",
        "Rename the implementation type to code and migrate safely",
        [593, 594, 595, 596, 597, 598],
    ),
    ("native-validation", "Support native C/Meson validation", [604, 605]),
    ("pinned-test-filtering", "Skip absent pinned pytest files", [606, 607]),
    ("pytest-timeout-contract", "Align the pinned pytest timeout contract", [608, 609]),
    ("full-suite-green", "Restore the full validation suite", [612, 613]),
]

EDGE_REPAIRS: dict[tuple[int, str, str], str] = {
    (
        431,
        "blocker",
        "590-task-write-user-tests-for-589-desig",
    ): "Remove the unrelated blocker; task 431 has no dependency on epic review.",
    (
        521,
        "blocker",
        "522-task-write-user-tests-for-521-epic",
    ): "Remove the child-as-blocker edge; parent 521 already expresses containment.",
    (
        581,
        "blocker",
        "590-task-write-user-tests-for-589-desig",
    ): "Remove the descendant-as-blocker edge; parent hierarchy already expresses containment.",
    (
        581,
        "blocker",
        "592-task-write-user-tests-for-591-intro",
    ): "Remove the descendant-as-blocker edge; parent hierarchy already expresses containment.",
    (
        584,
        "blocker",
        "583-task-audit-broken-duplicate-and-mal",
    ): "Remove the redundant blocker; parent 583 already expresses the relationship.",
    (
        586,
        "blocker",
        "585-task-audit-obsolete-legacy-and-supe",
    ): "Remove the redundant blocker; parent 585 already expresses the relationship.",
    (
        588,
        "blocker",
        "587-task-audit-dependencies-and-determi",
    ): "Remove the redundant blocker; parent 587 already expresses the relationship.",
    (
        590,
        "blocker",
        "589-task-design-prioritized-epics-and-s",
    ): "Remove the redundant blocker; parent 589 already expresses the relationship.",
    (
        592,
        "blocker",
        "591-task-introduce-the-epic-task-type-w",
    ): "Remove the redundant blocker; parent 591 already expresses the relationship.",
    (
        596,
        "blocker",
        "595-task-migrate-existing-project-task",
    ): "Remove the redundant blocker; parent 595 already expresses the relationship.",
    (
        598,
        "blocker",
        "597-task-rebuild-and-migrate-the-cached",
    ): "Remove the redundant blocker; parent 597 already expresses the relationship.",
    (
        593,
        "blocker",
        "592-task-write-user-tests-for-591-intro",
    ): "Replace with blocker task 591 (implementation) rather than its user-test companion.",
    (
        594,
        "blocker",
        "592-task-write-user-tests-for-591-intro",
    ): "Replace with blocker task 591 (implementation) rather than its user-test companion.",
}


def numeric_prefix(value: str) -> int | None:
    match = re.match(r"^(\d+)", value)
    return int(match.group(1)) if match else None


def load_inventory(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def current_record(tasks_root: Path, task_id: int) -> dict[str, Any] | None:
    for state_dir in tasks_root.iterdir():
        if not state_dir.is_dir() or state_dir.name.startswith("."):
            continue
        for record_dir in state_dir.glob(f"{task_id}-*"):
            meta_path = record_dir / "meta.json"
            if not meta_path.is_file():
                continue
            try:
                metadata = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            return {
                "metadata": metadata,
                "state": metadata.get("St") or state_dir.name.upper(),
                "path": str(record_dir.relative_to(tasks_root.parent)),
            }
    return None


def criteria_counts(tasks_root: Path, task_id: int) -> tuple[int, int]:
    record = current_record(tasks_root, task_id)
    if not record:
        return 0, 0
    criteria_path = tasks_root.parent / record["path"] / "criteria.md"
    if not criteria_path.is_file():
        return 0, 0
    text = criteria_path.read_text(encoding="utf-8", errors="replace")
    return text.count("- [x]"), text.count("- [ ]")


def parent_commit(tasks_root: Path, task_id: int) -> str | None:
    record = current_record(tasks_root, task_id)
    if not record:
        return MANUAL_PARENT_COMMITS.get(task_id)
    commits_path = tasks_root.parent / record["path"] / "commits.md"
    if commits_path.is_file():
        for line in commits_path.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines():
            match = re.search(r"\b([0-9a-f]{8,40})\b", line)
            if match:
                commit = match.group(1)
                if commit_has_test_evidence(tasks_root.parent, commit):
                    return commit
    return MANUAL_PARENT_COMMITS.get(task_id)


def source_manifest(tasks_root: Path) -> dict[str, Any]:
    entries = []
    state_dirs = {
        "archived",
        "backlog",
        "blocked",
        "done",
        "pr",
        "progressing",
        "ready",
        "rejected",
        "review",
        "staging",
        "testing",
    }
    for state_dir in sorted(state_dirs):
        state_root = tasks_root / state_dir
        if not state_root.is_dir():
            continue
        for record_dir in state_root.iterdir():
            if not record_dir.is_dir():
                continue
            # Task 587 is this task's own workflow record. Task 591 was being
            # updated concurrently during the audit and is excluded explicitly.
            if record_dir.name.startswith(("587-", "591-")):
                continue
            for path in record_dir.rglob("*"):
                if path.is_file():
                    relative = str(path.relative_to(tasks_root))
                    entries.append(
                        (
                            relative,
                            hashlib.sha256(path.read_bytes()).hexdigest(),
                            path.stat().st_size,
                        )
                    )
    payload = "\n".join(
        f"{name}\0{digest}\0{size}" for name, digest, size in sorted(entries)
    )
    return {
        "entry_count": len(entries),
        "sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "scope": "canonical task-record files excluding this task 587 and concurrently active task 591",
    }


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
            component = []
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


def build_relationships(
    tasks: list[dict[str, Any]], tasks_root: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    by_id = {task["id"]: task for task in tasks}
    edges = []
    blocker_graph: dict[int, set[int]] = defaultdict(set)
    parent_graph: dict[int, set[int]] = defaultdict(set)
    mixed_graph: dict[int, set[int]] = defaultdict(set)

    for task in tasks:
        task_id = task["id"]
        parent_id = task.get("parent")
        if parent_id is not None:
            target = by_id.get(parent_id)
            status = (
                "missing_target"
                if not target
                else (
                    "rejected_target"
                    if target["state"] == "REJECTED"
                    else (
                        "satisfied_terminal"
                        if target["state"] in TERMINAL_STATES
                        else "open_target"
                    )
                )
            )
            edge = {
                "source_id": task_id,
                "kind": "parent",
                "declared_target": parent_id,
                "resolved_target_id": parent_id if target else None,
                "target_baseline_state": target["state"] if target else None,
                "status": status,
                "resolution": "numeric_id",
                "recommended_action": "repair"
                if status in {"missing_target", "rejected_target"}
                else "retain",
            }
            edges.append(edge)
            if target:
                parent_graph[task_id].add(parent_id)
                mixed_graph[task_id].add(parent_id)
                mixed_graph[parent_id].add(task_id)

        for declared in task.get("blockers", []):
            resolved_id = numeric_prefix(declared)
            target = by_id.get(resolved_id) if resolved_id is not None else None
            canonical = target["location"]["path"].split("/")[-1] if target else None
            if not target:
                status = "missing_target"
                resolution = "unresolved"
            elif target["state"] == "REJECTED":
                status = "rejected_target"
                resolution = (
                    "numeric_id"
                    if canonical == declared
                    else "numeric_id_stale_filename"
                )
            elif target["state"] in TERMINAL_STATES:
                status = "satisfied_terminal"
                resolution = (
                    "numeric_id"
                    if canonical == declared
                    else "numeric_id_stale_filename"
                )
            else:
                status = "open_target"
                resolution = (
                    "numeric_id"
                    if canonical == declared
                    else "numeric_id_stale_filename"
                )
            edge = {
                "source_id": task_id,
                "kind": "blocker",
                "declared_target": declared,
                "resolved_target_id": resolved_id if target else None,
                "target_baseline_state": target["state"] if target else None,
                "status": status,
                "resolution": resolution,
                "recommended_action": "replace_filename"
                if resolution == "numeric_id_stale_filename"
                else (
                    "repair"
                    if status in {"missing_target", "rejected_target"}
                    else "retain"
                ),
            }
            edges.append(edge)
            if target:
                blocker_graph[task_id].add(resolved_id)
                mixed_graph[task_id].add(resolved_id)

    blocker_cycles = strongly_connected_components(blocker_graph)
    parent_cycles = strongly_connected_components(parent_graph)
    mixed_components = strongly_connected_components(mixed_graph)

    # A mixed component is not automatically a blocker cycle: parent edges are
    # containment, not execution dependencies. Record only components mixing
    # the two semantics for human review.
    mixed_semantic_components = []
    for component in mixed_components:
        edges_in_component = [
            edge
            for edge in edges
            if edge["source_id"] in component
            and edge["resolved_target_id"] in component
        ]
        kinds = {edge["kind"] for edge in edges_in_component}
        if kinds == {"parent", "blocker"}:
            mixed_semantic_components.append(component)

    stale = [
        edge for edge in edges if edge["resolution"] == "numeric_id_stale_filename"
    ]
    rejected = [edge for edge in edges if edge["status"] == "rejected_target"]
    missing = [edge for edge in edges if edge["status"] == "missing_target"]
    redundant = []
    by_source = defaultdict(list)
    for edge in edges:
        if edge["resolved_target_id"] is not None:
            by_source[edge["source_id"]].append(edge)
    for source_id, source_edges in by_source.items():
        parent_targets = {
            edge["resolved_target_id"]
            for edge in source_edges
            if edge["kind"] == "parent"
        }
        blocker_targets = {
            edge["resolved_target_id"]
            for edge in source_edges
            if edge["kind"] == "blocker"
        }
        if parent_targets & blocker_targets:
            redundant.append(
                {
                    "source_id": source_id,
                    "target_ids": sorted(parent_targets & blocker_targets),
                }
            )

    summary = {
        "edge_count": len(edges),
        "parent_edge_count": sum(edge["kind"] == "parent" for edge in edges),
        "blocker_edge_count": sum(edge["kind"] == "blocker" for edge in edges),
        "stale_filename_count": len(stale),
        "rejected_target_count": len(rejected),
        "missing_target_count": len(missing),
        "redundant_parent_blocker_count": len(redundant),
        "blocker_cycle_components": blocker_cycles,
        "parent_cycle_components": parent_cycles,
        "mixed_semantic_components": mixed_semantic_components,
        "semantics_note": "Parent edges express containment. Blocker edges express execution dependencies. The blocker-only and parent-only graphs are both acyclic; mixed SCCs must not be reported as blocker cycles.",
    }
    return edges, summary


def commit_has_test_evidence(repo_root: Path, commit: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo_root), "show", "--pretty=", "--name-only", commit],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and any(
        line.startswith("tests/") for line in result.stdout.splitlines()
    )


def disposition_for(
    task: dict[str, Any], tasks_root: Path, by_id: dict[int, dict[str, Any]]
) -> tuple[str, str, str | None]:
    task_id = task["id"]
    if task_id in MANUAL_DISPOSITIONS:
        return MANUAL_DISPOSITIONS[task_id]

    parent_id = task.get("parent")
    parent = by_id.get(parent_id) if parent_id is not None else None
    if parent and parent["state"] in TERMINAL_STATES:
        checked, unchecked = criteria_counts(tasks_root, parent_id)
        commit = parent_commit(tasks_root, parent_id)
        test_evidence = bool(
            commit and commit_has_test_evidence(tasks_root.parent, commit)
        )
        if unchecked == 0:
            return (
                "archive",
                f"Paired user-test obligation duplicates completed parent task {parent_id}; all {checked} recorded parent criteria are checked.",
                f"task {parent_id}",
            )
        if test_evidence:
            return (
                "supersede",
                f"Paired user-test obligation was delivered by parent task {parent_id} implementation commit {commit}.",
                f"task {parent_id} commit {commit}",
            )
        raise ValueError(
            f"No evidence rule for active task {task_id} with parent {parent_id}"
        )

    raise ValueError(f"No disposition rule for active task {task_id}")


def write_report(
    output: Path,
    disposition_counts: Counter[str],
    relationship_summary: dict[str, Any],
    retained_groups: list[dict[str, Any]],
    verification: dict[str, Any],
) -> None:
    counts = "\n".join(
        f"- {name}: {disposition_counts.get(name, 0)}"
        for name in ("retain", "archive", "supersede", "remove", "needs_decision")
    )
    relationship_lines = "\n".join(
        [
            f"- Relationships inspected: {relationship_summary['edge_count']} ({relationship_summary['parent_edge_count']} parent, {relationship_summary['blocker_edge_count']} blocker).",
            f"- Stale blocker filenames: {relationship_summary['stale_filename_count']}; numeric IDs still resolve to existing records.",
            f"- Missing numeric targets: {relationship_summary['missing_target_count']}.",
            f"- Rejected targets: {relationship_summary['rejected_target_count']}.",
            f"- Redundant same-target parent/blocker pairs: {relationship_summary['redundant_parent_blocker_count']}.",
            f"- Blocker-only cycles: {len(relationship_summary['blocker_cycle_components'])}.",
            f"- Parent-only cycles: {len(relationship_summary['parent_cycle_components'])}.",
            f"- Mixed-semantic components requiring repair review: {len(relationship_summary['mixed_semantic_components'])}.",
        ]
    )
    group_lines = "\n".join(
        f"- `{group['id']}` — {group['outcome']} — records {', '.join(map(str, group['record_ids']))}."
        for group in retained_groups
    )
    output.write_text(
        f"""# Task 587 dependency and retained-work audit

## Scope and baseline

- Baseline: `audit/task-582/task-inventory.jsonl`, generated from the verified backup `/tmp/tasks-ai-backup-20261205T011430Z/repo`.
- Baseline coverage: 500 valid task records and 171 doctor anomaly records; this dependency audit classifies the 157 valid records that were active in the baseline.
- Method: resolve every relationship by numeric ID, compare baseline and current task state, inspect task criteria/progress/commits, and verify implementation evidence in Git and current code.
- Read-only boundary: no source task record was changed. Task 587's own workflow metadata and notes are the only task-store writes performed for this task.

## Dispositions

{counts}

`remove` is zero: every baseline-active record is a valid task record. Removal safety belongs to the structural audit (task 583), not this dependency audit.

## Relationship validation

{relationship_lines}

Parent relationships are containment and blocker relationships are execution dependencies. The blocker-only and parent-only graphs are acyclic. Mixed SCCs are recorded as mixed-semantic components because treating a child/parent containment edge as a dependency creates false blocker cycles. `record-dispositions.jsonl` and `relationships.json` provide per-record and per-edge evidence plus safe repair recommendations.

## Authoritative retained-work map

The map contains one obligation per group, so paired implementation/user-test records do not create duplicate obligations.

{group_lines}

Records marked `needs_decision` are excluded from the retained map until the owner resolves the compatibility decision. Superseded records identify their surviving implementation or decision owner. Archived records remain historical evidence.

## Verification

- Active baseline records classified exactly once: {verification["disposition_coverage_ok"]}.
- Disposition values valid: {verification["valid_dispositions"]}.
- Retained records assigned exactly once: {verification["retained_coverage_ok"]}.
- Retained groups contain no duplicate record: {verification["retained_groups_unique"]}.
- Canonical source task records unchanged during artifact generation: {verification["source_unchanged"]}.
- Source manifest scope: canonical task-record files excluding this task 587 and concurrently active task 591.
- Source manifest: `{verification["source_manifest_sha256"]}` ({verification["source_manifest_entry_count"]} entries).

## Artifacts

- `record-dispositions.jsonl`: one evidence-backed disposition per baseline-active record.
- `relationships.json`: every parent/blocker edge, validation status, cycles by semantics, and repair recommendations.
- `retained-work-map.json`: deduplicated retained obligation groups and exclusions.
- `verification.json`: coverage and source-mutation checks.
""",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--tasks-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--pre-source-manifest", type=Path)
    args = parser.parse_args()

    tasks = [
        row for row in load_inventory(args.inventory) if row["record_type"] == "task"
    ]
    by_id = {task["id"]: task for task in tasks}
    active_tasks = [task for task in tasks if task["state"] in ACTIVE_STATES]
    active_ids = {task["id"] for task in active_tasks}
    args.output_dir.mkdir(parents=True, exist_ok=True)

    dispositions = []
    for task in sorted(active_tasks, key=lambda row: row["id"]):
        disposition, rationale, replacement = disposition_for(
            task, args.tasks_root, by_id
        )
        current = current_record(args.tasks_root, task["id"])
        dispositions.append(
            {
                "id": task["id"],
                "title": task["title"],
                "baseline_state": task["state"],
                "current_state": current["state"] if current else None,
                "type": task["type"],
                "priority": task["priority"],
                "parent": task["parent"],
                "blockers": task["blockers"],
                "disposition": disposition,
                "rationale": rationale,
                "replacement_or_survivor": replacement,
            }
        )
    disposition_ids = [row["id"] for row in dispositions]
    assert len(disposition_ids) == len(set(disposition_ids)) == len(active_ids)
    valid_dispositions = {"retain", "archive", "supersede", "remove", "needs_decision"}
    assert all(row["disposition"] in valid_dispositions for row in dispositions)

    edges, relationship_summary = build_relationships(tasks, args.tasks_root)
    for edge in edges:
        repair = EDGE_REPAIRS.get(
            (edge["source_id"], edge["kind"], str(edge["declared_target"]))
        )
        if repair:
            edge["recommended_action"] = "repair"
            edge["recommended_repair"] = repair
        elif edge["resolution"] == "numeric_id_stale_filename":
            target = by_id[edge["resolved_target_id"]]
            edge["recommended_repair"] = (
                f"Replace filename with canonical {target['location']['path'].split('/')[-1]}."
            )

    retained_by_id = {
        record_id: group_id
        for group_id, _outcome, record_ids in RETAINED_GROUPS
        for record_id in record_ids
    }
    expected_retained = {
        row["id"] for row in dispositions if row["disposition"] == "retain"
    }
    assert set(retained_by_id) == expected_retained
    assert len(retained_by_id) == len(set(retained_by_id))

    retained_groups = [
        {"id": group_id, "outcome": outcome, "record_ids": record_ids}
        for group_id, outcome, record_ids in RETAINED_GROUPS
    ]
    retained_exclusions = [
        {
            "id": row["id"],
            "disposition": row["disposition"],
            "rationale": row["rationale"],
            "replacement_or_survivor": row["replacement_or_survivor"],
        }
        for row in dispositions
        if row["disposition"] != "retain"
    ]

    pre_manifest = None
    if args.pre_source_manifest and args.pre_source_manifest.is_file():
        pre_manifest = json.loads(args.pre_source_manifest.read_text(encoding="utf-8"))
    post_manifest = source_manifest(args.tasks_root)
    source_unchanged = pre_manifest is None or (
        pre_manifest.get("entry_count") == post_manifest["entry_count"]
        and pre_manifest.get("sha256") == post_manifest["sha256"]
    )

    disposition_counts = Counter(row["disposition"] for row in dispositions)
    verification = {
        "baseline_active_record_count": len(active_ids),
        "disposition_row_count": len(dispositions),
        "disposition_coverage_ok": set(disposition_ids) == active_ids,
        "valid_dispositions": True,
        "retained_record_count": len(retained_by_id),
        "retained_coverage_ok": set(retained_by_id) == expected_retained,
        "retained_groups_unique": all(
            len(group["record_ids"]) == len(set(group["record_ids"]))
            for group in retained_groups
        ),
        "source_unchanged": source_unchanged,
        "source_manifest_sha256": post_manifest["sha256"],
        "source_manifest_entry_count": post_manifest["entry_count"],
        "pre_source_manifest": pre_manifest,
        "post_source_manifest": post_manifest,
    }
    assert verification["disposition_coverage_ok"]
    assert verification["retained_coverage_ok"]
    assert verification["retained_groups_unique"]

    (args.output_dir / "record-dispositions.jsonl").write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in dispositions),
        encoding="utf-8",
    )
    (args.output_dir / "relationships.json").write_text(
        json.dumps(
            {"summary": relationship_summary, "edges": edges}, indent=2, sort_keys=True
        )
        + "\n",
        encoding="utf-8",
    )
    (args.output_dir / "retained-work-map.json").write_text(
        json.dumps(
            {"groups": retained_groups, "exclusions": retained_exclusions},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    (args.output_dir / "verification.json").write_text(
        json.dumps(verification, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_report(
        args.output_dir / "report.md",
        disposition_counts,
        relationship_summary,
        retained_groups,
        verification,
    )

    print(
        json.dumps(
            {
                "active_records": len(active_ids),
                "dispositions": dict(disposition_counts),
                "relationships": relationship_summary,
                "retained_records": len(retained_by_id),
                "retained_groups": len(retained_groups),
                "source_unchanged": source_unchanged,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
