"""Executable prototype of the confirmed hammer-agent --agent role contract.

This module validates and shapes the role-selection contract only. Prompt
loading and model-session assembly remain implementation work for task 657.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class AgentRole(str, Enum):
    PM = "pm"
    TASK = "task"
    BUGFIX = "bugfix"


ROLE_PROMPT_FILES = {
    AgentRole.PM: "PROJECTMANAGER.md",
    AgentRole.TASK: "TASK_AGENT.md",
    AgentRole.BUGFIX: "BUG_RESEARCHER.md",
}


@dataclass(frozen=True)
class RoleContext:
    role: AgentRole
    raw: bool = False
    bare: bool = False
    no_system: bool = False


def parse_agent_role(value: str) -> AgentRole:
    """Parse the exact role values accepted by hammer-agent --agent."""
    try:
        return AgentRole(value)
    except ValueError as error:
        accepted = ", ".join(role.value for role in AgentRole)
        raise ValueError(
            f"--agent must be one of: {accepted} (got {value!r})"
        ) from error


def role_prompt_path(
    role: AgentRole,
    *,
    role_prompt_dir: str | None,
    repository_root: Path,
) -> Path:
    """Resolve the role prompt using the confirmed discovery order."""
    filename = ROLE_PROMPT_FILES[role]
    if role_prompt_dir:
        return Path(role_prompt_dir) / filename
    return repository_root / "prompts" / filename


def prompt_precedence(context: RoleContext) -> tuple[str, ...]:
    """Return model-facing prompt sections in their final assembly order."""
    if context.raw:
        return ()

    sections = ["base"]
    if not context.no_system:
        sections.append("configured_append")
    if not context.bare:
        sections.extend(("environment", "agents", "skills"))
    sections.extend((f"role:{context.role.value}", "role_identity"))
    return tuple(sections)


def validate_role_identity(
    role: AgentRole,
    *,
    task_id: int | None,
    repository_root: Path | None,
    task_worktree: Path | None,
) -> None:
    """Validate identity required before a role can start a model turn."""
    if role is AgentRole.TASK:
        if task_id is None or task_id <= 0:
            raise ValueError("--agent task requires a task id (use --task-id=N)")
        if repository_root is None:
            raise ValueError("--agent task requires a resolvable repository path")
        if task_worktree is None:
            raise ValueError("--agent task requires a resolvable task worktree")
    elif role is AgentRole.PM and repository_root is None:
        raise ValueError("--agent pm requires a resolvable repository path")
    elif role is AgentRole.BUGFIX and repository_root is None:
        raise ValueError("--agent bugfix requires a resolvable repository path")
