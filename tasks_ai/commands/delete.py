import os
import secrets

from ..file_manager import FM


def run(cli, filename, confirm=None):
    """Execution logic for 'tasks delete'."""
    filepath, _current_state = cli.find_task(filename)
    if not filepath:
        cli.error("TASK_NOT_FOUND", filename=filename)

    if confirm:
        cli.error(
            "MANUAL_DELETE_FORBIDDEN",
            task_id=filename,
        )

    if not cli._validate_path(filepath):
        cli.error("INVALID_TASK_PATH", filepath=filepath)

    filepath_str = str(filepath)
    task = FM.load(filepath_str)
    fname = os.path.basename(filepath_str)
    task_id = fname.rsplit(".", 1)[0]

    delete_code = secrets.token_hex(8)
    task.metadata["DeleteCode"] = delete_code
    cli._atomic_write(filepath_str, task)

    cli._move_logic(task_id, "REJECTED", force=True)

    cli.finish(
        {
            "id": task.metadata.get("Id"),
            "task_id": task_id,
            "title": task.metadata.get("Ti", ""),
            "state": "REJECTED",
            "delete_code": delete_code,
        }
    )
