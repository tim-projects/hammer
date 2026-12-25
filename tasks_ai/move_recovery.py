import json
import os
import shutil

from .constants import STATE_FOLDERS
from .file_manager import FM
from .utils import commit_task_paths, store_is_git, store_lock

TRANSACTION_VERSION = 1
TRANSACTIONS_DIR = os.path.join(".ops", "transactions")


def _transaction_paths(tasks_path, task_name, source_state, target_state):
    if source_state not in STATE_FOLDERS or target_state not in STATE_FOLDERS:
        raise ValueError("invalid move transaction state")
    if not task_name or os.path.basename(task_name) != task_name:
        raise ValueError("invalid move transaction task name")
    source = os.path.join(tasks_path, STATE_FOLDERS[source_state], task_name)
    destination = os.path.join(tasks_path, STATE_FOLDERS[target_state], task_name)
    staging = os.path.join(tasks_path, ".ops", "staging", task_name)
    transaction_dir = os.path.join(tasks_path, TRANSACTIONS_DIR)
    publish = os.path.join(transaction_dir, f"{task_name}.publish")
    backup = os.path.join(transaction_dir, f"{task_name}.backup")
    marker = os.path.join(transaction_dir, f"{task_name}.json")
    return source, destination, staging, publish, backup, marker


def _fsync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sync_directory(path):
    """Make a directory entry change durable before continuing."""
    _fsync_directory(path)


def _write_marker(marker_path, payload):
    os.makedirs(os.path.dirname(marker_path), exist_ok=True)
    temporary = f"{marker_path}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, marker_path)
    _fsync_directory(os.path.dirname(marker_path))


def _read_marker(marker_path):
    try:
        with open(marker_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("version") != TRANSACTION_VERSION:
        return None
    if payload.get("phase") not in {"prepared", "publishing", "published"}:
        return None
    if payload.get("task_name") != os.path.basename(marker_path)[:-5]:
        return None
    return payload


def _remove_path(path):
    if os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.exists(path):
        os.remove(path)


def _remove_marker(marker_path):
    _remove_path(marker_path)
    _fsync_directory(os.path.dirname(marker_path))


def start_move_transaction(cli, task_name, source_state, target_state, original_state):
    source, destination, staging, publish, backup, marker = _transaction_paths(
        cli.tasks_path, task_name, source_state, target_state
    )
    payload = {
        "version": TRANSACTION_VERSION,
        "task_name": task_name,
        "source_state": source_state,
        "original_state": original_state,
        "target_state": target_state,
        "destination_preexisting": os.path.exists(destination),
        "phase": "prepared",
    }
    _write_marker(marker, payload)
    return {
        "source": source,
        "destination": destination,
        "staging": staging,
        "publish": publish,
        "backup": backup,
        "marker": marker,
    }


def update_move_transaction(cli, transaction, phase):
    marker_path = transaction["marker"]
    payload = _read_marker(marker_path)
    if payload is None:
        raise RuntimeError(f"move transaction marker is invalid: {marker_path}")
    payload["phase"] = phase
    _write_marker(marker_path, payload)


def complete_move_transaction(cli, transaction):
    _remove_path(transaction["backup"])
    _remove_marker(transaction["marker"])


def abort_move_transaction(cli, transaction):
    payload = _read_marker(transaction["marker"])
    if payload is None:
        return
    if payload.get("phase") == "published":
        if os.path.exists(transaction["source"]):
            _remove_path(transaction["source"])
            _fsync_directory(os.path.dirname(transaction["source"]))
        _remove_path(transaction["backup"])
        return
    if os.path.exists(transaction["backup"]):
        if os.path.exists(transaction["destination"]):
            _remove_path(transaction["destination"])
        os.rename(transaction["backup"], transaction["destination"])
    elif os.path.exists(transaction["destination"]) and not payload.get(
        "destination_preexisting"
    ):
        _remove_path(transaction["destination"])
    _remove_path(transaction["publish"])
    _remove_marker(transaction["marker"])


def _restore_source_state(source, source_state):
    if not os.path.isdir(source):
        return
    task = FM.load(source)
    if source_state is None:
        task.metadata.pop("St", None)
    else:
        task.metadata["St"] = source_state
    FM.dump(task, source)


def _recover_marker(cli, marker_path, commit=True):
    payload = _read_marker(marker_path)
    if payload is None:
        raise RuntimeError(f"move transaction marker is invalid: {marker_path}")
    task_name = payload["task_name"]
    source_state = payload["source_state"]
    original_state = payload.get("original_state", source_state)
    target_state = payload["target_state"]
    source, destination, staging, publish, backup, marker = _transaction_paths(
        cli.tasks_path, task_name, source_state, target_state
    )
    phase = payload["phase"]
    destination_preexisting = bool(payload.get("destination_preexisting"))
    destination_exists = os.path.exists(destination)
    publish_exists = os.path.exists(publish)
    backup_exists = os.path.exists(backup)

    published = phase == "published" or (
        phase == "publishing"
        and destination_exists
        and not publish_exists
        and (not destination_preexisting or backup_exists)
    )
    if published:
        task = FM.load(destination)
        if task.metadata.get("St") != target_state:
            published = False

    changed = False
    if published:
        changed = True
        if os.path.exists(source):
            _remove_path(source)
            _fsync_directory(os.path.dirname(source))
            changed = True
        if backup_exists:
            _remove_path(backup)
            changed = True
    else:
        if backup_exists:
            if destination_exists:
                _remove_path(destination)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            os.rename(backup, destination)
            changed = True
        elif destination_exists and phase == "publishing" and not publish_exists:
            if not destination_preexisting:
                _remove_path(destination)
                changed = True
        if publish_exists:
            _remove_path(publish)
            changed = True
        if os.path.exists(staging):
            _remove_path(staging)
            changed = True
        if os.path.isdir(source):
            _restore_source_state(source, original_state)
            changed = True

    if commit and changed and store_is_git(cli):
        commit_task_paths(
            cli,
            destination,
            f"Recover move {task_name} -> {target_state}",
            source,
        )
    _remove_marker(marker)
    return published


def recover_move_transactions(cli):
    transactions_path = os.path.join(cli.tasks_path, TRANSACTIONS_DIR)
    if not os.path.isdir(transactions_path):
        return []
    recovered = []
    with store_lock(cli):
        for name in sorted(os.listdir(transactions_path)):
            if not name.endswith(".json"):
                continue
            marker_path = os.path.join(transactions_path, name)
            published = _recover_marker(cli, marker_path)
            recovered.append((name, published))
    return recovered
