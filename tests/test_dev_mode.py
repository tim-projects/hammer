import json
import os
import subprocess
import unittest

from hammer_test_base import HammerTestBase, ensure_dev_repo


class TestDevMode(HammerTestBase):
    def test_dev_mode_uses_an_isolated_task_worktree(self):
        result = self.run_tasks(
            [
                "create",
                "Dev Review Diff Title",
                "--story",
                "Sufficiently long story content here...",
                "--tech",
                "Sufficiently long technical description here...",
                "--criteria",
                "- [ ] Sufficiently long acceptance criteria here...",
                "--plan",
                "1. Create task. 2. Move to PROGRESSING. 3. Verify the isolated worktree.",
            ]
        )
        data = json.loads(result.stdout)
        task_id = str(data["data"]["id"])
        self.run_tasks(
            ["modify", task_id, "--research", "Read the vNext worktree contract."]
        )
        self.run_tasks(["move", task_id, "READY"])
        self.run_tasks(["move", task_id, "PROGRESSING"])

        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        worktree = os.path.join(dev_repo, ".task-worktrees", f"{task_id}-PROGRESSING")
        self.assertTrue(os.path.isdir(worktree))
        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=worktree,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.assertEqual(f"{task_id}-PROGRESSING", branch)
        self.assertNotEqual(
            f"{task_id}-PROGRESSING",
            subprocess.run(
                ["git", "branch", "--show-current"],
                cwd=self.repo_path,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip(),
        )


if __name__ == "__main__":
    unittest.main()
