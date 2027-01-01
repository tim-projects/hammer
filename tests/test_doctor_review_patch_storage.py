"""Doctor must not treat canonical review patch storage as task records."""

import os
import tempfile
import unittest
from types import SimpleNamespace

from tasks_ai.commands.doctor import run


class FakeWorktrees:
    def list_worktrees(self):
        return []

    def managed_worktrees(self):
        return []


class FakeGit:
    def __init__(self, root):
        self.root = root
        self.worktrees = FakeWorktrees()

    def get_default_branch(self):
        return "main"

    def run(self, *args, **kwargs):
        raise AssertionError("doctor should not inspect git for patch storage")


class FakeCLI:
    def __init__(self, root):
        self.root = root
        self.tasks_path = root
        self.context = SimpleNamespace(main_repo_root=root, repo_root=root)
        self.dev = False
        self.git = FakeGit(root)
        self.messages = FakeMessages()

    def error(self, code, **kwargs):
        raise AssertionError(f"doctor rejected canonical patch storage: {code}")

    def log(self, message):
        pass

    def console(self, *args):
        pass

    def finish(self, data):
        self.finished = data


class FakeMessages:
    def get_hint(self, *args, **kwargs):
        return ""


class DoctorReviewPatchStorageTest(unittest.TestCase):
    def test_numeric_review_patch_directory_is_not_a_record(self):
        with tempfile.TemporaryDirectory() as root:
            review = os.path.join(root, "review")
            os.makedirs(os.path.join(review, "42", "patches"))
            with open(
                os.path.join(review, "42", "patches", "feature.py.patch"), "w"
            ) as handle:
                handle.write("diff\n")
            cli = FakeCLI(root)
            run(cli)
            self.assertEqual(
                [],
                [
                    bug
                    for bug in cli.finished["bugs"]
                    if bug.get("code") != "GUARD_UNAVAILABLE"
                ],
            )


if __name__ == "__main__":
    unittest.main()
