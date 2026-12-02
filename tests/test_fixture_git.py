import subprocess
import unittest
from unittest.mock import patch

from tests.hammer_test_base import run_fixture_git


class TestFixtureGit(unittest.TestCase):
    def test_disables_background_maintenance_for_every_command(self):
        result = subprocess.CompletedProcess(
            args=["git", "checkout", "--detach"],
            returncode=0,
            stdout="",
            stderr="",
        )

        with patch("tests.hammer_test_base.subprocess.run", return_value=result) as run:
            run_fixture_git(["checkout", "--detach"], cwd="/tmp/repo")

        env = run.call_args.kwargs["env"]
        self.assertEqual(env["GIT_CONFIG_COUNT"], "1")
        self.assertEqual(env["GIT_CONFIG_KEY_0"], "maintenance.auto")
        self.assertEqual(env["GIT_CONFIG_VALUE_0"], "false")

    def test_failure_includes_command_and_stderr(self):
        result = subprocess.CompletedProcess(
            args=["git", "checkout", "--detach"],
            returncode=128,
            stdout="",
            stderr="fatal: cannot lock ref HEAD",
        )

        with (
            patch("tests.hammer_test_base.subprocess.run", return_value=result),
            self.assertRaises(AssertionError) as caught,
        ):
            run_fixture_git(["checkout", "--detach"], cwd="/tmp/repo")

        message = str(caught.exception)
        self.assertIn("git checkout --detach", message)
        self.assertIn("exit code 128", message)
        self.assertIn("cannot lock ref HEAD", message)


if __name__ == "__main__":
    unittest.main()
