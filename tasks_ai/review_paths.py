import os

from .file_manager import FM
from .utils import require_task_metadata


def numeric_task_id(task_path):
    """Return the stable numeric task id from canonical task metadata."""
    return str(require_task_metadata(FM.load(task_path), "Id"))


def review_patch_dir(cli, task_path):
    """Return the canonical review patch directory for a task."""
    task_id = numeric_task_id(task_path)
    return os.path.join(cli.tasks_path, "review", task_id, "patches")


def approval_patch_dir(cli, task_path):
    """Return the canonical PR approval patch directory for a task."""
    task_id = numeric_task_id(task_path)
    return os.path.join(cli.tasks_path, "review", task_id, "approval-patches")


def review_audit_path(cli, task_path):
    """Return the canonical audit file for a task."""
    task_id = numeric_task_id(task_path)
    return os.path.join(cli.tasks_path, "review", f"{task_id}.audit")


def review_diff_path(cli, task_path):
    """Return the canonical aggregate review diff path for a task."""
    task_id = numeric_task_id(task_path)
    return os.path.join(cli.tasks_path, "review", f"{task_id}.patch")


def review_receipts_path(task_path):
    """Return the review receipt file stored with the task record."""
    return os.path.join(task_path, "reviews.json")
