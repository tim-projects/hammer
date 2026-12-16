import os
import posixpath
import subprocess
from pathlib import Path, PureWindowsPath

import tomllib
import yaml


class WhitelistConfigError(ValueError):
    """Raised when the default-branch commit whitelist is invalid."""


def load_default_branch_commit_paths(
    repo_root: str | Path, config_ref: str | None = None
) -> list[str]:
    """Load and validate exact repository-relative commit paths."""
    root = Path(repo_root).resolve()
    configured = None
    if config_ref:
        result = subprocess.run(
            ["git", "show", f"{config_ref}:pyproject.toml"],
            cwd=root,
            capture_output=True,
            check=False,
        )
        if result.returncode == 0:
            try:
                data = tomllib.loads(result.stdout.decode("utf-8"))
            except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
                raise WhitelistConfigError(
                    f"Cannot read pyproject.toml from {config_ref}: {exc}"
                ) from exc
            configured = (
                data.get("tool", {})
                .get("tasks_ai", {})
                .get("repo", {})
                .get("default_branch_commit_paths")
            )
    else:
        pyproject = root / "pyproject.toml"
        if pyproject.is_file():
            try:
                with pyproject.open("rb") as handle:
                    data = tomllib.load(handle)
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise WhitelistConfigError(f"Cannot read {pyproject}: {exc}") from exc
            configured = (
                data.get("tool", {})
                .get("tasks_ai", {})
                .get("repo", {})
                .get("default_branch_commit_paths")
            )

    if configured is None:
        configured = _load_tasks_store_config(root)
    return normalize_commit_paths(configured or [], root)


def _load_tasks_store_config(root: Path) -> list:
    """Read the shared tasks store configuration when it defines the list."""
    config_path = root / ".tasks" / "config.yaml"
    if not config_path.is_file():
        try:
            common_dir = (
                subprocess.check_output(
                    ["git", "rev-parse", "--git-common-dir"],
                    cwd=root,
                    stderr=subprocess.DEVNULL,
                )
                .decode()
                .strip()
            )
        except (OSError, subprocess.CalledProcessError):
            return []
        if not os.path.isabs(common_dir):
            common_dir = os.path.abspath(os.path.join(root, common_dir))
        config_path = Path(os.path.dirname(common_dir)) / ".tasks" / "config.yaml"
    if not config_path.is_file():
        return []

    try:
        with config_path.open(encoding="utf-8") as handle:
            config = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise WhitelistConfigError(f"Cannot read {config_path}: {exc}") from exc
    return (config.get("repo") or {}).get("default_branch_commit_paths") or []


def normalize_commit_paths(configured, repo_root: str | Path) -> list[str]:
    """Normalize exact paths and reject ambiguous or unsafe entries."""
    if not isinstance(configured, list):
        raise WhitelistConfigError(
            "repo.default_branch_commit_paths must be a list of exact paths"
        )

    root = Path(repo_root).resolve()
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in configured:
        if not isinstance(raw, str) or not raw.strip():
            raise WhitelistConfigError("Whitelist paths must be non-empty strings")
        if "\\" in raw or "\0" in raw:
            raise WhitelistConfigError(f"Invalid whitelist path: {raw!r}")
        if any(character in raw for character in "*?[]"):
            raise WhitelistConfigError(
                f"Whitelist paths must be exact, not patterns: {raw!r}"
            )

        path = posixpath.normpath(raw)
        if path in ("", ".") or path == ".." or path.startswith("../"):
            raise WhitelistConfigError(f"Invalid whitelist path: {raw!r}")
        if (
            posixpath.isabs(path)
            or Path(raw).is_absolute()
            or PureWindowsPath(raw).is_absolute()
            or PureWindowsPath(raw).drive
        ):
            raise WhitelistConfigError(f"Whitelist path must be relative: {raw!r}")

        candidate = root / path
        if candidate.exists() and candidate.is_dir():
            raise WhitelistConfigError(
                f"Whitelist path is ambiguous because it is a directory: {raw!r}"
            )
        try:
            parent = candidate.parent.resolve(strict=False)
            parent.relative_to(root)
        except ValueError as exc:
            raise WhitelistConfigError(
                f"Whitelist path escapes the repository: {raw!r}"
            ) from exc

        if path in seen:
            raise WhitelistConfigError(f"Duplicate whitelist path: {path!r}")
        seen.add(path)
        normalized.append(path)

    return normalized
