import os
from datetime import datetime, timedelta

import pytest

from tasks_ai import cli as cli_module
from tasks_ai.cli import TasksCLI
from tasks_ai.commands import delete as delete_command
from tasks_ai.commands import move as move_command
from tasks_ai.file_manager import FM


class FakeCLI:
    def __init__(self, path, state):
        self.path = str(path)
        self.state = state
        self.messages = []
        self.finished = []
        self.moves = []
        self.git = self

    def find_task(self, _filename):
        return self.path, self.state

    def error(self, code, **kwargs):
        raise RuntimeError(f"{code}:{kwargs}")

    def log(self, message):
        self.messages.append(message)

    def finish(self, data):
        self.finished.append(data)

    def get_next_logical_state(self, _state):
        return "ARCHIVED"

    def _validate_path(self, _path):
        return True

    def _move_logic(self, filename, state, **kwargs):
        self.moves.append((filename, state, kwargs))

    def _atomic_write(self, path, task):
        FM.dump(task, str(path))


def make_record(tmp_path, state):
    path = tmp_path / state
    path.mkdir()
    task = FM.load(path)
    task.metadata = {"Id": 378, "Ti": "Automation cleanup task", "Ty": "task"}
    FM.dump(task, str(path))
    return path


def test_manual_archive_is_refused_before_any_transition(tmp_path):
    path = make_record(tmp_path, "READY")
    cli = FakeCLI(path, "READY")

    with pytest.raises(RuntimeError, match="MANUAL_ARCHIVE_FORBIDDEN"):
        move_command.run(cli, "378", "READY,ARCHIVED")

    assert cli.moves == []
    assert cli.state == "READY"


def test_done_without_target_reports_automatic_grace_and_does_not_move(tmp_path):
    path = make_record(tmp_path, "DONE")
    cli = FakeCLI(path, "DONE")

    move_command.run(cli, "378")

    assert cli.moves == []
    assert any("Automatic archiving" in message for message in cli.messages)


def test_delete_first_step_rejects_but_confirmation_never_deletes(tmp_path):
    path = make_record(tmp_path, "READY")
    cli = FakeCLI(path, "READY")

    delete_command.run(cli, "378")
    assert cli.moves == [("READY", "REJECTED", {"force": True})]
    assert cli.finished[-1]["state"] == "REJECTED"

    with pytest.raises(RuntimeError, match="MANUAL_DELETE_FORBIDDEN"):
        delete_command.run(cli, "378", confirm="anything")

    assert len(cli.moves) == 1
    assert os.path.exists(path)


def test_sweep_deletes_only_aged_archived_and_rejected_records(tmp_path, monkeypatch):
    old = (datetime.now() - timedelta(days=8)).isoformat(sep=" ", timespec="seconds")  # noqa: DTZ005
    current = datetime.now().isoformat(sep=" ", timespec="seconds")  # noqa: DTZ005
    archived = tmp_path / "archived" / "old-task"
    rejected = tmp_path / "rejected" / "old-task"
    fresh = tmp_path / "archived" / "fresh-task"
    for path in (archived, rejected, fresh):
        path.mkdir(parents=True)
    (archived / "activity.log").write_text(f"[{old}] DONE->ARCHIVED\n")
    (rejected / "activity.log").write_text(f"[{old}] PROGRESSING->REJECTED\n")
    (fresh / "activity.log").write_text(f"[{current}] DONE->ARCHIVED\n")

    committed = []
    monkeypatch.setattr(
        cli_module,
        "commit_task_paths",
        lambda _cli, path, message: committed.append((path, message)),
    )
    cli = FakeCLI(tmp_path, "DONE")
    cli.tasks_path = str(tmp_path)
    cli.log = cli.messages.append
    cli._transition_datetime = TasksCLI._transition_datetime

    TasksCLI._auto_delete_expired_records(cli)

    assert not archived.exists()
    assert not rejected.exists()
    assert fresh.exists()
    assert len(committed) == 2
    assert all(message.startswith("Del ") for _path, message in committed)


def test_grace_period_is_one_shared_constant():
    from tasks_ai.constants import AUTO_CLEANUP_GRACE_PERIOD_SECONDS

    assert AUTO_CLEANUP_GRACE_PERIOD_SECONDS == 7 * 24 * 60 * 60
