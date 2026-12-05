"""check must run the configured tools from a task worktree, not abort.

Locked down here:

1. Root: a worktree's .git *file* counts as a project root, so check resolves
   the worktree itself instead of the main repo.
2. Config: the store config (repo.lint/test/type_check/format) is found from a
   worktree even though only the main repo carries .tasks.
3. Paths: a configured tool may be a command path (e.g. /path/to/ruff), not just a
   tool name. A no-op value (true, /bin/true) is refused by check/validator.
4. Loudness: 'check all' is never silently skipped by the
   .last_validation_hash short-circuit, in a worktree or on main.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STORE_CONFIG = """repo:
  lint: noop
  test: noop
  type_check: noop
  format: noop
"""


def parse_results(stdout):
    """Pull check summaries out of the readable wrapper output."""
    results = [
        {"tool": tool, "success": status == "PASS"}
        for tool, status in re.findall(
            r"^CHECK ([^:]+): (PASS|NEXT_STEP)$", stdout, re.MULTILINE
        )
    ]
    assert results, f"no CHECK summaries in wrapper output: {stdout}"
    return results


class TestCheckFromWorktree(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.main_dir = os.path.join(self.test_dir, "main")
        os.makedirs(self.main_dir)
        self.git("init")
        shutil.copy(os.path.join(PROJECT_ROOT, "check.py"), self.main_dir)
        # The symlinked hammer resolves to the working tree under test, so these
        # tests exercise the branch code, not a clone of main.
        os.symlink(
            os.path.join(PROJECT_ROOT, "hammer"), os.path.join(self.main_dir, "hammer")
        )
        with open(os.path.join(self.main_dir, ".gitignore"), "w") as handle:
            handle.write(".tasks/\n")
        os.makedirs(os.path.join(self.main_dir, ".tasks"))
        with open(os.path.join(self.main_dir, ".tasks", "config.yaml"), "w") as handle:
            handle.write(STORE_CONFIG)
        with open(os.path.join(self.main_dir, "README.md"), "w") as handle:
            handle.write("# Test Repo\n")
        self.git("add", "-A")
        self.git("commit", "-m", "Initial commit")
        self.wt = os.path.join(self.test_dir, "wt")
        self.git("worktree", "add", self.wt)

    def tearDown(self):
        self.git("worktree", "remove", "--force", self.wt)
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # --- helpers ---

    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.email=t@t.io", "-c", "user.name=t", *args],
            cwd=self.main_dir,
            capture_output=True,
            text=True,
            check=True,
        )

    def run_check(self, *args, cwd):
        result = subprocess.run(  # noqa: PLW1510
            [sys.executable, "check.py", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout + result.stderr

    def run_hammer_check(self, cwd, env=None):
        result = subprocess.run(  # noqa: PLW1510
            [os.path.join(self.wt, "hammer"), "check", "all"],
            cwd=cwd,
            capture_output=True,
            text=True,
            env=env,
        )
        return (
            result.returncode,
            result.stdout + result.stderr,
            parse_results(result.stdout),
        )

    # --- tests ---

    def test_worktree_git_file_is_a_project_root(self):
        probe = subprocess.run(  # noqa: PLW1510
            [sys.executable, "-c", "import check; print(check.find_project_root())"],
            cwd=self.wt,
            capture_output=True,
            text=True,
        )
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(
            os.path.realpath(probe.stdout.strip()),
            os.path.realpath(self.wt),
            "a worktree's .git file must resolve to the worktree, not the main repo",
        )

    def test_check_all_runs_tools_from_worktree(self):
        code, out = self.run_check("all", cwd=self.wt)
        self.assertEqual(code, 0, out)
        self.assertIn("Running noop (lint)", out)
        self.assertNotIn("not configured", out)
        self.assertNotIn("skipping validation", out)

    def test_hammer_check_all_from_worktree(self):
        subdir = os.path.join(self.wt, "nested")
        os.makedirs(subdir)
        for cwd in (self.wt, subdir):
            # even from a subdirectory the tools must run against the worktree root
            _code, out, results = self.run_hammer_check(cwd)
            self.assertNotIn("not configured", out)
            self.assertEqual(
                [r["tool"] for r in results],
                ["lint", "test", "typecheck", "format", "debug"],
            )
            self.assertTrue(all(r["success"] for r in results), out)

    def test_configured_tool_may_be_a_command_path(self):
        fake_bin = os.path.join(self.test_dir, "bin")
        os.makedirs(fake_bin)
        fake_ruff = os.path.join(fake_bin, "ruff")
        with open(fake_ruff, "w") as handle:
            handle.write("#!/bin/sh\necho RUFF-PATH-RAN\n")
        os.chmod(fake_ruff, 0o755)
        with open(os.path.join(self.main_dir, ".tasks", "config.yaml"), "w") as handle:
            handle.write(STORE_CONFIG.replace("lint: noop", f"lint: {fake_ruff}"))

        env = dict(os.environ, PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
        _code, out, results = self.run_hammer_check(self.wt, env=env)

        lint = next(r for r in results if r["tool"] == "lint")
        self.assertTrue(lint["success"], lint)
        self.assertIn("CHECK lint: PASS", out)

    def test_check_all_is_not_silently_skipped_when_unchanged(self):
        head = self.git("rev-parse", "HEAD").stdout.strip()
        with open(
            os.path.join(self.main_dir, ".tasks", ".last_validation_hash"), "w"
        ) as h:
            h.write(head + "\n")

        code, out = self.run_check("all", cwd=self.wt)
        self.assertEqual(code, 0, out)
        self.assertNotIn("skipping validation", out)
        self.assertIn("Running noop (lint)", out)

        # The wrapper drives the same root implementation: a stale hash must not
        # collapse it into the single 'all' skip entry either.
        _code, out, results = self.run_hammer_check(self.wt)
        self.assertNotIn("skipping validation", out)
        self.assertEqual(len(results), 5, out)

    def test_check_all_still_runs_on_main(self):
        code, out = self.run_check("all", cwd=self.main_dir)
        self.assertEqual(code, 0, out)
        self.assertIn("Running noop (lint)", out)
        self.assertNotIn("not configured", out)


class TestPinnedPytestList(unittest.TestCase):
    """'hammer check' and the promotion gate must run the same pytest list."""

    def test_validator_uses_the_pinned_list(self):
        # A bare 'pytest' collects the whole tree and exceeds the standard
        # timeout; both entry points must pin the same existing files.
        from tasks_ai.validator import Validator, existing_pinned_pytest_args

        cmd = Validator(os.getcwd())._get_commands(False)["test"]["pytest"]
        self.assertEqual(cmd, ["pytest"] + existing_pinned_pytest_args(os.getcwd()))

    def test_external_repo_runs_its_own_tests_without_tasks_ai_paths(self):
        from tasks_ai.validator import Validator

        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            os.makedirs(os.path.join(repo, ".tasks"))
            with open(os.path.join(repo, ".tasks", "config.yaml"), "w") as handle:
                handle.write("repo:\n  test: pytest\n")
            os.makedirs(os.path.join(repo, "tests"))
            with open(
                os.path.join(repo, "tests", "test_external_repo.py"), "w"
            ) as handle:
                handle.write("def test_external_repo():\n    assert True\n")
            # A generic filename must not turn this into a tasks-ai pinned run.
            with open(os.path.join(repo, "tests", "test_repo.py"), "w") as handle:
                handle.write("def test_external_repo_alias():\n    assert True\n")

            validator = Validator(repo)
            result = validator.run_check("test")
            self.assertTrue(result["success"], result)

            check_result = subprocess.run(  # noqa: PLW1510
                [sys.executable, os.path.join(PROJECT_ROOT, "check.py"), "test"],
                cwd=repo,
                capture_output=True,
                text=True,
            )
            self.assertEqual(check_result.returncode, 0, check_result.stdout)

    def test_test_check_allows_the_full_pinned_suite(self):
        from tasks_ai.validator import Validator

        validator = Validator.__new__(Validator)
        validator.config = {"repo.test": "pytest"}
        validator.project_root = Path(os.getcwd())
        validator.dev = False

        with (
            patch.object(
                validator,
                "_run_secondary_lint",
                return_value=None,
            ),
            patch("tasks_ai.validator.subprocess.run") as run,
        ):
            run.return_value = subprocess.CompletedProcess([], 0, "", "")
            validator.run_check("test")

        self.assertEqual(run.call_args.kwargs["timeout"], 5400)
