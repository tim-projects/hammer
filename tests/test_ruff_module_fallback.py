import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from tasks_ai.validator import Validator

ROOT_CHECK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "check.py"
)
SPEC = importlib.util.spec_from_file_location(
    "root_check_ruff_fallback", ROOT_CHECK_PATH
)
root_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(root_check)


def completed(command):
    return subprocess.CompletedProcess(command, 0, "[]", "")


class TestRuffModuleFallback(unittest.TestCase):
    def test_validator_uses_installed_ruff_module_when_executable_is_missing(self):
        validator = Validator.__new__(Validator)
        validator.project_root = Path(os.getcwd())
        validator.dev = False
        validator.config = {"repo": {"lint": "ruff", "format": "ruff"}}
        ruff = completed(["ruff"])
        cases = {
            "lint": ["check", ".", "--output-format=json"],
            "format": ["format", "--extend-exclude", "*.md", ".", "--check"],
        }

        with (
            patch("tasks_ai.validator.shutil.which", return_value=None),
            patch("tasks_ai.validator.subprocess.run", return_value=ruff) as run,
        ):
            for tool_type, arguments in cases.items():
                with self.subTest(tool_type=tool_type):
                    result = validator.run_check(tool_type)

                    self.assertTrue(result["success"], result)
                    self.assertEqual(
                        run.call_args.args[0],
                        [sys.executable, "-m", "ruff", *arguments],
                    )

    def test_legacy_check_uses_installed_ruff_module_when_executable_is_missing(self):
        config = {"repo": {"lint": "ruff", "format": "ruff"}}
        ruff = completed(["ruff"])
        cases = {
            "lint": ["check", ".", "--output-format=json"],
            "format": ["format", ".", "--check"],
        }

        with (
            patch.object(root_check, "load_config", return_value=config),
            patch.object(root_check, "find_project_root", return_value=os.getcwd()),
            patch.object(root_check.shutil, "which", return_value=None),
            patch.object(root_check.subprocess, "run", return_value=ruff) as run,
        ):
            for tool_type, arguments in cases.items():
                with self.subTest(tool_type=tool_type):
                    result = root_check.run_check(tool_type, as_json=True)

                    self.assertEqual(result, 0)
                    self.assertEqual(
                        run.call_args.args[0],
                        [sys.executable, "-m", "ruff", *arguments],
                    )

    def test_executable_takes_precedence_over_installed_ruff_module(self):
        validator = Validator.__new__(Validator)
        validator.project_root = Path(os.getcwd())
        validator.dev = False
        validator.config = {"repo": {"lint": "ruff"}}
        ruff = completed(["ruff"])

        with (
            patch("tasks_ai.validator.shutil.which", return_value="/usr/bin/ruff"),
            patch("tasks_ai.validator.subprocess.run", return_value=ruff) as run,
        ):
            validator.run_check("lint")

        self.assertEqual(run.call_args.args[0][0], "/usr/bin/ruff")


if __name__ == "__main__":
    unittest.main()
