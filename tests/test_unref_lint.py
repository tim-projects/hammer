import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tasks_ai.constants import ALLOWED_CONFIG_KEYS
from tasks_ai.validation import Validation
from tasks_ai.validator import Validator

ROOT_CHECK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "check.py"
)
SPEC = importlib.util.spec_from_file_location("root_check_unref", ROOT_CHECK_PATH)
root_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(root_check)


def completed(command, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(
        args=command,
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


class TestOptionalUnrefLint(unittest.TestCase):
    def test_configuration_command_accepts_secondary_lint(self):
        self.assertIn("repo.lint_secondary", ALLOWED_CONFIG_KEYS)

    def validator(self, secondary=None):
        validator = Validator.__new__(Validator)
        validator.project_root = os.getcwd()
        validator.dev = False
        validator.config = {"repo": {"lint": "ruff"}}
        if secondary is not None:
            validator.config["repo"]["lint_secondary"] = secondary
        return validator

    def test_secondary_is_disabled_by_default(self):
        validator = self.validator()
        ruff = completed(["ruff"], stdout="[]")

        with (
            patch("tasks_ai.validator.shutil.which", return_value="/usr/bin/ruff"),
            patch("tasks_ai.validator.subprocess.run", return_value=ruff) as run,
        ):
            result = validator.run_check("lint")

        self.assertTrue(result["success"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(result["secondary_stdout"], "")

    def test_enabled_unref_runs_after_ruff_and_can_fail(self):
        validator = self.validator("unref")
        ruff = completed(["ruff"], stdout="[]")
        unref = completed(
            ["unref"],
            returncode=1,
            stdout="src/app.py:10:5: unused-function 'parse_date'",
        )

        with (
            patch(
                "tasks_ai.validator.shutil.which",
                side_effect=["/usr/bin/ruff", "/usr/bin/unref"],
            ),
            patch(
                "tasks_ai.validator.subprocess.run",
                side_effect=[ruff, unref],
            ) as run,
        ):
            result = validator.run_check("lint")

        self.assertFalse(result["success"])
        self.assertEqual(result["exit_code"], 1)
        self.assertIn("unused-function", result["secondary_stdout"])
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/unref"])
        self.assertEqual(run.call_args_list[1].kwargs["cwd"], validator.project_root)

    def test_unref_runs_even_when_ruff_fails(self):
        validator = self.validator("unref")
        ruff = completed(["ruff"], returncode=1, stdout="[]")
        unref = completed(["unref"], stdout="unused-function")

        with (
            patch(
                "tasks_ai.validator.shutil.which",
                side_effect=["/usr/bin/ruff", "/usr/bin/unref"],
            ),
            patch(
                "tasks_ai.validator.subprocess.run",
                side_effect=[ruff, unref],
            ) as run,
        ):
            result = validator.run_check("lint")

        self.assertFalse(result["success"])
        self.assertEqual(run.call_count, 2)
        self.assertIn("unused-function", result["secondary_stdout"])

    def test_enabled_unref_missing_is_an_actionable_failure(self):
        validator = self.validator("unref")
        with tempfile.TemporaryDirectory() as project_root:
            validator.project_root = project_root
            ruff = completed(["ruff"], stdout="[]")

            with (
                patch(
                    "tasks_ai.validator.shutil.which",
                    side_effect=["/usr/bin/ruff", None, None],
                ),
                patch("tasks_ai.validator.subprocess.run", return_value=ruff),
            ):
                result = validator.run_check("lint")

        self.assertFalse(result["success"])
        self.assertEqual(result["exit_code"], 127)
        self.assertIn("Tool 'unref' not found", result["secondary_stdout"])
        self.assertIn("repo.lint_secondary", result["secondary_stdout"])

    def test_enabled_unref_resolves_from_canonical_uv_tool(self):
        validator = self.validator("unref")
        ruff = completed(["ruff"], stdout="[]")
        unref = completed(["unref"], stdout="unused-function")

        with tempfile.TemporaryDirectory() as project_root:
            validator.project_root = project_root
            tool_bin = Path(project_root) / "uv-bin"
            tool_bin.mkdir()
            canonical_unref = tool_bin / "unref"
            canonical_unref.write_text("#!/bin/sh\nexit 0\n")
            canonical_unref.chmod(0o755)

            with (
                patch(
                    "tasks_ai.validator.shutil.which",
                    side_effect=["/usr/bin/ruff", None, "/usr/local/bin/uv"],
                ),
                patch(
                    "tasks_ai.validator.subprocess.check_output",
                    return_value=f"{tool_bin}\n",
                ),
                patch(
                    "tasks_ai.validator.subprocess.run",
                    side_effect=[ruff, unref],
                ) as run,
            ):
                result = validator.run_check("lint")

        self.assertTrue(result["success"])
        self.assertEqual(run.call_args_list[1].args[0], [str(canonical_unref)])

    def test_canonical_uv_tool_is_shared_by_both_validation_entrypoints(self):
        validator = self.validator("unref")
        ruff = completed(["ruff"], stdout="[]")
        unref = completed(["unref"], stdout="unused-function")

        with tempfile.TemporaryDirectory() as project_root:
            validator.project_root = project_root
            tool_bin = Path(project_root) / "uv-bin"
            tool_bin.mkdir()
            canonical_unref = tool_bin / "unref"
            canonical_unref.write_text("#!/bin/sh\nexit 0\n")
            canonical_unref.chmod(0o755)

            with (
                patch(
                    "tasks_ai.validator.shutil.which",
                    side_effect=["/usr/bin/ruff", None, "/usr/local/bin/uv"],
                ),
                patch(
                    "tasks_ai.validator.subprocess.check_output",
                    return_value=f"{tool_bin}\n",
                ),
                patch(
                    "tasks_ai.validator.subprocess.run",
                    side_effect=[ruff, unref],
                ) as run,
            ):
                validator_result = validator.run_check("lint")

            with (
                patch.object(
                    root_check,
                    "load_config",
                    return_value={"repo": {"lint": "ruff", "lint_secondary": "unref"}},
                ),
                patch.object(
                    root_check, "find_project_root", return_value=project_root
                ),
                patch(
                    "tasks_ai.validator.shutil.which",
                    side_effect=["/usr/bin/ruff", None, "/usr/local/bin/uv"],
                ),
                patch(
                    "tasks_ai.validator.subprocess.check_output",
                    return_value=f"{tool_bin}\n",
                ),
                patch.object(
                    root_check.subprocess,
                    "run",
                    side_effect=[ruff, unref],
                ) as root_run,
            ):
                root_result = root_check.run_check("lint", as_json=True)

        self.assertTrue(validator_result["success"])
        self.assertEqual(root_result, 0)
        self.assertEqual(run.call_args_list[1].args[0], [str(canonical_unref)])
        self.assertEqual(root_run.call_args_list[1].args[0], [str(canonical_unref)])

    def test_canonical_uv_tool_resolves_in_task_and_production_worktrees(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = root / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=repo,
                check=True,
            )
            subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
            (repo / "README.md").write_text("base\n")
            subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, check=True)

            task_worktree = root / "task-worktree"
            production_worktree = root / "production-worktree"
            subprocess.run(
                ["git", "worktree", "add", "-qb", "task-check", task_worktree],
                cwd=repo,
                check=True,
            )
            subprocess.run(
                ["git", "worktree", "add", "-q", "--detach", production_worktree],
                cwd=repo,
                check=True,
            )

            tool_bin = root / "uv-bin"
            tool_bin.mkdir()
            canonical_unref = tool_bin / "unref"
            canonical_unref.write_text("#!/bin/sh\nexit 0\n")
            canonical_unref.chmod(0o755)

            def which(command):
                return "/usr/local/bin/uv" if command == "uv" else None

            with (
                patch("tasks_ai.validator.shutil.which", side_effect=which),
                patch(
                    "tasks_ai.validator.subprocess.check_output",
                    return_value=f"{tool_bin}\n",
                ),
            ):
                from tasks_ai.validator import resolve_secondary_lint_tool

                self.assertEqual(
                    resolve_secondary_lint_tool(task_worktree), str(canonical_unref)
                )
                self.assertEqual(
                    resolve_secondary_lint_tool(production_worktree),
                    str(canonical_unref),
                )

    def test_fix_keeps_ruff_fix_and_does_not_fix_unref(self):
        validator = self.validator("unref")
        ruff = completed(["ruff"], stdout="[]")
        unref = completed(["unref"])

        with (
            patch(
                "tasks_ai.validator.shutil.which",
                side_effect=["/usr/bin/ruff", "/usr/bin/unref"],
            ),
            patch(
                "tasks_ai.validator.subprocess.run",
                side_effect=[ruff, unref],
            ) as run,
        ):
            validator.run_check("lint", fix=True)

        ruff_command = run.call_args_list[0].args[0]
        unref_command = run.call_args_list[1].args[0]
        self.assertIn("--fix", ruff_command)
        self.assertNotIn("--fix", unref_command)
        self.assertEqual(unref_command, ["/usr/bin/unref"])

    def test_promotion_message_keeps_secondary_failure_without_primary_output(self):
        class FakeCLI:
            as_json = True
            dev = False

            def __init__(self):
                self.context = type(
                    "Context",
                    (),
                    {"repo_root": os.getcwd(), "main_repo_root": os.getcwd()},
                )()
                self.next_steps = []

            def next_step(self, code, **kwargs):
                self.next_steps.append((code, kwargs))
                raise RuntimeError(code)

        cli = FakeCLI()
        payload = {
            "success": False,
            "tool": "lint",
            "stdout": "",
            "stderr": "",
            "secondary_stdout": "Tool 'unref' not found in PATH or venv.",
            "exit_code": 127,
        }
        result = completed(
            ["check.py", "lint", "--json"],
            returncode=1,
            stdout=json.dumps(payload),
        )

        with (
            patch("tasks_ai.validation.subprocess.run", return_value=result),
            self.assertRaises(RuntimeError),
        ):
            Validation(cli).run_tool("lint")

        code, details = cli.next_steps[0]
        self.assertEqual(code, "VALIDATION_FAILED")
        self.assertIn("unref:", details["msg"])
        self.assertIn("not found in PATH", details["msg"])

    def test_production_test_check_allows_the_full_pinned_suite(self):
        config = {"repo": {"test": "pytest"}}
        pytest = completed(["pytest"], stdout="ok")

        with (
            patch.object(root_check, "load_config", return_value=config),
            patch.object(root_check, "find_project_root", return_value=os.getcwd()),
            patch.object(root_check.shutil, "which", return_value="/usr/bin/pytest"),
            patch.object(root_check.subprocess, "run", return_value=pytest) as run,
        ):
            result = root_check.run_check("test", as_json=True)

        self.assertEqual(result, 0)
        self.assertEqual(run.call_args.kwargs["timeout"], 5400)

    def test_legacy_gate_supports_the_same_opt_in_contract(self):
        config = {"repo": {"lint": "ruff", "lint_secondary": "unref"}}
        ruff = completed(["ruff"], stdout="[]")
        unref = completed(["unref"], returncode=1, stdout="unused-function")

        with (
            patch.object(root_check, "load_config", return_value=config),
            patch.object(root_check, "find_project_root", return_value=os.getcwd()),
            patch.object(
                root_check.shutil,
                "which",
                side_effect=["/usr/bin/ruff", "/usr/bin/unref"],
            ),
            patch.object(
                root_check.subprocess,
                "run",
                side_effect=[ruff, unref],
            ) as run,
        ):
            result = root_check.run_check("lint", as_json=True)

        self.assertEqual(result, 1)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/unref"])


if __name__ == "__main__":
    unittest.main()
