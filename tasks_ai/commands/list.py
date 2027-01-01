import os

from ..constants import STATE_FOLDERS
from ..file_manager import FM
from ..libs.list_layout import render_table
from ..utils import parse_filename, select_task_candidate
from ..workflows import WorkflowError, workflow_for_metadata


def run(cli, show_all=False):
    """Execution logic for 'tasks list'."""
    if not os.path.exists(cli.tasks_path):
        cli.next_step("INIT_REQUIRED")

    # Check if we should output JSON
    output_json = cli.as_json

    all_data = {}
    candidates_by_id = {}
    for state, folder in STATE_FOLDERS.items():
        if state == "ARCHIVED" and not show_all:
            continue
        fp = os.path.join(cli.tasks_path, folder)
        if not os.path.exists(fp):
            continue
        items = os.listdir(fp)
        for item in sorted(items):
            if item == ".gitkeep":
                continue
            path = os.path.join(fp, item)
            if not os.path.isdir(path):
                continue
            if state == "REVIEW" and item.isdigit():
                continue

            try:
                task = FM.load(path)
            except Exception:  # noqa: BLE001, S112
                continue

            task_id = task.metadata.get("Id")
            group_key = str(task_id) if task_id else f"path:{path}"
            candidates_by_id.setdefault(group_key, []).append((path, state, item, task))

    for candidates in candidates_by_id.values():
        selected = select_task_candidate(
            [(path, state) for path, state, _, _ in candidates]
        )
        if selected is None:
            continue
        path, folder_state = selected
        item = os.path.basename(path)
        task = next(
            task for candidate_path, _, _, task in candidates if candidate_path == path
        )
        state = task.metadata.get("St") or folder_state

        summary = (task.metadata.get("Ti") or "No Title")[:60]
        if task.corrupted:
            summary = "CORRUPTED TASK"

        tt, _ = parse_filename(item)
        tt = task.metadata.get("Ty") or tt
        tb = task.metadata.get("Br")
        task_id = task.metadata.get("Id")

        try:
            workflow = workflow_for_metadata(task.metadata)
            workflow_name = workflow.identity
            workflow_version = workflow.version
        except WorkflowError:
            workflow_name = None
            workflow_version = None

        all_data.setdefault(state, []).append(
            {
                "id": task_id,
                "p": task.metadata.get("Pr") or 9,
                "file": item,
                "type": tt,
                "branch": tb,
                "workflow": workflow_name,
                "workflow_version": workflow_version,
                "summary": summary,
                "state": state,
            }
        )

    for tasks in all_data.values():
        tasks.sort(key=lambda x: (x["p"], x["file"]))

    if output_json:
        cli.finish(all_data)
        return

    render_table(all_data)

    # Problem Tasks Scan
    cli.log("--- SCANNING FOR PROBLEM TASKS ---")
    candidates = []
    for state, folder in STATE_FOLDERS.items():
        fp = os.path.join(cli.tasks_path, folder)
        if not os.path.exists(fp):
            continue
        for item in os.listdir(fp):
            if item == ".gitkeep":
                continue
            path = os.path.join(fp, item)
            if not os.path.isdir(path):
                continue
            if state == "REVIEW" and item.isdigit():
                continue
            try:
                task = FM.load(path)
                if os.path.basename(os.path.dirname(path)) != STATE_FOLDERS.get(
                    task.metadata.get("St", state)
                ):
                    candidates.append({"task": item, "issue": "tampered location"})
            except Exception:  # noqa: BLE001
                candidates.append({"task": item, "issue": "corrupted metadata"})

    if candidates:
        print("\n## Problem Tasks")
        print(f"{'Task':<40} {'Issue'}")
        print("-" * 60)
        for c in candidates:
            print(f"{c['task']:<40} {c['issue']}")
        print("\nRun './hammer tasks reconcile' to fix.")

    cli.finish(all_data)
