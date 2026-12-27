import os
import shutil
import subprocess
import sys
import tempfile

import pytest

from tasks_ai.cli import TasksCLI


@pytest.fixture
def setup_tasks():
    # Setup a temp environment
    # Use private attribute for test detection
    if not hasattr(sys, "_called_from_test"):
        sys._called_from_test = True  # type: ignore[attr-defined]
    test_dir = tempfile.mkdtemp()
    repo_dir = os.path.join(test_dir, "repo")
    os.makedirs(repo_dir)

    # Init git
    subprocess.run(["git", "init"], cwd=repo_dir, capture_output=True)  # noqa: PLW1510
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir)  # noqa: PLW1510
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_dir)  # noqa: PLW1510

    # Move to repo_dir
    old_cwd = os.getcwd()
    os.chdir(repo_dir)

    cli = TasksCLI()
    cli.init()

    yield cli

    # Cleanup
    os.chdir(old_cwd)
    shutil.rmtree(test_dir)
    del sys._called_from_test  # type: ignore[attr-defined]


def test_create_and_modify(setup_tasks):
    cli = setup_tasks
    cli.create(
        "Valid Task Title",
        story="As a user I want to create a task.",
        tech="Python and Markdown.",
        criteria="Task is created successfully.",
        plan="1. Call create\n2. Verify file",
    )
    task_id = "1"
    filepath, state = cli.find_task(task_id)
    assert state == "BACKLOG"
    assert filepath is not None

    cli.modify(task_id, title="Updated Valid Task Title")
    filepath, _ = cli.find_task(task_id)
    assert filepath is not None


def test_move_and_delete(setup_tasks):
    cli = setup_tasks
    cli.create(
        "Move Test Task Name Here",
        story="As a user I want to move tasks between states.",
        tech="Python and Git for state management.",
        criteria="State changes correctly and task moves as expected.",
        plan="1. Move to READY\n2. Verify state\n3. Complete workflow",
    )
    task_id = "1"

    # We need to add repro for issues or make it a regular task
    # It's a regular task by default.
    # But it needs fields to leave BACKLOG.
    cli.modify(
        task_id,
        story="As a user I want to move tasks between states.",
        tech="Python and Git for state management.",
        criteria="State changes correctly and task moves as expected.",
        plan="1. Move to READY\n2. Verify state\n3. Complete workflow",
    )

    # Move through states
    cli.modify(
        task_id,
        research="Read the task move path and state transition implementation.",
    )
    cli.move(task_id, "READY")
    _, state = cli.find_task(task_id)
    assert state == "READY"

    # Test delete confirmation
    from tasks_ai.file_manager import FM

    # First call marks for deletion - task moves to REJECTED
    try:
        cli.delete(task_id)
    except SystemExit:
        pass

    # Find the task now in REJECTED folder
    path, _ = cli.find_task(task_id)
    task = FM.load(path)
    assert "DeleteCode" in task.metadata

    code = task.metadata["DeleteCode"]

    # Permanent deletion is blocked by task 378: confirmation raises
    # MANUAL_DELETE_FORBIDDEN and the record is NOT removed.
    with pytest.raises(SystemExit):
        cli.delete(task_id, confirm=code)

    path, _ = cli.find_task(task_id)
    assert path is not None


def test_link_tasks(setup_tasks):
    cli = setup_tasks
    cli.create(
        "Task A Title Long Enough",
        story="As a user I want to link tasks together.",
        tech="Python and Git for managing task links.",
        criteria="Linking works correctly between tasks.",
        plan="1. Create two tasks\n2. Link them together\n3. Verify link exists",
    )
    cli.create(
        "Task B Title Long Enough",
        story="As a user I want to link tasks together for dependencies.",
        tech="Python and Git for managing task links.",
        criteria="Linking works correctly between tasks.",
        plan="1. Create two tasks\n2. Link them together\n3. Verify link exists",
    )
    # Linking 1 to 2
    cli.link("1", "2")

    from tasks_ai.file_manager import FM

    path, _ = cli.find_task("1")
    task = FM.load(path)
    # TasksCLI.link adds the branch name or Id to 'Bl' list
    assert any("2" in b for b in task.metadata.get("Bl", []))


def test_restore_and_undo(setup_tasks):
    cli = setup_tasks
    # Create task
    cli.create(
        "Task to Undo/Restore",
        story="As a user I want a story that is long enough.",
        tech="Technical details that are long enough.",
        criteria="Acceptance criteria that are long enough.",
        plan="1. Implementation plan that is long enough.",
    )
    task_id = "1"

    # Modify it
    cli.modify(task_id, title="Modified Title")

    # Perform Undo
    try:
        cli.undo(task_id)
    except SystemExit:
        pass

    # Verify rollback
    path, _ = cli.find_task(task_id)
    from tasks_ai.file_manager import FM

    task = FM.load(path)
    assert task.metadata.get("Ti") == "Task to Undo/Restore"


def test_find_task_resolves_truncated_blocker_dir_name(setup_tasks):
    """find_task resolves a blocker whose stored name is a truncated copy of
    the on-disk dir name (filename-length truncation at link/move time).

    Regression for task 9005: a blocker string like
    '524-task-write-user-tests-for-523-defin' no longer exactly matches its
    dir '524-task-write-user-tests-for-523-vnext', so the old exact-name
    lookup returned (None, None) and the blocker was treated as incomplete.
    The leading numeric id prefix '<bid>-' must still resolve it.
    """
    cli = setup_tasks

    cli.create(
        "A blocker task with a very long title that exceeds the slug cap",
        story="As a user I want a blocker task.",
        tech="Python implementation details here.",
        criteria="Task is created.",
        plan="1. Create the task",
    )
    blocker_path, state = cli.find_task("1")
    assert state == "BACKLOG"
    blocker_dir = os.path.basename(blocker_path)
    assert blocker_dir.startswith("1-")

    # Stored blocker string is a truncated prefix of the on-disk dir name.
    truncated = blocker_dir[:-6]
    assert truncated != blocker_dir

    path, state = cli.find_task(truncated)
    assert path == blocker_path
    assert state == "BACKLOG"


def test_find_task_fails_closed_on_ambiguous_numeric_prefix(setup_tasks):
    """find_task returns (None, None) when several dirs share the blocker's
    numeric prefix, rather than resolving the wrong blocker."""
    cli = setup_tasks

    cli.create(
        "Blocker alpha task",
        story="As a user I want a blocker task.",
        tech="Python implementation details here.",
        criteria="Task is created.",
        plan="1. Create the task",
    )
    # Plant a second dir with the same leading numeric id as blocker id "1".
    state_dir = os.path.join(cli.tasks_path, "backlog")
    os.makedirs(os.path.join(state_dir, "1-ambiguous-twin"), exist_ok=True)

    path, state = cli.find_task("1-anything-at-all")
    assert path is None
    assert state is None
