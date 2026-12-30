"""User tests for task 733: restore unref secondary lint availability.

The configured secondary lint tool (`repo.lint_secondary=unref`) must resolve
in both a fresh task worktree and a temporary production-check worktree
through the canonical `uv tool dir --bin` installation, with `lint_secondary`
left enabled and no manual `PATH` mutation or validation bypass required.
"""

import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tasks_ai.validator import Validator, resolve_secondary_lint_tool

ROOT_CHECK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "check.py"
)
SPEC = importlib.util.spec_from_file_location(
    "root_check_task_734_user", ROOT_CHECK_PATH
)
root_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(root_check)


def completed(command, returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(
        args=command, returncode=returncode, stdout=stdout, stderr=stderr
    )


class Task734UserTests(unittest.TestCase):
    def validator(self, secondary="unref"):
        validator = Validator.__new__(Validator)
        validator.project_root = os.getcwd()
        validator.dev = False
        validator.config = {"repo": {"lint": "ruff", "lint_secondary": secondary}}
        return validator

    def make_worktrees(self):
        root = Path(tempfile.mkdtemp(prefix="task734_user_"))
        repo = root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"], cwd=repo, check=True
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

        return task_worktree, production_worktree, tool_bin, canonical_unref

    def uv_only_which(self):
        return lambda command: "/usr/local/bin/uv" if command == "uv" else None

    def test_fresh_task_worktree_resolves_configured_unref(self):
        task_worktree, _, tool_bin, canonical_unref = self.make_worktrees()
        with (
            patch("tasks_ai.validator.shutil.which", side_effect=self.uv_only_which()),
            patch(
                "tasks_ai.validator.subprocess.check_output",
                return_value=f"{tool_bin}\n",
            ),
        ):
            self.assertEqual(
                resolve_secondary_lint_tool(task_worktree), str(canonical_unref)
            )

    def test_temporary_production_check_worktree_resolves_configured_unref(self):
        _, production_worktree, tool_bin, canonical_unref = self.make_worktrees()
        with (
            patch("tasks_ai.validator.shutil.which", side_effect=self.uv_only_which()),
            patch(
                "tasks_ai.validator.subprocess.check_output",
                return_value=f"{tool_bin}\n",
            ),
        ):
            self.assertEqual(
                resolve_secondary_lint_tool(production_worktree),
                str(canonical_unref),
            )

    def test_lint_secondary_stays_enabled_and_executes_real_secondary_lint(self):
        validator = self.validator("unref")
        ruff = completed(["ruff"], stdout="[]")
        unref = completed(["unref"], stdout="unused-function")

        with tempfile.TemporaryDirectory() as project_root:
            validator.project_root = project_root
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

        self.assertTrue(result["success"])
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[1].args[0], ["/usr/bin/unref"])
        self.assertIn("unused-function", result["secondary_stdout"])

    def test_no_manual_path_mutation_required_canonical_uv_tool_resolves(self):
        # shutil.which("unref") returns None; the canonical uv tool dir supplies it.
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

    def test_check_entrypoint_runs_secondary_lint_from_canonical_uv_tool(self):
        project_root = tempfile.mkdtemp(prefix="task734_check_user_")
        tool_bin = Path(project_root) / "uv-bin"
        tool_bin.mkdir()
        canonical_unref = tool_bin / "unref"
        canonical_unref.write_text("#!/bin/sh\nexit 0\n")
        canonical_unref.chmod(0o755)

        ruff = completed(["ruff"], stdout="[]")
        unref = completed(["unref"], stdout="unused-function")

        with (
            patch.object(
                root_check,
                "load_config",
                return_value={"repo": {"lint": "ruff", "lint_secondary": "unref"}},
            ),
            patch.object(root_check, "find_project_root", return_value=project_root),
            patch(
                "tasks_ai.validator.shutil.which",
                side_effect=["/usr/bin/ruff", None, "/usr/local/bin/uv"],
            ),
            patch(
                "tasks_ai.validator.subprocess.check_output",
                return_value=f"{tool_bin}\n",
            ),
            patch.object(
                root_check.subprocess, "run", side_effect=[ruff, unref]
            ) as root_run,
        ):
            result = root_check.run_check("lint", as_json=True)

        self.assertEqual(result, 0)
        self.assertEqual(root_run.call_args_list[1].args[0], [str(canonical_unref)])


if __name__ == "__main__":
    unittest.main()
