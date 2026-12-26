"""User-level regression coverage for task 723's demote no-op fix.

Verifies, through the public ``repo.cmd_demote`` entry point, that demoting a
task to its own state is a true no-op: task state, Rc, and the metadata file
bytes/mtime stay untouched, unrelated task records are not touched, and a real
demotion still performs the state and evidence transition. No implementation
internals are relied on -- only file bytes, mtime, and the recorded moves.
"""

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


def write_meta(path, state, rc="PASSED", reviewed=True):
    os.makedirs(path, exist_ok=True)
    meta_path = os.path.join(path, "meta.json")
    with open(meta_path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "Id": 42,
                "Ti": "Example",
                "Ty": "task",
                "St": state,
                "Br": os.path.basename(path),
                "Rc": rc,
                "Reviewed": reviewed,
            },
            handle,
            indent=2,
        )
    return meta_path


class TestRepoDemoteNoOp(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.task_path = os.path.join(self.temp.name, "42-task-example")
        self.meta_path = write_meta(self.task_path, "PROGRESSING")

    def _run_no_op(self):
        cli = FakeTasksCLI(self.task_path, "PROGRESSING")
        with (
            patch.object(repo, "TasksCLI", return_value=cli),
            patch.object(repo, "branch_exists", return_value=False),
        ):
            repo.cmd_demote("42", "PROGRESSING")
        return cli

    def test_no_op_demote_preserves_state_rc_and_metadata_bytes(self):
        with open(self.meta_path, "rb") as handle:
            original = handle.read()
        original_mtime = os.stat(self.meta_path).st_mtime_ns
        original_meta = json.loads(original)

        cli = self._run_no_op()

        with open(self.meta_path, "rb") as handle:
            actual = handle.read()
        self.assertEqual(actual, original)
        self.assertEqual(os.stat(self.meta_path).st_mtime_ns, original_mtime)
        meta = json.loads(actual)
        self.assertEqual(meta["St"], original_meta["St"])
        self.assertEqual(meta["Rc"], original_meta["Rc"])
        self.assertEqual(meta["Reviewed"], original_meta["Reviewed"])
        self.assertEqual(cli.moves, [])
        self.assertIn("You are already on PROGRESSING", cli.logs)

    def test_no_op_demote_leaves_unrelated_task_record_untouched(self):
        other_path = os.path.join(self.temp.name, "99-task-other")
        other_meta = write_meta(other_path, "STAGING", rc="PENDING")
        with open(other_meta, "rb") as handle:
            other_original = handle.read()
        other_mtime = os.stat(other_meta).st_mtime_ns

        self._run_no_op()

        with open(other_meta, "rb") as handle:
            self.assertEqual(handle.read(), other_original)
        self.assertEqual(os.stat(other_meta).st_mtime_ns, other_mtime)

    def test_real_demotion_transitions_state_and_clears_rc(self):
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
        self.assertEqual(metadata["St"], "PROGRESSING")
        self.assertEqual(metadata["Reviewed"], True)


if __name__ == "__main__":
    unittest.main()
