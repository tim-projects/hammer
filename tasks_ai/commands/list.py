import os

from ..libs.list_layout import render_table
from ..store_inventory import inventory_store


def run(cli, show_all=False):
    """Execution logic for 'tasks list'."""
    if not os.path.exists(cli.tasks_path):
        cli.next_step("INIT_REQUIRED")

    all_data = {}
    inventory = inventory_store(cli.tasks_path)
    for record in inventory.records:
        if record.folder_state == "ARCHIVED" and not show_all:
            continue
        state = record.declared_state or record.folder_state
        summary = (record.title or "No Title")[:60]
        if record.corrupt:
            summary = "CORRUPTED TASK"
        all_data.setdefault(state, []).append(
            {
                "id": record.id,
                "p": record.priority,
                "file": record.file,
                "type": record.task_type,
                "workflow": record.workflow,
                "workflow_version": record.workflow_version,
                "branch": record.branch,
                "summary": summary,
                "state": state,
            }
        )

    for tasks in all_data.values():
        tasks.sort(key=lambda x: (x["p"], x["file"]))

    if cli.as_json:
        cli.finish(all_data)
        return

    render_table(all_data)

    problem_records = [record for record in inventory.records if record.codes]
    if problem_records:
        print("\n## Problem Tasks")
        print(f"{'Task':<40} {'Issue'}")
        print("-" * 60)
        for record in problem_records:
            print(f"{record.file:<40} {', '.join(record.codes)}")
        print("\nRun './hammer tasks doctor -j' to inspect the issues.")

    cli.finish(all_data)
