from pathlib import Path

import pytest

from tasks_ai.agent_role_contract import (
    AgentRole,
    RoleContext,
    parse_agent_role,
    prompt_precedence,
    role_prompt_path,
    validate_role_identity,
)


def test_parse_agent_role_accepts_exact_contract_values():
    assert parse_agent_role("pm") is AgentRole.PM
    assert parse_agent_role("task") is AgentRole.TASK
    assert parse_agent_role("bugfix") is AgentRole.BUGFIX


@pytest.mark.parametrize("value", ["PM", "task-agent", "bug", "", " pm"])
def test_parse_agent_role_rejects_unknown_values_with_contract_error(value):
    with pytest.raises(ValueError, match=r"--agent must be one of: pm, task, bugfix"):
        parse_agent_role(value)


def test_role_prompt_discovery_prefers_explicit_directory():
    explicit = role_prompt_path(
        AgentRole.TASK,
        role_prompt_dir="/factory/prompts",
        repository_root=Path("/repo"),
    )
    fallback = role_prompt_path(
        AgentRole.TASK,
        role_prompt_dir=None,
        repository_root=Path("/repo"),
    )

    assert explicit == Path("/factory/prompts/TASK_AGENT.md")
    assert fallback == Path("/repo/prompts/TASK_AGENT.md")


def test_role_prompt_filenames_are_fixed():
    assert (
        role_prompt_path(
            AgentRole.PM, role_prompt_dir=None, repository_root=Path("/repo")
        ).name
        == "PROJECTMANAGER.md"
    )
    assert (
        role_prompt_path(
            AgentRole.BUGFIX, role_prompt_dir=None, repository_root=Path("/repo")
        ).name
        == "BUG_RESEARCHER.md"
    )


def test_prompt_precedence_covers_raw_bare_and_no_system():
    assert (
        prompt_precedence(
            RoleContext(AgentRole.TASK, raw=True, bare=True, no_system=True)
        )
        == ()
    )
    assert prompt_precedence(
        RoleContext(AgentRole.TASK, bare=True, no_system=True)
    ) == ("base", "role:task", "role_identity")
    assert prompt_precedence(RoleContext(AgentRole.TASK, no_system=True)) == (
        "base",
        "environment",
        "agents",
        "skills",
        "role:task",
        "role_identity",
    )
    assert prompt_precedence(RoleContext(AgentRole.TASK)) == (
        "base",
        "configured_append",
        "environment",
        "agents",
        "skills",
        "role:task",
        "role_identity",
    )


def test_task_role_requires_task_id_repository_and_worktree():
    with pytest.raises(ValueError, match="requires a task id"):
        validate_role_identity(
            AgentRole.TASK,
            task_id=None,
            repository_root=Path("/repo"),
            task_worktree=Path("/repo/.task-worktrees/7-PROGRESSING"),
        )
    with pytest.raises(ValueError, match="repository path"):
        validate_role_identity(
            AgentRole.TASK,
            task_id=7,
            repository_root=None,
            task_worktree=Path("/repo/.task-worktrees/7-PROGRESSING"),
        )
    with pytest.raises(ValueError, match="task worktree"):
        validate_role_identity(
            AgentRole.TASK,
            task_id=7,
            repository_root=Path("/repo"),
            task_worktree=None,
        )


def test_pm_and_bugfix_require_repository_but_not_task_id():
    validate_role_identity(
        AgentRole.PM,
        task_id=None,
        repository_root=Path("/repo"),
        task_worktree=None,
    )
    validate_role_identity(
        AgentRole.BUGFIX,
        task_id=None,
        repository_root=Path("/repo"),
        task_worktree=None,
    )
    with pytest.raises(ValueError, match="repository path"):
        validate_role_identity(
            AgentRole.BUGFIX,
            task_id=None,
            repository_root=None,
            task_worktree=None,
        )
