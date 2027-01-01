import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def format_check_results(results: list[dict]) -> str:
    """Render validation results as readable per-check sections."""
    lines = []
    for result in results:
        success = bool(result.get("success"))
        status = result.get("status") or ("pass" if success else "next_step")
        tool = result.get("tool", "validation")
        lines.append(f"CHECK {tool}: {status.upper()}")
        if success:
            continue
        lines.append(f"  exit_code: {result.get('exit_code', 'unknown')}")
        next_step = str(result.get("next_step") or "").strip()
        if next_step:
            lines.append("  next_step:")
            lines.extend(f"    {line}" for line in next_step.splitlines())
        for label in ("stdout", "stderr", "secondary_stdout", "secondary_stderr"):
            output = str(result.get(label) or "").strip()
            if output:
                lines.append(f"  {label}:")
                lines.extend(f"    {line}" for line in output.splitlines())
    return "\n".join(lines)


def format_ruff_findings(output: str) -> str:
    """Present Ruff violations as actionable findings, not Hammer errors."""
    try:
        findings = json.loads(output)
    except (json.JSONDecodeError, TypeError):
        return output
    if not isinstance(findings, list):
        return output

    lines = []
    for finding in findings:
        location = finding.get("location") or {}
        row = location.get("row", 0)
        column = location.get("column", 0)
        filename = finding.get("filename", "")
        code = finding.get("code", "")
        message = finding.get("message", "")
        lines.append(f"FINDING {code} {filename}:{row}:{column}: {message}")
    count = len(lines)
    lines.append(f"Found {count} lint finding{'s' if count != 1 else ''}.")
    return "\n".join(lines)


def get_native_command(tool) -> str | None:
    """Return an explicitly configured shell command, if any."""
    if not isinstance(tool, str) or not tool.strip().startswith("shell:"):
        return None
    return tool.strip()[len("shell:") :].strip()


class ValidationError(Exception):
    """Exception raised for validation errors."""


# The list the promotion gate runs (check.py). 'hammer check' must run the same
# one: a bare 'pytest' collects the whole tree and exceeds the standard check
# timeout, so the user-facing check could never go green.
PINNED_PYTEST_ARGS = [
    "tests/test_cli_robustness.py",
    "tests/test_repo.py",
    "tests/test_security.py",
    "tests/test_dev_mode.py",
    "tests/test_error_reporting.py",
    "tests/test_git_hook_restrictions.py",
    "tests/test_init_backup.py",
    "tests/test_pairing.py",
    # The pipeline suites exercise the move/gate hooks (and the research
    # gate) for real, so they are listed explicitly, never ignored. A suite
    # that cannot pass here gets its own fix task before check stays green.
    "tests/test_tasks.py",
    "tests/test_robustness.py",
    "tests/test_robustness_bugfix.py",
    "tests/test_all_transitions.py",
    "tests/test_artifact_healing.py",
    "tests/test_audit_verify.py",
    "tests/test_audit_verify_integration.py",
    "tests/test_cli_endpoints.py",
    "tests/test_removed_surface_user.py",
    "tests/test_canonical_resolution.py",
    "tests/test_canonical_resolution_user.py",
    "tests/test_doctor_duplicate_repair.py",
    "tests/test_task_732_user_tests.py",
    "tests/test_tasks_modular.py",
    "tests/test_fixture_git.py",
    "tests/test_repository_check_commands.py",
    "tests/test_repository_check_commands_user.py",
    "tests/test_shared_merge_worktrees.py",
]


def existing_pinned_pytest_args(project_root: str | Path) -> list[str]:
    """Return pinned pytest files from a tasks-ai checkout that still exist."""
    root = Path(project_root)
    if not (root / "tasks_ai" / "validator.py").is_file():
        return []
    found = [path for path in PINNED_PYTEST_ARGS if (root / path).is_file()]
    if not found:
        # No test files in this checkout (e.g. sandbox without tests/).
        # Pin rootdir to prevent pytest from escaping to a parent checkout.
        return ["--rootdir", str(root)]
    return found


def resolve_secondary_lint_tool(project_root: str | Path) -> str | None:
    """Resolve unref from PATH, the project venv, or a canonical uv tool."""
    cmd0 = shutil.which("unref")
    if cmd0:
        return cmd0

    venv_bin = Path(project_root) / "venv" / "bin" / "unref"
    if venv_bin.exists():
        return str(venv_bin)

    uv = shutil.which("uv")
    if not uv:
        return None
    try:
        tool_bin = subprocess.check_output(
            [uv, "tool", "dir", "--bin"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None
    uv_bin = Path(tool_bin) / "unref"
    return str(uv_bin) if uv_bin.exists() else None


class Validator:
    def __init__(self, project_root: str, dev: bool = False):
        self.project_root = Path(project_root).resolve()
        self.dev = dev
        self.config = self._load_config()

    def _load_config(self) -> dict:
        """Load configuration from .tasks/config.yaml or pyproject.toml."""
        config_path_yaml = (
            Path(os.environ.get("HAMMER_DEV_TASKS_DIR", "/tmp/.tasks")) / "config.yaml"
            if self.dev
            else (self.project_root / ".tasks" / "config.yaml")
        )
        if not config_path_yaml.exists() and not self.dev:
            # A worktree has no .tasks of its own; the store config lives in the main repo
            config_path_yaml = self._store_config_path()
        config_path_toml = self.project_root / "pyproject.toml"

        config = {}
        # Parse YAML
        if config_path_yaml.exists():
            try:
                import yaml

                with open(config_path_yaml, "r") as f:
                    config.update(yaml.safe_load(f) or {})
            except ImportError:
                pass

        # Parse TOML
        if config_path_toml.exists():
            try:
                import toml

                with open(config_path_toml, "r") as f:
                    pyproject_data = toml.load(f)
                    config_section = (
                        pyproject_data.get("tool", {})
                        .get("tasks_ai", {})
                        .get("repo", {})
                    )
                    config.update(config_section)
            except ImportError:
                pass
        return config

    def _store_config_path(self) -> Path:
        """Locate the store config from a worktree (the store is shared, in the main repo)."""
        try:
            common_dir = (
                subprocess.check_output(
                    ["git", "rev-parse", "--git-common-dir"],
                    cwd=self.project_root,
                    stderr=subprocess.DEVNULL,
                )
                .decode()
                .strip()
            )
        except Exception:  # noqa: BLE001
            return self.project_root / ".tasks" / "config.yaml"
        if not os.path.isabs(common_dir):
            common_dir = os.path.join(self.project_root, common_dir)
        return Path(os.path.dirname(common_dir)) / ".tasks" / "config.yaml"

    @staticmethod
    def _is_noop_tool(tool) -> bool:
        """A configured no-op (true, /bin/true) skips the check, so it must fail."""
        if not tool:
            return False
        # YAML parses a bare `true` into the boolean, so compare case-insensitively.
        text = str(tool).strip().lower()
        return text == "true" or os.path.basename(text) == "true"

    def _get_repository_command(self, tool_type: str) -> list[str] | None:
        """Return a repository package-script command when one matches the check."""
        package_manager = self.config.get("package_manager")
        if package_manager is None:
            package_manager = self.config.get("repo", {}).get("package_manager")
        if package_manager != "npm":
            return None

        package_json = self.project_root / "package.json"
        if not package_json.exists():
            return None

        try:
            with open(package_json, "r") as handle:
                scripts = json.load(handle).get("scripts", {})
        except (OSError, json.JSONDecodeError, AttributeError):
            return None

        script = scripts.get(tool_type)
        return ["npm", "run", tool_type] if script else None

    def _get_commands(self, fix: bool, auto_fix_ruff: bool = False) -> dict:
        """Returns the full set of supported commands."""
        return {
            "lint": {
                "ruff": [
                    "ruff",
                    "check",
                    ".",
                    "--output-format=json",
                ]
                + (["--fix"] if fix or auto_fix_ruff else []),
                "pylint": ["pylint", "."],
                "eslint": ["npx", "eslint", "."] + (["--fix"] if fix else []),
                "oxlint": ["npx", "oxlint", "."] + (["--fix"] if fix else []),
                "golangci-lint": ["golangci-lint", "run", "./..."]
                + (["--fix"] if fix else []),
                "noop": ["/bin/true"],
            },
            "test": {
                "pytest": ["pytest"] + existing_pinned_pytest_args(self.project_root),
                "go test": ["go", "test", "./..."],
                "cargo test": ["cargo", "test"],
                "npm test": ["npm", "test"],
                "noop": ["/bin/true"],
            },
            "typecheck": {
                "mypy": ["mypy", "."],
                "pyright": ["npx", "pyright"],
                "typescript": ["npx", "tsc", "--noEmit"],
                "noop": ["/bin/true"],
            },
            "format": {
                "ruff": [
                    "ruff",
                    "format",
                    "--extend-exclude",
                    "*.md",
                    ".",
                ]
                + (["--check"] if not fix else []),
                "prettier": ["npx", "prettier", "--write", "."]
                if fix
                else ["npx", "prettier", "--check", "."],
                "rustfmt": ["cargo", "fmt"] + (["--check"] if not fix else []),
                "noop": ["/bin/true"],
            },
        }

    def _secondary_lint_tool(self) -> str | None:
        tool = self.config.get("repo.lint_secondary")
        if tool is None:
            tool = self.config.get("repo", {}).get("lint_secondary")
        return tool

    def _run_secondary_lint(self, timeout: int, primary_tool: str) -> dict | None:
        tool = self._secondary_lint_tool()
        if not tool:
            return None
        if tool != "unref":
            raise ValidationError(
                f"Unsupported secondary lint tool '{tool}'. Only 'unref' is supported."
            )
        if primary_tool != "ruff":
            raise ValidationError(
                "repo.lint_secondary requires repo.lint to be set to 'ruff'."
            )

        cmd0 = resolve_secondary_lint_tool(self.project_root)
        if not cmd0:
            return {
                "success": False,
                "status": "next_step",
                "tool": "lint",
                "stdout": "Tool 'unref' not found in PATH or venv. Install it or disable repo.lint_secondary.",
                "stderr": "",
                "exit_code": 127,
            }

        run_env = os.environ.copy()
        run_env["CI"] = "true"
        try:
            result = subprocess.run(  # noqa: PLW1510
                [cmd0],
                cwd=self.project_root,
                capture_output=True,
                text=True,
                env=run_env,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise ValidationError(f"Tool 'unref' timed out after {timeout} seconds.")

        return {
            "success": result.returncode == 0,
            "status": "pass" if result.returncode == 0 else "next_step",
            "tool": "lint",
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.returncode,
        }

    def run_check(
        self,
        tool_type: str,
        fix: bool = False,
        timeout: int = 300,
        auto_fix_ruff: bool = False,
    ) -> dict:
        """Run a specific validation tool."""
        commands = self._get_commands(fix, auto_fix_ruff=auto_fix_ruff)
        tool_config_key = {
            "lint": "repo.lint",
            "test": "repo.test",
            "typecheck": "repo.type_check",
            "format": "repo.format",
        }.get(tool_type)

        # Handle both nested and flat config formats
        tool = self.config.get(tool_config_key)
        if tool is None:
            tool = self.config.get("repo", {}).get(tool_config_key.replace("repo.", ""))
        command_type = tool_type
        if tool in ("lint", "test"):
            command_type = tool
            alias = tool
            tool = self.config.get(f"repo.{alias}")
            if tool is None:
                tool = self.config.get("repo", {}).get(alias)
        if command_type == "test":
            timeout = max(timeout, 5400)

        native_command = get_native_command(tool)
        if native_command is not None and self._is_noop_tool(native_command):
            raise ValidationError(
                f"Native command for {tool_config_key} is a no-op and would skip "
                "the check."
            )

        if self._is_noop_tool(tool):
            raise ValidationError(
                f"Tool '{tool_type}' ({tool_config_key}) is configured as the no-op "
                f"'{tool}', which skips the check. Run 'tasks config detect --save' "
                f"or set a real tool: tasks config set {tool_config_key} <tool>."
            )

        if native_command is not None:
            if not native_command:
                raise ValidationError(
                    f"Native command for {tool_config_key} cannot be empty."
                )
            cmd = native_command
            use_shell = True
        else:
            # A configured tool may be a command path (e.g. /path/to/ruff), not just a name
            if tool and tool not in commands.get(command_type, {}):
                basename = os.path.basename(str(tool))
                if basename in commands.get(command_type, {}):
                    tool = basename

            # Look up the actual command list for this tool
            cmd_list = commands.get(command_type, {}).get(tool)
            if not cmd_list:
                raise ValidationError(
                    f"Tool '{tool_type}' ({tool}) not configured or not supported."
                )

            repository_command = self._get_repository_command(tool_type)
            cmd = repository_command or cmd_list.copy()

            # Path resolution
            cmd0 = shutil.which(cmd[0])
            if not cmd0:
                venv_bin = self.project_root / "venv" / "bin" / cmd[0]
                if venv_bin.exists():
                    cmd0 = str(venv_bin)

            if (
                not cmd0
                and cmd[0] == "ruff"
                and importlib.util.find_spec("ruff") is not None
            ):
                cmd = [sys.executable, "-m", "ruff", *cmd[1:]]
                cmd0 = cmd[0]

            if not cmd0:
                raise ValidationError(f"Tool '{cmd[0]}' not found in PATH or venv.")

            cmd[0] = cmd0
            use_shell = False

        # Suppress npm/npx interactive prompts and update notifiers in CI/automated contexts
        run_env = os.environ.copy()
        run_env["NPM_CONFIG_UPDATE_NOTIFIER"] = "false"
        run_env["CI"] = "true"

        try:
            result = subprocess.run(  # noqa: PLW1510
                cmd,
                cwd=self.project_root,
                capture_output=True,
                text=True,
                env=run_env,
                shell=use_shell,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise ValidationError(f"Tool '{tool}' timed out after {timeout} seconds.")

        stdout = result.stdout
        if tool_type == "lint" and tool == "ruff":
            stdout = format_ruff_findings(stdout)
        success = result.returncode == 0
        exit_code = result.returncode
        stderr = result.stderr

        secondary = (
            self._run_secondary_lint(timeout, tool) if tool_type == "lint" else None
        )
        secondary_stdout = ""
        secondary_stderr = ""
        if secondary is not None:
            secondary_stdout = secondary["stdout"]
            secondary_stderr = secondary["stderr"]
            success = success and secondary["success"]
            if not secondary["success"]:
                exit_code = secondary["exit_code"]

        return {
            "success": success,
            "status": "pass" if success else "next_step",
            "tool": tool_type,
            "stdout": stdout,
            "stderr": stderr,
            "secondary_stdout": secondary_stdout,
            "secondary_stderr": secondary_stderr,
            "exit_code": exit_code,
        }

    def run_all(self, fix: bool = False, force: bool = False) -> list[dict]:
        """Run all configured checks."""
        results = []
        for tool in ["lint", "test", "typecheck", "format"]:
            results.append(
                self.run_check(
                    tool,
                    fix,
                    timeout=5400,
                    auto_fix_ruff=tool == "lint",
                )
            )

        return results
