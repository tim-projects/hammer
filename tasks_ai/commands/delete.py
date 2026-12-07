import os
import secrets
import shutil

from ..constants import STATE_FOLDERS
from ..file_manager import FM
from ..utils import commit_task_paths, parse_filename


def run(cli, filename, confirm=None):
    """Execution logic for 'tasks delete'."""
    filepath, current_state = cli.find_task(filename)
    if not filepath:
        cli.error("TASK_NOT_FOUND", filename=filename)

    if not cli._validate_path(filepath):
        cli.error("INVALID_TASK_PATH", filepath=filepath)

    filepath_str = str(filepath)
    task = FM.load(filepath_str)
    fname = os.path.basename(filepath_str)
    task_id = fname.rsplit(".", 1)[0]
    tt, _ = parse_filename(fname)
    tt = task.metadata.get("Ty") or tt

    # Move to REJECTED if no confirm code
    if not confirm:
        delete_code = secrets.token_hex(8)
        task.metadata["DeleteCode"] = delete_code
        cli._atomic_write(filepath_str, task)
        cli._move_logic(task_id, "REJECTED", force=True)

        new_filepath = os.path.join(cli.tasks_path, STATE_FOLDERS["REJECTED"], fname)
        cli._append_log(new_filepath, "Del")

        cli.finish(
            {
                "id": task.metadata.get("Id"),
                "task_id": task_id,
                "title": task.metadata.get("Ti", ""),
                "state": "REJECTED",
                "delete_code": delete_code,
            }
        )

    # Permanent deletion
    if current_state != "REJECTED":
        cli.next_step(
            "STATE_REQUIRED",
            task_id=filename,
            required_state="REJECTED",
            current_state=current_state,
        )

    try:
        cli._append_log(filepath_str, "Del")
        if os.path.isdir(filepath_str):
            shutil.rmtree(filepath_str)
        else:
            os.remove(filepath_str)

        # The record is already deleted on disk; commit records the deletion of
        # this task's paths alone, not the whole shared store.
        commit_task_paths(cli, filepath_str, f"Del {task_id}")

        cli.log(
            f"Deleted: [{task.metadata.get('Id', '')}] {tt} | {task.metadata.get('Ti', '')}"
        )
    except Exception as e:  # noqa: BLE001
        cli.error("INTERNAL_ERROR", detail=str(e))

    cli.finish(
        {
            "id": task.metadata.get("Id"),
            "task_id": task_id,
            "title": task.metadata.get("Ti", ""),
            "state": "DELETED",
        }
    )
