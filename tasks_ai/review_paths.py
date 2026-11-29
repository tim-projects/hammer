import os

from .file_manager import FM


def numeric_task_id(task_path):
    """Return the stable numeric task id for a task record path."""
    try:
        task = FM.load(task_path)
        task_id = task.metadata.get("Id")
        if task_id is not None:
            return str(task_id)
    except (OSError, ValueError):
        pass
    return os.path.basename(task_path).split("-", 1)[0]


def review_patch_dir(cli, task_path):
    """Return the canonical review patch directory for a task."""
    task_id = numeric_task_id(task_path)
    return os.path.join(cli.tasks_path, "review", task_id, "patches")


def review_audit_path(task_path):
    """Return the canonical audit file for a task."""
    task_name = os.path.basename(task_path)
    tasks_path = os.path.dirname(os.path.dirname(task_path))
    return os.path.join(tasks_path, "review", f"{task_name}.audit")


def review_receipts_path(task_path):
    """Return the review receipt file stored with the task record."""
    return os.path.join(task_path, "reviews.json")
