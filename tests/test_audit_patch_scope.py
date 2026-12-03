import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

from tasks_ai.audit import generate_file_patches


class AuditPatchScopeTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="audit_patch_scope_")
        self.repo = os.path.join(self.root, "repo")
        self.tasks = os.path.join(self.repo, ".tasks")
        os.makedirs(os.path.join(self.tasks, "progressing", "42-task-example"))
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo, check=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.repo,
            check=False,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"], cwd=self.repo, check=False
        )
        with open(os.path.join(self.repo, "base.txt"), "w") as handle:
            handle.write("base\n")
        subprocess.run(["git", "add", "base.txt"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "base"], cwd=self.repo, check=True)

    def tearDown(self):
        subprocess.run(["rm", "-rf", self.root], check=False)

    def cli(self):
        class Result:
            stdout = ""
            stderr = ""
            returncode = 0

        def run(args, cwd=None, check=False):
            result = Result()
            completed = subprocess.run(
                ["git", *args],
                cwd=cwd or self.repo,
                capture_output=True,
                text=True,
                check=False,
            )
            result.stdout = completed.stdout
            result.stderr = completed.stderr
            result.returncode = completed.returncode
            return result

        return SimpleNamespace(
            root=self.repo,
            tasks_path=self.tasks,
            context=SimpleNamespace(main_repo_root=self.repo),
            git=SimpleNamespace(
                run=run,
                get_default_branch=lambda: "main",
            ),
            log=lambda message: None,
        )

    def test_branch_change_creates_exact_file_patch(self):
        subprocess.run(
            ["git", "checkout", "-b", "42-PROGRESSING"], cwd=self.repo, check=True
        )
        with open(os.path.join(self.repo, "feature.py"), "w") as handle:
            handle.write("feature = True\n")
        subprocess.run(["git", "add", "feature.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "feature"], cwd=self.repo, check=True)
        subprocess.run(["git", "checkout", "main"], cwd=self.repo, check=True)

        patches_dir = os.path.join(self.tasks, "review", "42", "patches")
        patches = generate_file_patches(
            self.cli(),
            "42",
            os.path.join(self.tasks, "progressing", "42-task-example"),
            "42-PROGRESSING",
            patches_dir=patches_dir,
        )

        self.assertEqual(["feature.py"], [patch["file"] for patch in patches])
        expected = subprocess.run(
            ["git", "diff", "main..42-PROGRESSING", "--", "feature.py"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        with open(patches[0]["patch_path"]) as handle:
            self.assertEqual(expected, handle.read())

    def test_task_store_only_change_does_not_create_patch(self):
        record = os.path.join(self.tasks, "progressing", "42-task-example", "meta.json")
        with open(record, "w") as handle:
            handle.write('{"Id": 42}\n')
        subprocess.run(["git", "init", "-b", "tasks"], cwd=self.tasks, check=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.tasks,
            check=False,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"], cwd=self.tasks, check=False
        )
        subprocess.run(["git", "add", "-f", "."], cwd=self.tasks, check=True)
        subprocess.run(
            ["git", "commit", "-m", "task record"], cwd=self.tasks, check=True
        )

        patches_dir = os.path.join(self.tasks, "review", "42", "patches")
        patches = generate_file_patches(
            self.cli(), "42", os.path.dirname(record), "main", patches_dir=patches_dir
        )

        self.assertEqual(patches, [])
        self.assertFalse(os.path.exists(patches_dir) and os.listdir(patches_dir))

    def test_empty_branch_diff_does_not_create_fabricated_patch(self):
        patches_dir = os.path.join(self.tasks, "review", "42", "patches")
        patches = generate_file_patches(
            self.cli(),
            "42",
            os.path.join(self.tasks, "progressing", "42-task-example"),
            "main",
            patches_dir=patches_dir,
        )

        self.assertEqual(patches, [])
        self.assertFalse(os.path.exists(patches_dir) and os.listdir(patches_dir))


if __name__ == "__main__":
    unittest.main()
