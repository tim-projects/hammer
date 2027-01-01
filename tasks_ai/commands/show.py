import json
import os

from ..constants import CURRENT_TASK_FILENAME, KEY_MAP, STATE_FOLDERS
from ..file_manager import FM
from ..utils import parse_filename
from ..workflows import WorkflowError, workflow_for_metadata


def _task_record(cli, path, state):
    """Metadata plus every .md file of one task directory."""
    task = FM.load(path)
    tn = os.path.basename(path)
    tt, _ = parse_filename(tn)
    tt = task.metadata.get("Ty") or tt
    br = task.metadata["Br"]
    files = {
        name: content
        for name, content in task.parts.items()
        if os.path.exists(os.path.join(path, f"{name}.md"))
    }
    raw_metadata = {str(k): v for k, v in task.metadata.items()}
    try:
        workflow = workflow_for_metadata(task.metadata)
    except WorkflowError:
        workflow = None
    metadata = {str(KEY_MAP.get(str(k), k)): v for k, v in task.metadata.items()}
    for key, value in raw_metadata.items():
        metadata.setdefault(key, value)
    return {
        "state": state,
        "file": os.path.relpath(path, cli.root),
        "name": tn,
        "type": tt,
        "workflow": workflow.identity if workflow else None,
        "workflow_version": workflow.version if workflow else None,
        "branch": br,
        "metadata": metadata,
        "raw_metadata": raw_metadata,
        "files": files,
    }


def _print_record(record, show_filenames=False):
    meta = record["metadata"]
    raw_meta = record.get("raw_metadata", meta)
    print(
        f"# TASK: {meta.get('Title', record['name'])}\n- **Id**: {meta.get('Id', '')} | **State**: {meta.get('State', record['state'])} | **Priority**: {meta.get('Priority', '')}\n- **File**: `{record['file']}`\n- **Type**: {record['type']} | **Workflow**: {record.get('workflow') or 'invalid'}@{record.get('workflow_version') or '?'} | **Branch**: `{record['branch']}`"
    )
    print("\n## Metadata")
    for key, value in raw_meta.items():
        print(f"- **{key}**: {json.dumps(value, ensure_ascii=False)}")
    for name in sorted(record["files"]):
        label = f"{name}.md" if show_filenames else name
        print(f"\n## {label}\n{record['files'][name].strip()}")


def run_all(cli):
    """Execution logic for 'tasks show --all': every task's .md files and metadata."""
    if not os.path.exists(cli.tasks_path):
        cli.next_step("INIT_REQUIRED")

    records = []
    for state, folder in STATE_FOLDERS.items():
        fp = os.path.join(cli.tasks_path, folder)
        if not os.path.isdir(fp):
            continue
        for item in sorted(os.listdir(fp)):
            path = os.path.join(fp, item)
            if item == ".gitkeep" or not os.path.isdir(path):
                continue
            try:
                records.append(_task_record(cli, path, state))
            except Exception:  # noqa: BLE001, S112
                continue

    if not cli.as_json:
        for record in records:
            _print_record(record)
            print()
    cli.finish(records)


def run_task_all(cli, filename):
    """Execution logic for 'tasks show <id> --all': all .md files and metadata of one task."""
    filepath, _ = cli.find_task(filename)
    if not filepath:
        cli.error(
            "TASK_NOT_FOUND",
            filename=filename,
        )
    filepath_str = str(filepath)
    state = next(
        (
            s
            for s, folder in STATE_FOLDERS.items()
            if os.path.basename(os.path.dirname(filepath_str)) == folder
        ),
        None,
    )
    record = _task_record(cli, filepath_str, state)
    if not cli.as_json:
        _print_record(record)
    cli.finish(record)


def run(cli, filename, section=None, show_all=False):
    """Execution logic for 'tasks show'."""
    if show_all:
        return run_task_all(cli, filename) if filename else run_all(cli)
    filepath, _ = cli.find_task(filename)
    if not filepath:
        cli.error(
            "TASK_NOT_FOUND",
            filename=filename,
        )
    filepath_str = str(filepath)
    task = FM.load(filepath_str)
    state = next(
        (
            s
            for s, folder in STATE_FOLDERS.items()
            if os.path.basename(os.path.dirname(filepath_str)) == folder
        ),
        "",
    )
    data = _task_record(cli, filepath_str, state)
    data["state"] = task.metadata.get("St") or state
    data["log_file"] = os.path.relpath(
        os.path.join(filepath_str, "activity.log"), cli.root
    )
    dp = os.path.join(filepath_str, CURRENT_TASK_FILENAME)
    if os.path.exists(dp):
        d = FM.load(dp)
        data["dump"] = {
            "file": os.path.relpath(dp, cli.root),
            "content": d.parts.get("content", "").strip(),
        }
    section_map = {
        "story": ("Story", task.parts.get("story", "No story")),
        "tech": ("Technical", task.parts.get("tech", "No technical details")),
        "criteria": ("Criteria", task.parts.get("criteria", "No criteria")),
        "plan": ("Plan", task.parts.get("plan", "No plan")),
        "repro": ("Reproduction", task.parts.get("repro", "No reproduction steps")),
        "notes": ("Notes", task.parts.get("notes", "No notes")),
        "progress": (
            "Active Progress",
            data.get("dump", {}).get("content", "No active progress"),
        ),
    }
    if not cli.as_json:
        if section:
            if section in section_map:
                title, content = section_map[section]
                print(f"## {title}\n{content}")
            else:
                cli.error("UNKNOWN_SECTION", section=section)
        else:
            _print_record(data, show_filenames=True)
    cli.finish(data)
