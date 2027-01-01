import json
import os
import subprocess
import tempfile
import unittest

from tests.hammer_test_base import cleanup_dev_store, cleanup_path


class TestRobustnessBugfix(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(cleanup_path, self.test_dir)
        # Isolated dev store: the default /tmp/.tasks is shared by every dev
        # test in the suite, and one file's corrupted/created state can block
        # another file's create.
        self.dev_tasks_dir = tempfile.mkdtemp(prefix="hammer_tasks_")
        self.addCleanup(cleanup_dev_store, self.dev_tasks_dir)
        # Save and restore HAMMER_DEV_TASKS_DIR so it doesn't leak into
        # subsequent test files when run as a full suite (cross-file isolation).
        prev_env = os.environ.get("HAMMER_DEV_TASKS_DIR")
        self.addCleanup(
            lambda: (
                os.environ.__setitem__("HAMMER_DEV_TASKS_DIR", prev_env)
                if prev_env is not None
                else os.environ.pop("HAMMER_DEV_TASKS_DIR", None)
            )
        )
        os.environ["HAMMER_DEV_TASKS_DIR"] = self.dev_tasks_dir
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        subprocess.run(["git", "init"], cwd=self.repo_dir, capture_output=True)  # noqa: PLW1510
        subprocess.run(  # noqa: PLW1510
            ["git", "config", "user.email", "test@example.com"], cwd=self.repo_dir
        )
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=self.repo_dir)  # noqa: PLW1510

        # Initialize tasks
        self.tasks_py = os.path.join(os.getcwd(), "tasks.py")
        import sys

        subprocess.run(  # noqa: PLW1510
            [sys.executable, self.tasks_py, "init"],
            cwd=self.repo_dir,
            capture_output=True,
        )
        # The fixture's store predates the version contract, so seed the current
        # version by hand: the CLI must never stamp an old store on its own.
        with open(os.path.join(self.dev_tasks_dir, "config.yaml"), "w") as handle:
            json.dump({"store_version": 1}, handle)

    def test_corrupted_meta_json_does_not_crash_cli(self):
        # Create a task
        import sys

        res = subprocess.run(  # noqa: PLW1510
            [
                sys.executable,
                self.tasks_py,
                "--dev",
                "-j",
                "create",
                "Valid Task Title",
                "--type",
                "task",
                "--story",
                "As a user I want to have a robust task manager",
                "--tech",
                "Technical details about robustness and error handling",
                "--criteria",
                "Acceptance criteria 1 must be satisfied by implementation",
                "--plan",
                "1. Implementation step one should be executed first",
            ],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        # Corrupt the meta.json of the new task
        task_folder = json.loads(res.stdout)["data"]["path"]
        meta_path = os.path.join(self.repo_dir, task_folder, "meta.json")

        with open(meta_path, "w") as f:
            f.write("{ invalid json")

        # Run any tasks command, e.g., list
        import sys

        res = subprocess.run(  # noqa: PLW1510
            [sys.executable, self.tasks_py, "--dev", "-j", "list"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )

        # Should NOT crash (returncode 0)
        self.assertEqual(
            res.returncode, 0, f"CLI crashed with corrupted meta.json: {res.stderr}"
        )

    def test_empty_meta_json_does_not_crash_cli(self):
        # Create a task
        import sys

        res = subprocess.run(  # noqa: PLW1510
            [
                sys.executable,
                self.tasks_py,
                "--dev",
                "-j",
                "create",
                "Another Task Title",
                "--type",
                "task",
                "--story",
                "As a user I want to have a robust task manager",
                "--tech",
                "Technical details about robustness and error handling",
                "--criteria",
                "Acceptance criteria 1 must be satisfied by implementation",
                "--plan",
                "1. Implementation step one should be executed first",
            ],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

        # Corrupt the meta.json of the new task (make it empty)
        task_folder = json.loads(res.stdout)["data"]["path"]
        meta_path = os.path.join(self.repo_dir, task_folder, "meta.json")

        with open(meta_path, "w") as f:
            f.write("")

        # Run any tasks command, e.g., list
        import sys

        res = subprocess.run(  # noqa: PLW1510
            [sys.executable, self.tasks_py, "--dev", "-j", "list"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )

        # Should NOT crash
        self.assertEqual(
            res.returncode, 0, f"CLI crashed with empty meta.json: {res.stderr}"
        )
