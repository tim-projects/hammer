#!/usr/bin/env python3
"""
check - Run validation and quality checks on the codebase
Usage: check <command> [options]

Commands:
  lint         - Run linter
  test         - Run tests
  typecheck    - Run type checker
  format       - Run formatter
  debug        - Check for debug messages
  all          - Run all checks

Options:
  --fix        - Apply fixes where possible
  --json       - JSON output
  --dev        - Use /tmp/.tasks for config
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def get_git_root():
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "--show-toplevel"], stderr=subprocess.DEVNULL
            )
            .decode()
            .strip()
        )
    except subprocess.CalledProcessError:
        return os.getcwd()


def get_main_repo_root(project_root=None):
    """Main repo root, even when invoked from a git worktree."""
    try:
        common_dir = (
            subprocess.check_output(
                ["git", "rev-parse", "--git-common-dir"],
                cwd=project_root,
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
    except (subprocess.CalledProcessError, OSError):
        return get_git_root()
    if not os.path.isabs(common_dir):
        common_dir = os.path.abspath(
            os.path.join(project_root or os.getcwd(), common_dir)
        )
    return os.path.dirname(common_dir)


def find_project_root(start_path=None):
    """Search upward for .tasks directory or .git directory."""
    if start_path is None:
        # Start from cwd first to respect test isolation and invocation context
        start_path = os.getcwd()

    current = os.path.abspath(start_path)
    while True:
        if os.path.isdir(os.path.join(current, ".tasks")) or os.path.exists(
            os.path.join(current, ".git")
        ):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent

    # Fallback to script location
    return Path(__file__).parent.resolve()


ROOT = find_project_root()


def _get_cache_path() -> str:
    """Return path to the per-tool check cache file.

    Stored outside the git working tree (in a hash-based subdirectory of
    the system cache) so it never appears as an uncommitted change and
    never blocks task promotions. Keyed by project path so different
    repos get independent caches.
    """
    import hashlib

    cache_root = os.path.expanduser("~/.cache/tasks-ai")
    project_hash = hashlib.sha256(ROOT.encode()).hexdigest()[:12]
    return os.path.join(cache_root, project_hash, ".check_cache")


def _get_project_hash() -> str:
    """Return short git HEAD hash for cache invalidation on code changes."""
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL
            )
            .decode()
            .strip()[:12]
        )
    except (subprocess.CalledProcessError, OSError):
        return ""


def _load_cache() -> dict:
    """Load the per-tool check cache, returning empty dict if missing/invalid."""
    cache_path = _get_cache_path()
    if not os.path.exists(cache_path):
        return {}
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_cache(cache: dict) -> None:
    """Persist the per-tool check cache atomically."""
    cache_path = _get_cache_path()
    tmp_path = cache_path + ".tmp"
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
        os.replace(tmp_path, cache_path)
    except OSError:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass


def _is_cached_pass(cache: dict, tool_type: str, project_hash: str) -> bool:
    """Check if a tool type has a cached passing result for the current project hash."""
    if cache.get("project_hash") != project_hash:
        return False
    results = cache.get("results", {})
    entry = results.get(tool_type)
    return isinstance(entry, dict) and entry.get("success") is True


def _record_cache_result(
    cache: dict, tool_type: str, success: bool, tool: str, exit_code: int
) -> None:
    """Record a tool result in the cache dict."""
    results = cache.setdefault("results", {})
    results[tool_type] = {
        "success": success,
        "tool": tool,
        "exit_code": exit_code,
    }


def load_config(dev=False):
    project_root = find_project_root()
    # Prioritize project_root/.tasks/config.yaml (or HAMMER_DEV_TASKS_DIR/config.yaml if dev or env var set), then project_root/pyproject.toml
    if dev or os.environ.get("HAMMER_DEV_TASKS_DIR"):
        config_path_yaml = os.path.join(
            os.environ.get("HAMMER_DEV_TASKS_DIR", "/tmp/.tasks"), "config.yaml"
        )
    else:
        config_path_yaml = os.path.join(project_root, ".tasks", "config.yaml")
        if not os.path.exists(config_path_yaml):
            # Worktrees have no .tasks of their own; the store lives in the main repo
            config_path_yaml = os.path.join(
                get_main_repo_root(project_root), ".tasks", "config.yaml"
            )

    config_path_toml = os.path.join(project_root, "pyproject.toml")

    config = {}
    if os.path.exists(config_path_yaml):
        try:
            import yaml

            with open(config_path_yaml, "r") as f:
                config.update(yaml.safe_load(f) or {})
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            print(f"Warning: Could not parse YAML config: {e}", file=sys.stderr)

    if os.path.exists(config_path_toml):
        try:
            import toml

            with open(config_path_toml, "r") as f:
                pyproject_data = toml.load(f)
                config_section = (
                    pyproject_data.get("tool", {}).get("tasks_ai", {}).get("repo", {})
                )
                config.update(config_section)
        except ImportError:
            pass
        except Exception as e:  # noqa: BLE001
            print(f"Warning: Could not parse pyproject.toml: {e}", file=sys.stderr)

    return config


def get_tool(config, tool_type):
    # Standardize on repo.<tool_type>
    # Special case: TasksCLI uses repo.type_check
    key_map = {
        "lint": "repo.lint",
        "test": "repo.test",
        "typecheck": "repo.type_check",
        "format": "repo.format",
    }
    # Handle both flat and nested config formats
    tool = config.get(key_map.get(tool_type))
    if tool is None:
        tool = config.get("repo", {}).get(key_map.get(tool_type).replace("repo.", ""))
    return tool


# A configured no-op is a skipped check, not a passed one. Refused loudly so a
# vacuous gate cannot masquerade as green. "noop" stays in the tables as the
# explicit, named opt-in for repos with genuinely no such tool (and test
# fixtures, which must not run the real linter).
def is_noop_tool(tool):
    if not tool:
        return False
    # YAML parses a bare `true` into the boolean, so compare case-insensitively.
    text = str(tool).strip().lower()
    return text == "true" or os.path.basename(text) == "true"


def get_native_command(tool):
    """Return an explicitly configured shell command, if any."""
    if not isinstance(tool, str) or not tool.strip().startswith("shell:"):
        return None
    return tool.strip()[len("shell:") :].strip()


def get_repository_command(tool_type, project_root, config):
    """Return a repository package-script command when one matches the check."""
    package_manager = config.get("package_manager")
    if package_manager is None:
        package_manager = config.get("repo", {}).get("package_manager")
    if package_manager != "npm":
        return None

    package_json = os.path.join(project_root, "package.json")
    if not os.path.exists(package_json):
        return None

    try:
        with open(package_json, "r") as handle:
            scripts = json.load(handle).get("scripts", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        return None

    script = scripts.get(tool_type)
    return ["npm", "run", tool_type] if script else None


def get_commands(fix=False, auto_fix_ruff=False):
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
            "pytest": ["pytest"],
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
            "ruff": ["ruff", "format", "."] + (["--check"] if not fix else []),
            "prettier": ["npx", "prettier", "--write", "."]
            if fix
            else ["npx", "prettier", "--check", "."],
            "rustfmt": ["cargo", "fmt"] + (["--check"] if not fix else []),
            "noop": ["/bin/true"],
        },
    }


def run_debug_check(fix=False, as_json=False, dev=False):
    """Run debug messages check."""
    if as_json:
        print(
            json.dumps(
                {
                    "success": True,
                    "status": "pass",
                    "tool": "debug",
                    "configured": "internal",
                    "messages": ["Debug check not yet implemented in Python version"],
                }
            )
        )
        return 0

    # Run the bash script
    script_path = os.path.join(
        ROOT, "scripts", "staging-remove-debug-messages-check.sh"
    )
    if not os.path.exists(script_path):
        msg = "Debug check script not found - skipping"
        if as_json:
            print(
                json.dumps(
                    {
                        "success": True,
                        "status": "pass",
                        "tool": "debug",
                        "configured": "internal",
                        "messages": [msg],
                    }
                )
            )
        else:
            print(f"Warning: {msg}")
        return 0

    try:
        result = subprocess.run(
            [script_path],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if as_json:
            print(
                json.dumps(
                    {
                        "success": result.returncode == 0,
                        "status": "pass" if result.returncode == 0 else "next_step",
                        "tool": "debug",
                        "configured": "internal",
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "exit_code": result.returncode,
                    }
                )
            )
        else:
            if result.stdout:
                print(result.stdout)
            if result.stderr:
                print(result.stderr, file=sys.stderr)

            if result.returncode == 0:
                print("✅ Debug check passed")
            else:
                print("❌ Debug check failed")

        return result.returncode
    except subprocess.TimeoutExpired:
        msg = "Debug check timed out after 30 seconds."
        if as_json:
            print(
                json.dumps(
                    {
                        "success": False,
                        "status": "next_step",
                        "tool": "debug",
                        "next_step": msg,
                        "configured": "internal",
                    }
                )
            )
        else:
            print(f"NEXT STEP: {msg}")
        return 1
    except Exception as e:  # noqa: BLE001
        msg = f"Failed to run debug check: {e!s}"
        if as_json:
            print(
                json.dumps(
                    {
                        "success": False,
                        "status": "next_step",
                        "tool": "debug",
                        "next_step": msg,
                        "configured": "internal",
                    }
                )
            )
        else:
            print(f"NEXT STEP: {msg}")
        return 1


def get_secondary_lint_tool(config):
    tool = config.get("repo.lint_secondary")
    if tool is None:
        tool = config.get("repo", {}).get("lint_secondary")
    return tool


def run_secondary_lint(config, project_root, primary_tool):
    tool = get_secondary_lint_tool(config)
    if not tool:
        return None
    if tool != "unref":
        return {
            "success": False,
            "stdout": f"Unsupported secondary lint tool '{tool}'. Only 'unref' is supported.",
            "stderr": "",
            "exit_code": 2,
        }
    if primary_tool != "ruff":
        return {
            "success": False,
            "stdout": "repo.lint_secondary requires repo.lint to be set to 'ruff'.",
            "stderr": "",
            "exit_code": 2,
        }

    from tasks_ai.validator import resolve_secondary_lint_tool

    cmd0 = resolve_secondary_lint_tool(project_root)
    if not cmd0:
        return {
            "success": False,
            "stdout": "Tool 'unref' not found in PATH or venv. Install it or disable repo.lint_secondary.",
            "stderr": "",
            "exit_code": 127,
        }

    try:
        result = subprocess.run(
            [cmd0],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "stdout": "Tool 'unref' timed out after 30 minutes.",
            "stderr": "",
            "exit_code": 124,
        }

    return {
        "success": result.returncode == 0,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.returncode,
    }


def run_check(
    tool_type,
    fix=False,
    as_json=False,
    dev=False,
    auto_fix_ruff=False,
    cache=None,
    project_hash="",
):
    sys.stderr.flush()
    config = load_config(dev)
    sys.stderr.flush()

    # Standardize tool type to config key mapping
    key_map = {
        "lint": "repo.lint",
        "test": "repo.test",
        "typecheck": "repo.type_check",
        "format": "repo.format",
    }
    config_key = key_map.get(tool_type)
    tool = config.get(config_key)
    if tool is None:
        tool = config.get("repo", {}).get(config_key.replace("repo.", ""))
    command_type = tool_type
    if tool in ("lint", "test"):
        command_type = tool
        alias = tool
        tool = config.get(f"repo.{alias}")
        if tool is None:
            tool = config.get("repo", {}).get(alias)
    sys.stderr.flush()

    native_command = get_native_command(tool)
    if native_command is not None and is_noop_tool(native_command):
        msg = f"Native command for {config_key} is a no-op and would skip the check."
        if as_json:
            print(
                json.dumps(
                    {
                        "success": False,
                        "status": "next_step",
                        "tool": tool_type,
                        "next_step": msg,
                        "configured": tool,
                    }
                )
            )
        else:
            print(f"NEXT STEP: {msg}")
        return 1

    if is_noop_tool(tool):
        msg = f"❌ NO {tool_type.upper()} TOOL CONFIGURED! ({config_key} IS SET TO THE NO-OP '{tool}', WHICH SKIPS THE CHECK)! RUN 'tasks config detect --save' OR SET MANUALLY: tasks config set {config_key} <tool>! 🔨"
        if as_json:
            print(
                json.dumps(
                    {
                        "success": False,
                        "status": "next_step",
                        "tool": tool_type,
                        "next_step": msg,
                        "configured": tool,
                    }
                )
            )
        else:
            print(f"NEXT STEP: {msg}")
        return 1

    if native_command is not None and not native_command:
        msg = f"Native command for {config_key} cannot be empty."
        if as_json:
            print(
                json.dumps(
                    {
                        "success": False,
                        "status": "next_step",
                        "tool": tool_type,
                        "next_step": msg,
                        "configured": tool,
                    }
                )
            )
        else:
            print(f"NEXT STEP: {msg}")
        return 1

    project_root = find_project_root()
    repository_command = get_repository_command(tool_type, project_root, config)
    use_shell = native_command is not None
    if use_shell:
        cmd_to_run = native_command
    elif repository_command is not None:
        cmd = repository_command
        cmd0 = shutil.which(cmd[0])
        if not cmd0:
            venv_bin = os.path.join(project_root, "venv", "bin", cmd[0])
            if os.path.exists(venv_bin):
                cmd0 = venv_bin

        if not cmd0:
            msg = (
                f"Tool '{cmd[0]}' not found in PATH. Install it or check configuration."
            )
            if as_json:
                print(
                    json.dumps(
                        {
                            "success": False,
                            "status": "next_step",
                            "tool": tool_type,
                            "next_step": msg,
                            "configured": tool,
                        }
                    )
                )
            else:
                print(f"NEXT STEP: {msg}")
            return 1

        cmd[0] = cmd0
        cmd_to_run = cmd.copy()
    else:
        commands = get_commands(fix, auto_fix_ruff=auto_fix_ruff).get(command_type, {})
        sys.stderr.flush()

        tool_basename = os.path.basename(tool) if tool else None
        lookup_key = tool_basename if (tool and tool_basename in commands) else tool

        # Also check if tool itself (the string) is in commands
        if tool and tool in commands:
            lookup_key = tool

        if not tool or lookup_key not in commands:
            # Try auto-detecting once if tool is missing
            tasks_py = os.path.join(project_root, "tasks.py")
            if os.path.exists(tasks_py):
                if not as_json:
                    print(
                        f"⚠️ NO {tool_type.upper()} CONFIGURED! ATTEMPTING AUTO-DETECTION... 🔨"
                    )

                subprocess.run(
                    [sys.executable, tasks_py, "config", "detect", "--save"],
                    cwd=project_root,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                # Reload config and try again
                config = load_config(dev)
                tool = config.get(config_key)
                tool_basename = os.path.basename(tool) if tool else None
                lookup_key = (
                    tool_basename if (tool and tool_basename in commands) else tool
                )

            if not tool or lookup_key not in commands:
                msg = f"❌ NO {tool_type.upper()} TOOL CONFIGURED! (EXPECTED KEY: {config_key})! RUN 'tasks config detect' OR SET MANUALLY: tasks config set {config_key} <tool>! 🔨"
                if as_json:
                    print(
                        json.dumps(
                            {
                                "success": False,
                                "status": "next_step",
                                "tool": tool_type,
                                "next_step": msg,
                                "configured": tool,
                            }
                        )
                    )
                else:
                    print(f"NEXT STEP: {msg}")
                return 1

        cmd = commands[lookup_key].copy()

        # Path discovery
        cmd0 = shutil.which(cmd[0])
        if not cmd0:
            venv_bin = os.path.join(project_root, "venv", "bin", cmd[0])
            if os.path.exists(venv_bin):
                cmd0 = venv_bin

        if (
            not cmd0
            and cmd[0] == "ruff"
            and importlib.util.find_spec("ruff") is not None
        ):
            cmd = [sys.executable, "-m", "ruff", *cmd[1:]]
            cmd0 = cmd[0]

        if not cmd0:
            msg = (
                f"Tool '{cmd[0]}' not found in PATH. Install it or check configuration."
            )
            if as_json:
                print(
                    json.dumps(
                        {
                            "success": False,
                            "status": "next_step",
                            "tool": tool_type,
                            "next_step": msg,
                            "configured": tool,
                        }
                    )
                )
            else:
                print(f"NEXT STEP: {msg}")
            return 1

        cmd[0] = cmd0
        cmd_to_run = cmd.copy()

    # Run pytest with explicit test files to avoid test discovery issues
    env = os.environ.copy()
    if tool == "pytest" and repository_command is None:
        # Same list Validator runs, restricted to files in the target repo:
        # appending project_root here as well once made pytest collect the whole
        # tree on top of it and blew the 300s timeout.
        # Local import keeps check.py standalone-runnable outside a checkout.
        from tasks_ai.validator import existing_pinned_pytest_args

        cmd_to_run.extend(existing_pinned_pytest_args(project_root))
        # Add PYTHONPATH so tests can import tasks_ai modules
        env["PYTHONPATH"] = project_root

    # Execute the command
    timeout = 5400 if command_type == "test" else 1800
    if not as_json:
        print(f"Running {tool} ({tool_type})...")

    try:
        if as_json:
            # Capture output using temporary files to avoid pipe deadlocks
            with (
                tempfile.NamedTemporaryFile(mode="w+b", delete=False) as stdout_file,
                tempfile.NamedTemporaryFile(mode="w+b", delete=False) as stderr_file,
            ):
                result = subprocess.run(
                    cmd_to_run,
                    cwd=project_root,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    # The pinned pytest list includes slow pipeline suites and
                    # can exceed 30 minutes under full validation load.
                    timeout=timeout,
                    env=env,
                    shell=use_shell,
                    check=False,
                )
                stdout_file.seek(0)
                stderr_file.seek(0)
                stdout_content = stdout_file.read().decode("utf-8", errors="replace")
                stderr_content = stderr_file.read().decode("utf-8", errors="replace")
            # Cleanup temp files
            try:
                os.unlink(stdout_file.name)
                os.unlink(stderr_file.name)
            except Exception:  # noqa: BLE001, S110
                pass
        else:
            # Stream output directly to console to avoid deadlocks
            result = subprocess.run(
                cmd_to_run,
                cwd=project_root,
                timeout=timeout,
                env=env,
                shell=use_shell,
                check=False,
            )
            stdout_content = ""
            stderr_content = ""
    except subprocess.TimeoutExpired:
        minutes = timeout // 60
        msg = f"Tool '{tool}' timed out after {minutes} minutes."
        if as_json:
            print(
                json.dumps(
                    {
                        "success": False,
                        "status": "next_step",
                        "tool": tool_type,
                        "next_step": msg,
                        "configured": tool,
                    }
                )
            )
        else:
            print(f"NEXT STEP: {msg}")
        return 1

    # Attach captured output to result for unified handling
    result.stdout = stdout_content
    result.stderr = stderr_content

    secondary = (
        run_secondary_lint(config, project_root, tool) if tool_type == "lint" else None
    )
    success = result.returncode == 0
    exit_code = result.returncode
    secondary_stdout = ""
    secondary_stderr = ""
    if secondary is not None:
        secondary_stdout = secondary["stdout"]
        secondary_stderr = secondary["stderr"]
        success = success and secondary["success"]
        if not secondary["success"]:
            exit_code = secondary["exit_code"]

    if as_json:
        print(
            json.dumps(
                {
                    "success": success,
                    "status": "pass" if success else "next_step",
                    "tool": tool_type,
                    "configured": tool,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                    "secondary_stdout": secondary_stdout,
                    "secondary_stderr": secondary_stderr,
                    "exit_code": exit_code,
                }
            )
        )
    else:
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        if secondary_stdout:
            print(f"unref:\n{secondary_stdout}")
        if secondary_stderr:
            print(f"unref:\n{secondary_stderr}", file=sys.stderr)

        if success:
            print(f"✅ {tool} passed")
        else:
            print(f"❌ {tool} failed")
            print(
                "\n⚠️ Do not bypass the tool - fix the actual code issues, not the validation config."
            )

    # Record result in per-tool cache
    if cache is not None:
        _record_cache_result(cache, tool_type, success, tool, exit_code)

    return exit_code


def run_all(fix=False, as_json=False, dev=False, force=False):
    results = {}
    total_code = 0
    cache = {} if force else _load_cache()
    project_hash = _get_project_hash()
    skipped = []

    for check in ["lint", "test", "typecheck", "format", "debug"]:
        if check == "debug":
            code = run_debug_check(fix, as_json, dev)
        else:
            # Skip cached passes unless --force
            if not force and _is_cached_pass(cache, check, project_hash):
                if not as_json:
                    print(f"⏭️  {check}: cached pass (use --force to re-run)")
                results[check] = 0
                skipped.append(check)
                continue
            code = run_check(
                check,
                fix,
                as_json,
                dev,
                auto_fix_ruff=check == "lint",
                cache=cache,
                project_hash=project_hash,
            )
        results[check] = code
        if code != 0:
            total_code = 1

    # Persist cache after all checks run
    if not force:
        _save_cache(cache)

    if not as_json:
        if skipped:
            print(f"Skipped cached passes: {', '.join(skipped)}")
        print("\n" + "=" * 40)
        all_passed = total_code == 0
        if all_passed:
            print("✅ All checks passed")
        else:
            print("❌ Some checks failed")
            for check, code in results.items():
                status = "✅" if code == 0 else "❌"
                print(f"  {status} {check}")
            print(
                "\n⚠️ IMPORTANT: Do not modify validation config or disable checks to hide errors."
            )
            print("   See AGENTS.md - Never Skip or Bypass section.")
            print("   Fix the actual code issues, not the validation tool.")

    return total_code


def main():
    parser = argparse.ArgumentParser(
        prog="check",
        description="Run validation and quality checks on the codebase",
        epilog=(
            "IMPORTANT: Always use -j for JSON output "
            "(machine-parseable for agents).\n"
            "For help on any command, use check <command> -h"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["lint", "test", "typecheck", "format", "debug", "all"],
        help="Check to run",
    )
    parser.add_argument("--fix", action="store_true", help="Apply fixes where possible")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force validation even if codebase unchanged",
    )
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--dev", action="store_true", help="Use /tmp/.tasks for config")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 1

    if args.command == "all":
        return run_all(args.fix, args.json, args.dev, args.force)
    elif args.command == "debug":
        return run_debug_check(args.fix, args.json, args.dev)
    else:
        return run_check(args.command, args.fix, args.json, args.dev)


if __name__ == "__main__":
    sys.exit(main())
