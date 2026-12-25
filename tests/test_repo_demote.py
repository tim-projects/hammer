import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import repo


class FakeTasksCLI:
    def __init__(self, path, state):
        self.path = path
        self.state = state
        self.moves = []
        self.logs = []
        self.git = SimpleNamespace(
            worktrees=SimpleNamespace(get_worktree_path=lambda _task_id: None)
        )

    def find_task(self, _task_id):
        return self.path, self.state

    def move(self, task_id, target_state):
        self.moves.append((task_id, target_state))

    def log(self, message):
        self.logs.append(message)


class TestRepoDemote(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.task_path = os.path.join(self.temp.name, "42-task-example")
        os.makedirs(self.task_path)
        self.meta_path = os.path.join(self.task_path, "meta.json")
        with open(self.meta_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "Id": 42,
                    "Ti": "Example",
                    "Ty": "task",
                    "St": "PROGRESSING",
                    "Br": "42-task-example",
                    "Rc": "PASSED",
                    "Reviewed": True,
                },
                handle,
                indent=2,
            )

    def test_demote_to_current_state_preserves_metadata_bytes(self):
        with open(self.meta_path, "rb") as handle:
            original = handle.read()
        original_mtime = os.stat(self.meta_path).st_mtime_ns
        cli = FakeTasksCLI(self.task_path, "PROGRESSING")

        with (
            patch.object(repo, "TasksCLI", return_value=cli),
            patch.object(repo, "branch_exists", return_value=False),
        ):
            repo.cmd_demote("42", "PROGRESSING")

        with open(self.meta_path, "rb") as handle:
            self.assertEqual(handle.read(), original)
        self.assertEqual(os.stat(self.meta_path).st_mtime_ns, original_mtime)
        self.assertEqual(cli.moves, [])
        self.assertIn("You are already on PROGRESSING", cli.logs)

    def test_real_demotion_clears_and_rewrites_metadata(self):
        cli = FakeTasksCLI(self.task_path, "STAGING")

        with (
            patch.object(repo, "TasksCLI", return_value=cli),
            patch.object(repo, "branch_exists", return_value=False),
        ):
            repo.cmd_demote("42", "PROGRESSING")

        with open(self.meta_path, encoding="utf-8") as handle:
            metadata = json.load(handle)
        self.assertEqual(cli.moves, [("42", "PROGRESSING")])
        self.assertEqual(metadata["Rc"], "")
        self.assertEqual(metadata["Reviewed"], True)
        self.assertEqual(metadata["St"], "PROGRESSING")


if __name__ == "__main__":
    unittest.main()
