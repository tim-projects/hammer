import os
import re
from datetime import datetime, timezone

from ..constants import STATE_FOLDERS
from ..store_inventory import inventory_store

ACTIVE_STATES = frozenset(
    {
        "READY",
        "PROGRESSING",
        "TESTING",
        "REVIEW",
        "STAGING",
        "PR",
        "PROVISIONING",
    }
)
COMPLETED_BLOCKER_STATES = frozenset({"DONE", "ARCHIVED"})
CRITERIA_PATTERN = re.compile(r"^\s*-\s+\[([ xX])\]\s+", re.MULTILINE)


def _criteria_progress(path):
    criteria_path = os.path.join(path, "criteria.md")
    if not os.path.isfile(criteria_path):
        return {"completed": 0, "total": 0}
    try:
        with open(criteria_path, encoding="utf-8") as handle:
            content = handle.read()
    except OSError:
        return {"completed": 0, "total": 0}
    matches = CRITERIA_PATTERN.findall(content)
    return {
        "completed": sum(mark.lower() == "x" for mark in matches),
        "total": len(matches),
    }


def _worktree_paths(cli):
    result = cli.git.run(
        ["worktree", "list", "--porcelain"], cwd=cli.context.main_repo_root
    )
    if result.returncode != 0:
        return {}
    paths = {}
    current = {}
    for line in result.stdout.splitlines():
        if not line:
            if current.get("branch"):
                match = re.match(r"^(\d+)-", current["branch"])
                if match:
                    paths[int(match.group(1))] = current["path"]
            current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            current["path"] = value
        elif key == "branch":
            current["branch"] = value.removeprefix("refs/heads/")
    if current.get("branch"):
        match = re.match(r"^(\d+)-", current["branch"])
        if match:
            paths[int(match.group(1))] = current["path"]
    return paths


def _blocker_facts(record, by_id, by_name):
    blockers = []
    blocker_states = []
    for reference in record.blocker_refs:
        blocker = None
        if isinstance(reference, int):
            blocker = by_id.get(reference)
        elif isinstance(reference, str):
            if reference.isdigit():
                blocker = by_id.get(int(reference))
            if blocker is None:
                blocker = by_name.get(reference)
        blocker_id = blocker.id if blocker else None
        state = blocker.declared_state or blocker.folder_state if blocker else "UNKNOWN"
        blockers.append(blocker_id)
        blocker_states.append({"id": blocker_id, "state": state})
    return blockers, blocker_states


def _next_action(record, criteria, blockers_satisfied, has_issues):
    if has_issues:
        return "Repair the local task record with tasks doctor -j."
    if not blockers_satisfied:
        return "Resolve the blocking task dependencies before continuing."
    if record.folder_state == "READY":
        return "Move the task to PROGRESSING and begin implementation."
    if record.folder_state == "PROGRESSING":
        if criteria["total"] and criteria["completed"] < criteria["total"]:
            return "Complete the remaining acceptance criteria, then run tests."
        return "Run validation, then move the task to TESTING."
    if record.folder_state == "TESTING":
        return "Review the validation results, then move the task to REVIEW."
    if record.folder_state == "REVIEW":
        return "Review the task patches and complete the regression check."
    if record.folder_state in {"STAGING", "PR", "PROVISIONING"}:
        return "Complete the remaining pipeline promotion gates."
    if record.folder_state == "BLOCKED":
        return "Resolve the blockers, then move the task back into the pipeline."
    return "Move the task into the active pipeline."


def run(cli, show_all=False):
    """Execution logic for the read-only 'tasks status' report."""
    if not os.path.exists(cli.tasks_path):
        cli.next_step("INIT_REQUIRED")

    inventory = inventory_store(cli.tasks_path)
    records = inventory.records
    by_id = {record.id: record for record in records if record.id is not None}
    by_name = {record.file: record for record in records}

    counts = {}
    for record in records:
        counts[record.folder_state] = counts.get(record.folder_state, 0) + 1

    actionable = [
        record
        for record in records
        if record.folder_state in ACTIVE_STATES or record.codes
    ]
    selected = records if show_all else actionable
    selected.sort(key=lambda record: (record.id is None, record.id or 0, record.file))

    worktree_paths = _worktree_paths(cli)
    rows = []
    blocked_ids = []
    for record in selected:
        criteria = _criteria_progress(record.path)
        blockers, blocker_states = _blocker_facts(record, by_id, by_name)
        blockers_satisfied = all(
            state["state"] in COMPLETED_BLOCKER_STATES for state in blocker_states
        )
        if blockers and not blockers_satisfied:
            blocked_ids.append(record.id)
        has_issues = bool(record.codes)
        rows.append(
            {
                "id": record.id,
                "title": record.title,
                "type": record.task_type,
                "workflow": record.workflow,
                "workflow_version": record.workflow_version,
                "state": record.declared_state or record.folder_state,
                "folder_state": record.folder_state,
                "state_matches": (
                    record.declared_state is None
                    or record.declared_state == record.folder_state
                ),
                "priority": record.priority,
                "branch": record.branch,
                "path": f".tasks/{STATE_FOLDERS[record.folder_state]}/{record.file}",
                "parent": record.parent,
                "blocked_by": blockers,
                "blocker_states": blocker_states,
                "blockers_satisfied": blockers_satisfied,
                "criteria": criteria,
                "gates": {
                    "tests_passed": bool(record.metadata.get("Tp")),
                    "regression_check": record.metadata.get("Rc") == "PASSED",
                    "reviewed": bool(record.metadata.get("Reviewed")),
                    "approved": record.metadata.get("Ap") == "APPROVED",
                },
                "worktree_path": worktree_paths.get(record.id),
                "next_action": _next_action(
                    record, criteria, blockers_satisfied, has_issues
                ),
                "integrity": {
                    "status": "issue" if has_issues else "ok",
                    "codes": record.codes,
                },
            }
        )

    active_ids = [
        record.id
        for record in records
        if record.id is not None and record.folder_state in ACTIVE_STATES
    ]
    issue_ids = [
        record.id for record in records if record.id is not None and record.codes
    ]
    data = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": "all" if show_all else "actionable",
        "summary": {
            "task_count": len(records),
            "counts_by_state": counts,
            "active_task_ids": active_ids,
            "blocked_task_ids": blocked_ids,
            "issue_task_ids": issue_ids,
        },
        "tasks": rows,
        "issues": inventory.issues,
    }
    cli.finish(data)
