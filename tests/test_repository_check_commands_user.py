"""User-level coverage for repository-defined Hammer quality commands."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HAMMER = PROJECT_ROOT / "hammer"

TASK_142_CONFIG = """lint: oxlint
package_manager: npm
repo.format: prettier
repo.lint: oxlint
repo.test: npm test
repo.type_check: typescript
store_version: '1'
type_check: typescript
"""


class TestRepositoryCheckCommandsUser(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        (self.repo / ".tasks").mkdir()
        (self.repo / ".tasks" / "config.yaml").write_text(
            TASK_142_CONFIG, encoding="utf-8"
        )

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def write_package(self, scripts):
        (self.repo / "package.json").write_text(
            json.dumps({"scripts": scripts}), encoding="utf-8"
        )

    def run_hammer_check(self, check_type):
        result = subprocess.run(
            [str(HAMMER), "check", check_type, "--json"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertTrue(result.stdout.strip(), result.stderr)
        return result, json.loads(result.stdout)

    def test_each_check_selects_its_repository_script(self):
        checks = ("lint", "typecheck", "format", "test")
        self.write_package({check: f"echo {check} >> calls.log" for check in checks})

        for check_type in checks:
            with self.subTest(check_type=check_type):
                result, payload = self.run_hammer_check(check_type)

                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(payload["success"])
                self.assertTrue(payload["results"][0]["success"])

        calls = (self.repo / "calls.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(calls, list(checks))

    def test_each_repository_script_failure_is_reported(self):
        checks = ("lint", "typecheck", "format", "test")
        self.write_package({check: "exit 7" for check in checks})

        for check_type in checks:
            with self.subTest(check_type=check_type):
                result, payload = self.run_hammer_check(check_type)

                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(payload["success"])
                self.assertFalse(payload["results"][0]["success"])
                self.assertEqual(payload["results"][0]["exit_code"], 7)

    def test_check_all_uses_task_142_repository_scripts(self):
        checks = ("lint", "typecheck", "format", "test")
        self.write_package({check: f"echo {check} >> calls.log" for check in checks})

        result, payload = self.run_hammer_check("all")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(payload["success"])
        results = {item["tool"]: item for item in payload["results"]}
        self.assertTrue(all(results[check]["success"] for check in checks))
        calls = (self.repo / "calls.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(calls, ["lint", "test", "typecheck", "format"])

    def test_missing_repository_script_uses_fixed_tool(self):
        self.write_package({"build": "echo build"})
        (self.repo / ".tasks" / "config.yaml").write_text(
            "package_manager: npm\nrepo.lint: ruff\n", encoding="utf-8"
        )
        fake_bin = self.repo / "bin"
        fake_bin.mkdir()
        fake_ruff = fake_bin / "ruff"
        fake_ruff.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" > fixed-tool.args\n', encoding="utf-8"
        )
        fake_ruff.chmod(0o755)
        env = os.environ.copy()
        env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"

        result = subprocess.run(
            [str(HAMMER), "check", "lint", "--json"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["success"])
        self.assertEqual(
            (self.repo / "fixed-tool.args").read_text(encoding="utf-8").strip(),
            "check . --output-format=json",
        )


if __name__ == "__main__":
    unittest.main()
