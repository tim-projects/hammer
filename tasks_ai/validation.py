import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .validator import format_ruff_findings

if TYPE_CHECKING:
    from .cli_engine import TasksCLI


class Validation:
    def __init__(self, cli: "TasksCLI"):
        self.cli = cli

    def detect_tools(self) -> dict[str, str]:
        """Detect project type and suggest/create config."""
        detected = {}
        # Ensure we use the actual repo root
        root = self.cli.context.repo_root or self.cli.root

        if os.path.exists(os.path.join(root, "package.json")):
            detected["package_manager"] = "npm"
            if os.path.exists(os.path.join(root, "yarn.lock")):
                detected["package_manager"] = "yarn"
            elif os.path.exists(os.path.join(root, "pnpm-lock.yaml")):
                detected["package_manager"] = "pnpm"

        if os.path.exists(os.path.join(root, "pyproject.toml")) or os.path.exists(
            os.path.join(root, "requirements.txt")
        ):
            detected["package_manager"] = "pip"
        elif os.path.exists(os.path.join(root, "Pipfile")):
            detected["package_manager"] = "pipenv"

        if os.path.exists(os.path.join(root, "go.mod")):
            detected["language"] = "go"
        if os.path.exists(os.path.join(root, "Cargo.toml")):
            detected["language"] = "rust"

        lint_files = {
            "ruff.toml": "ruff",
            "pyproject.toml": "ruff",
            ".eslintrc.js": "eslint",
            ".eslintrc.json": "eslint",
            "eslint.config.js": "eslint",
            "oxlint.config.js": "oxlint",
            "oxlint.config.mjs": "oxlint",
            ".oxlintrc.json": "oxlint",
            "tsconfig.json": "typescript",
            ".golangci.yml": "golangci-lint",
            "pylintrc": "pylint",
        }
        for file, tool in lint_files.items():
            if os.path.exists(os.path.join(root, file)):
                detected["lint"] = tool
                break

        type_check_files = {
            "mypy.ini": "mypy",
            "pyrightconfig.json": "pyright",
            "tsconfig.json": "typescript",
        }
        for file, tool in type_check_files.items():
            if os.path.exists(os.path.join(root, file)):
                detected["type_check"] = tool
                break

        if os.path.exists(os.path.join(root, "pytest.ini")) or os.path.exists(
            os.path.join(root, "pyproject.toml")
        ):
            detected["test"] = "pytest"

        format_files = {
            "ruff.toml": "ruff",
            ".prettierrc": "prettier",
        }
        for file, tool in format_files.items():
            if os.path.exists(os.path.join(root, file)):
                detected["format"] = tool
                break

        return detected

    def validate_path(self, path: str) -> bool:
        """Ensure path is safe and within repo or a temporary testing directory."""
        abs_path = os.path.abspath(path)
        is_dev = self.cli.dev
        is_testing = os.environ.get("TASKS_TESTING") == "1"
        starts_tmp = path.startswith("/tmp")

        if is_dev or is_testing or starts_tmp:
            return True

        # Allow paths within the repo
        # A task worktree's repo_root is the worktree itself, but task metadata
        # (.tasks/) always lives in the main repo, so allow that root too.
        allowed_roots = [self.cli.root, self.cli.context.main_repo_root]
        if any(abs_path.startswith(os.path.abspath(root)) for root in allowed_roots):
            return True

        self.cli.error("PATH_OUTSIDE_REPOSITORY", path=path)
        return False

    def run_tool(
        self,
        tool_name: str | None = None,
        fix: bool = False,
        cwd: str | None = None,
        script_path: str | None = None,
    ):
        """Run configured tools (lint, test, typecheck, format)."""
        # Resolve project root independently of CWD using the same logic as repo_script
        install_dir = Path(__file__).resolve().parent.parent
        check_py = Path(script_path) if script_path else install_dir / "check.py"

        if not check_py.exists():
            # Downstream repos (e.g. hammer-factory) don't ship check.py in their
            # root, so fall back to the tasks-ai installation's check.py. This
            # keeps the PROVISIONING -> DONE gate running validation against the
            # repo's configured tools even when check.py is absent locally.
            check_py = install_dir / "check.py"
            if not check_py.exists():
                self.cli.error("CHECK_TOOL_MISSING")
                return

        cmd = [sys.executable, str(check_py), tool_name or "all"]
        if fix:
            cmd.append("--fix")
        if self.cli.as_json:
            cmd.append("--json")
        if self.cli.dev:
            cmd.append("--dev")

        # repo_root is still needed for execution context
        repo_root = cwd or self.cli.context.repo_root or os.getcwd()
        capture = True
        run_env = os.environ.copy()
        if self.cli.dev:
            # Dev-only: pointing HAMMER_DEV_TASKS_DIR at a non-dev store path
            # makes every nested command treat that store as the dev store, and
            # a dev 'init --force' then wipes and re-clones it.
            run_env["HAMMER_DEV_TASKS_DIR"] = (
                self.cli.context.tasks_path or "/tmp/.tasks"
            )
        result = subprocess.run(  # noqa: PLW1510
            cmd, cwd=repo_root, capture_output=capture, text=True, env=run_env
        )

        if self.cli.as_json:
            try:
                # Handle potential JSON Lines (multiple JSON objects)
                lines = [
                    json.loads(line)
                    for line in result.stdout.strip().splitlines()
                    if line.strip()
                ]
                if len(lines) == 1:
                    data = lines[0]
                else:
                    # Aggregate results
                    data = {
                        "success": all(line.get("success", False) for line in lines),
                        "results": lines,
                    }

                if result.returncode == 0:
                    return data
                else:
                    failed_line = next(
                        (line for line in lines if not line.get("success", True)),
                        {},
                    )
                    tool = str(failed_line.get("tool") or "validation")
                    stdout = str(failed_line.get("stdout") or "").strip()
                    stderr = str(failed_line.get("stderr") or "").strip()
                    details = str(failed_line.get("error") or "").strip()
                    if not details:
                        details = "\n".join(part for part in (stdout, stderr) if part)
                    secondary = str(
                        failed_line.get("secondary_stdout")
                        or failed_line.get("secondary_stderr")
                        or ""
                    ).strip()
                    if details:
                        details = str(details).strip()
                        if tool == "lint":
                            details = format_ruff_findings(details)
                        if secondary:
                            details = f"{details}\nunref:\n{secondary}"
                        exit_code = failed_line.get("exit_code", "unknown")
                        error_msg = (
                            f"NEXT STEP: Fix {tool} validation failures "
                            f"(exit code {exit_code}): {details}"
                        )
                    elif secondary:
                        error_msg = f"NEXT STEP: Fix {tool} validation failures: unref:\n{secondary}"
                    else:
                        exit_code = failed_line.get("exit_code", "unknown")
                        error_msg = f"NEXT STEP: Fix {tool} validation failure (exit code {exit_code})"
                    self.cli.next_step(
                        "VALIDATION_FAILED",
                        msg=error_msg,
                        tool=tool,
                    )
            except json.JSONDecodeError:
                self.cli.next_step(
                    "VALIDATION_FAILED",
                    msg=f"NEXT STEP: Fix invalid validation output: {result.stdout}",
                    tool="validation",
                )
        else:
            if result.stdout:
                print(result.stdout, file=sys.stderr)
            if result.stderr:
                print(result.stderr, file=sys.stderr)

            if result.returncode != 0:
                self.cli.next_step(
                    "VALIDATION_FAILED",
                    msg=f"NEXT STEP: Fix validation failure: {result.stderr or result.stdout}",
                    tool="validation",
                )
        return result
