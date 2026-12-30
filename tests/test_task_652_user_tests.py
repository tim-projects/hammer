"""User-level tests for `pm-inject` when a task agent is in retry/missing-window mode.

Covers the contract fixed in task 651: when a task agent has no live window,
`pm-inject` must return a structured, actionable error (missing window) and,
once the window is created/restored, deliver the prompt to the correct task,
register a PM watch on start/resume, and reuse an existing live window without
a duplicate watch. The tmux/agent layer is mocked so no live tmux session is needed.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hammer_factory import json_api
from hammer_factory.models import Host, Repo, Task


@pytest.fixture
def repo() -> Repo:
    return Repo(name="r", path=Path("/tmp/r"), tasks_dir=Path("/tmp/r/.tasks"))


@pytest.fixture
def task() -> Task:
    return Task(
        id=7, title="task seven", state="progressing", path=Path("/tmp/r/.tasks/7")
    )


@pytest.fixture
def resolved(monkeypatch, repo, task):
    monkeypatch.setattr(
        json_api,
        "_resolve_repo_spec",
        lambda _spec: (repo, Host(name="localhost")),
    )
    monkeypatch.setattr(json_api, "list_tasks", lambda _repo: {"progressing": [task]})
    return repo, task


def test_pm_inject_missing_window_returns_actionable_error(monkeypatch, resolved):
    """No live agent window -> INJECT_FAILED with an actionable message."""
    calls = []

    def inject(_repo, _task, prompt):
        calls.append((_task.id, prompt))
        return False, "no agent window for task 7"

    monkeypatch.setattr(json_api, "inject_prompt_to_agent", inject)

    result = json_api.api_pm_inject("localhost:r", 7, "start the work")

    assert result["success"] is False
    assert result["error_code"] == "INJECT_FAILED"
    assert result["data"] is None
    assert result["messages"]
    assert "no agent window" in result["messages"][0]
    assert calls == [(7, "start the work")]


def test_pm_inject_delivers_prompt_to_correct_task(monkeypatch, resolved):
    """The prompt and task are forwarded to the agent injector unchanged."""
    calls = []

    def inject(_repo, _task, prompt):
        calls.append((_task.id, _task.title, str(_task.path), prompt))
        return True, "sent"

    monkeypatch.setattr(json_api, "inject_prompt_to_agent", inject)

    result = json_api.api_pm_inject("localhost:r", 7, "continue here")

    assert result["success"] is True
    assert result["data"]["message"] == "sent"
    assert calls == [(7, "task seven", "/tmp/r/.tasks/7", "continue here")]


@pytest.mark.parametrize(
    "message",
    ["agent started with prompt", "agent resumed with prompt"],
)
def test_pm_inject_registers_pm_watch_on_start_or_resume(
    monkeypatch, resolved, message
):
    """A started or restored window registers a PM watch for the task."""
    watches = []

    monkeypatch.setattr(
        json_api,
        "inject_prompt_to_agent",
        lambda _repo, _task, _prompt: (True, message),
    )
    monkeypatch.setattr(
        json_api,
        "inject_prompt_to_pm",
        lambda _repo, _task: watches.append((_repo, _task)) or (True, "sent"),
    )

    result = json_api.api_pm_inject("localhost:r", 7, "continue here")

    assert result["success"] is True
    assert watches == [(resolved[0], resolved[1])]


def test_pm_inject_reuses_live_window_without_duplicate_watch(monkeypatch, resolved):
    """An already-live agent window is reused; no duplicate PM watch is registered."""
    watches = []

    monkeypatch.setattr(
        json_api,
        "inject_prompt_to_agent",
        lambda _repo, _task, _prompt: (True, "sent"),
    )
    monkeypatch.setattr(
        json_api,
        "inject_prompt_to_pm",
        lambda _repo, _task: watches.append((_repo, _task)) or (True, "sent"),
    )

    result = json_api.api_pm_inject("localhost:r", 7, "continue here")

    assert result["success"] is True
    assert watches == []
