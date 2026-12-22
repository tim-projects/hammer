"""Optional task lifecycle status publication for hammer-agent /watch."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

WATCHED_STATES = frozenset(
    {
        "BACKLOG",
        "READY",
        "PROGRESSING",
        "TESTING",
        "REVIEW",
        "STAGING",
        "PR",
        "PROVISIONING",
        "DONE",
    }
)

# hammer-agent watches its own status names, not task lifecycle names. These
# distinct values preserve a notification for every forward lifecycle step.
WATCH_STATUS = {
    "BACKLOG": "starting",
    "READY": "connecting",
    "PROGRESSING": "working",
    "TESTING": "running",
    "REVIEW": "thinking",
    "STAGING": "processing",
    "PR": "waiting",
    "PROVISIONING": "composing",
    "DONE": "stopped",
}


def hammer_agent_available() -> bool:
    """Return whether an optional hammer-agent executable is installed."""
    return bool(shutil.which("hammer-agent") or shutil.which("hammer-agent-dev"))


def snapshot_root(repo_root: str) -> Path | None:
    """Return the runtime directory used by hammer-agent for this repository."""
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        return None
    repo = Path(repo_root).resolve()
    common_dir = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--path-format=absolute",
            "--git-common-dir",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if not common_dir:
        repo_hash = hashlib.sha256(str(repo).encode()).hexdigest()[:16]
        return Path(base) / f"{repo.name}-{repo_hash}"
    common_path = Path(common_dir)
    repo_name = (
        common_path.parent.name if common_path.name == ".git" else common_path.name
    )
    repo_hash = hashlib.sha256(common_dir.encode()).hexdigest()[:16]
    return Path(base) / f"{repo_name}-{repo_hash}"


def publish_task_status(
    repo_root: str,
    task_id: int,
    status: str,
    *,
    now: int | None = None,
) -> Path | None:
    """Publish one minimal lifecycle snapshot, returning its path.

    Task ID zero is reserved for the PM agent and is owned by hammer-agent.
    """
    if task_id <= 0 or status not in WATCHED_STATES:
        return None

    root = snapshot_root(repo_root)
    if root is None:
        return None
    status_dir = root / "status"
    status_dir.mkdir(parents=True, exist_ok=True)
    destination = status_dir / f"task-{task_id}.json"
    status_name = WATCH_STATUS[status]
    payload = {
        "schema_version": 1,
        "task_id": task_id,
        "pid": os.getpid(),
        "status": status_name,
        "details": status,
        "duration_ms": 0,
        "updated_at": int(time.time() if now is None else now),
    }

    descriptor, temporary = tempfile.mkstemp(
        prefix=f".task-{task_id}.", suffix=".tmp", dir=status_dir
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return destination


def notify_task_transition(cli, task, _current_state: str, new_status: str) -> None:
    """Publish a successful lifecycle transition without blocking the move."""
    if not hammer_agent_available():
        return
    task_id = task.metadata.get("Id")
    try:
        task_id = int(task_id)
    except (TypeError, ValueError):
        return
    try:
        publish_task_status(
            cli.context.main_repo_root,
            task_id,
            new_status,
        )
    except OSError:
        # Monitoring is optional and must never prevent a pipeline transition.
        return
