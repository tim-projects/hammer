"""Repository package scripts can implement Hammer's quality checks."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import check


class TestRepositoryCommandSelection(unittest.TestCase):
    def test_matching_package_scripts_are_selected(self):
        with tempfile.TemporaryDirectory() as repo:
            Path(repo, "package.json").write_text(
                json.dumps(
                    {
                        "scripts": {
                            "lint": "npm run custom-lint",
                            "typecheck": "npm run custom-typecheck",
                            "format": "npm run custom-format",
                            "test": "npm run custom-test",
                        }
                    }
                ),
                encoding="utf-8",
            )
            config = {"package_manager": "npm"}

            for tool_type in ("lint", "typecheck", "format", "test"):
                self.assertEqual(
                    check.get_repository_command(tool_type, repo, config),
                    ["npm", "run", tool_type],
                )

    def test_validator_selects_the_same_repository_command(self):
        from tasks_ai.validator import Validator

        with tempfile.TemporaryDirectory() as repo:
            Path(repo, "package.json").write_text(
                json.dumps({"scripts": {"lint": "npm run custom-lint"}}),
                encoding="utf-8",
            )
            validator = Validator(repo)
            validator.config = {"package_manager": "npm"}

            self.assertEqual(
                validator._get_repository_command("lint"),
                ["npm", "run", "lint"],
            )

    def test_missing_script_keeps_fixed_tool_behavior(self):
        with tempfile.TemporaryDirectory() as repo:
            Path(repo, "package.json").write_text(
                json.dumps({"scripts": {"build": "echo build"}}),
                encoding="utf-8",
            )
            config = {"package_manager": "npm"}

            self.assertIsNone(check.get_repository_command("lint", repo, config))
            self.assertEqual(
                check.get_commands()["lint"]["oxlint"],
                ["npx", "oxlint", "."],
            )


class TestRepositoryCheckResults(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        shutil.copy(PROJECT_ROOT / "check.py", self.repo)
        Path(self.repo, ".tasks").mkdir()
        Path(self.repo, ".tasks", "config.yaml").write_text(
            "package_manager: npm\n"
            "repo.lint: oxlint\n"
            "repo.type_check: typescript\n"
            "repo.format: prettier\n"
            "repo.test: npm test\n",
            encoding="utf-8",
        )

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def write_package(self, failing=False):
        command = "exit 7" if failing else "echo repository-check-ran"
        Path(self.repo, "package.json").write_text(
            json.dumps(
                {
                    "scripts": {
                        "lint": command,
                        "typecheck": command,
                        "format": command,
                        "test": command,
                    }
                }
            ),
            encoding="utf-8",
        )

    def run_check(self, check_type):
        return subprocess.run(
            [sys.executable, "check.py", check_type, "--json"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_repository_commands_pass(self):
        self.write_package()

        for check_type in ("lint", "typecheck", "format", "test"):
            with self.subTest(check_type=check_type):
                result = self.run_check(check_type)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                payload = json.loads(result.stdout)
                self.assertTrue(payload["success"])
                self.assertIn("repository-check-ran", payload["stdout"])

    def test_repository_command_failure_is_reported(self):
        self.write_package(failing=True)

        result = self.run_check("lint")
        self.assertEqual(result.returncode, 7)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["success"])
        self.assertEqual(payload["exit_code"], 7)


if __name__ == "__main__":
    unittest.main()
