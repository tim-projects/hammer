"""C/Meson-style repository-native validation commands.

A configured ``shell: <command>`` value runs from the task worktree. Projects
without separate type-check or format commands can explicitly reuse lint with
``repo.type_check: lint`` and ``repo.format: lint``.
"""

import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from tests.hammer_test_base import HammerTestBase, ensure_dev_repo, run_fixture_git


class NativeValidationTransitionTest(HammerTestBase):
    def setUp(self):
        super().setUp()
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shutil.copy2(
            os.path.join(project_root, "check.py"),
            os.path.join(self.repo_path, "check.py"),
        )
        self.set_native_config()

    def set_native_config(self):
        for key, value in (
            ("repo.lint", "shell: make lint"),
            ("repo.test", "shell: make tests"),
            ("repo.type_check", "lint"),
            ("repo.format", "lint"),
        ):
            result = self.run_tasks(["config", "set", key, value])
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def write_makefile(self, body):
        repo = ensure_dev_repo(self.dev_tasks_dir)
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        shutil.copy2(
            os.path.join(project_root, "check.py"), os.path.join(repo, "check.py")
        )
        with open(os.path.join(repo, "Makefile"), "w") as handle:
            handle.write(body)
        run_fixture_git(["add", "check.py", "Makefile"], cwd=repo)
        run_fixture_git(["commit", "-m", "Add native validation fixture"], cwd=repo)

    def run_json(self, args):
        result = self.run_tasks(args)
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            self.fail(f"invalid JSON for {args}: {result.stdout}\n{result.stderr}")

    def create_progressing_task(self):
        created = self.run_json(
            [
                "create",
                "C Meson native validation",
                "--story",
                "A C project needs its own lint and test commands during promotion.",
                "--tech",
                "Native commands run from the task worktree and reuse lint explicitly.",
                "--criteria",
                "The promotion gate runs make lint and make tests.",
                "--plan",
                "1. Configure native commands. 2. Promote the task. 3. Check the gate.",
            ]
        )
        self.assertTrue(created["success"], created)
        task = created["data"]
        ready = self.run_json(["move", str(task["id"]), "READY"])
        self.assertTrue(ready["success"], ready)
        progressing = self.run_json(["move", str(task["id"]), "PROGRESSING"])
        self.assertTrue(progressing["success"], progressing)
        mounted = self.run_json(["mount", str(task["id"])])
        self.assertTrue(mounted["success"], mounted)
        return task, mounted["data"]["worktree_path"]

    def commit_task_change(self, worktree):
        with open(os.path.join(worktree, "feature.c"), "w") as handle:
            handle.write("int feature(void) { return 0; }\n")
        run_fixture_git(["add", "feature.c"], cwd=worktree)
        run_fixture_git(["commit", "-m", "Add C feature"], cwd=worktree)

    def complete_criteria(self, task_file):
        criteria = os.path.join(
            self.dev_tasks_dir, "progressing", task_file, "criteria.md"
        )
        with open(criteria) as handle:
            content = handle.read()
        with open(criteria, "w") as handle:
            handle.write(content.replace("- [ ]", "- [x]"))

    def test_progression_to_testing_runs_c_meson_commands(self):
        self.write_makefile(
            ".PHONY: lint tests\n"
            "lint:\n"
            "\t@echo 'C lint passed in $(CURDIR)'\n"
            "\t@test -f feature.c\n"
            "tests:\n"
            "\t@echo 'C tests passed in $(CURDIR)'\n"
            "\t@test -f feature.c\n"
        )
        task, worktree = self.create_progressing_task()
        self.commit_task_change(worktree)
        self.complete_criteria(task["file"])

        moved = self.run_json(["move", str(task["id"]), "TESTING"])

        self.assertTrue(moved["success"], moved)
        self.assertTrue(
            os.path.exists(
                os.path.join(self.dev_tasks_dir, "testing", task["file"], "meta.json")
            )
        )

    def test_failing_native_command_blocks_promotion_with_diagnostics(self):
        self.write_makefile(
            ".PHONY: lint tests\n"
            "lint:\n"
            "\t@echo 'C lint passed'\n"
            "tests:\n"
            "\t@echo 'native test failure details'\n"
            "\t@exit 7\n"
        )
        task, worktree = self.create_progressing_task()
        self.commit_task_change(worktree)
        self.complete_criteria(task["file"])

        direct = subprocess.run(
            [
                sys.executable,
                os.path.join(worktree, "check.py"),
                "test",
                "--json",
                "--dev",
            ],
            cwd=worktree,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(direct.returncode, 0, direct.stdout + direct.stderr)
        self.assertIn("native test failure details", direct.stdout)

        moved = self.run_json(["move", str(task["id"]), "TESTING"])

        self.assertFalse(moved["success"], moved)
        output = json.dumps(moved)
        self.assertIn("native test failure details", output)
        self.assertIn("Error 7", output)
        self.assertIn("exit code", output)
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    self.dev_tasks_dir, "progressing", task["file"], "meta.json"
                )
            )
        )


class NativeCommandUnitTest(unittest.TestCase):
    def test_validator_reports_native_command_diagnostics_and_exit_code(self):
        from tasks_ai.validator import Validator

        validator = Validator.__new__(Validator)
        validator.project_root = "/tmp/repo"
        validator.dev = False
        validator.config = {"repo.lint": "shell: make lint"}
        result = subprocess.CompletedProcess(
            args=["make lint"],
            returncode=7,
            stdout="native lint failure details",
            stderr="",
        )

        with patch("tasks_ai.validator.subprocess.run", return_value=result):
            check = validator.run_check("lint")

        self.assertFalse(check["success"])
        self.assertEqual(check["exit_code"], 7)
        self.assertIn("native lint failure details", check["stdout"])

    def test_native_command_runs_from_the_project_root(self):
        from tasks_ai.validator import Validator

        validator = Validator.__new__(Validator)
        validator.project_root = "/tmp/repo"
        validator.dev = False
        validator.config = {"repo.lint": "shell: make lint"}
        result = subprocess.CompletedProcess(
            args=["make lint"], returncode=0, stdout="", stderr=""
        )

        with patch("tasks_ai.validator.subprocess.run", return_value=result) as run:
            check = validator.run_check("lint")

        self.assertTrue(check["success"])
        self.assertEqual(run.call_args.kwargs["cwd"], "/tmp/repo")
        self.assertTrue(run.call_args.kwargs["shell"])


if __name__ == "__main__":
    unittest.main()
