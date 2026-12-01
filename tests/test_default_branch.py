"""User tests for task 342: gates and sync must resolve the actual default
branch instead of assuming 'main'.

Two things are verified end to end:
  - a repo whose default branch is 'main' promotes through the whole pipeline
  - a repo without canonical main fails with an actionable error
"""

import json
import os
import shutil
import subprocess
import tempfile
import types
import unittest


def git(args, cwd, check=False):
    return subprocess.run(
        ["git"] + args, cwd=cwd, capture_output=True, text=True, check=check
    )


RESEARCH = (
    "Read tasks_ai/pipeline_hooks.py ResearchGateHook, tasks_ai/pipeline.py "
    "transition rules and this suite before driving the task."
)


def _make_test_root():
    """Create the test repo outside /tmp (validate_path short-circuits there)."""
    try:
        return tempfile.mkdtemp(prefix="default_branch_test_", dir="/var/tmp")
    except OSError as exc:
        raise unittest.SkipTest(f"no writable non-/tmp temp dir (/var/tmp): {exc}")


class CanonicalRepoTestBase(unittest.TestCase):
    """A hammer repo whose canonical default branch is 'main'."""

    default_branch = "main"

    def setUp(self):
        self.test_dir = _make_test_root()
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        git(["init", "-b", self.default_branch], self.repo_dir)
        git(["config", "user.email", "test@example.com"], self.repo_dir)
        git(["config", "user.name", "Test User"], self.repo_dir)
        git(["config", "commit.gpgsign", "false"], self.repo_dir)
        with open(os.path.join(self.repo_dir, "README.md"), "w") as f:
            f.write("# Default Branch Test Repo")
        git(["add", "README.md"], self.repo_dir)
        git(["commit", "-m", "Initial commit"], self.repo_dir)

        remote_dir = os.path.join(self.test_dir, "remote.git")
        git(["init", "--bare", remote_dir], self.repo_dir)
        git(["remote", "add", "origin", remote_dir], self.repo_dir)
        git(["push", "-u", "origin", self.default_branch], self.repo_dir)

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.script_path = os.path.abspath(os.path.join(self.repo_dir, "hammer"))
        os.symlink(os.path.join(project_root, "hammer"), self.script_path)
        git(["add", "hammer"], self.repo_dir)
        git(["commit", "-m", "Add hammer"], self.repo_dir)
        git(["push", "origin", self.default_branch], self.repo_dir)

        tasks_dir = os.path.join(self.repo_dir, ".tasks")
        os.makedirs(tasks_dir, exist_ok=True)
        with open(os.path.join(tasks_dir, "config.yaml"), "w") as f:
            json.dump(
                {
                    "repo": {
                        "lint": "noop",
                        "test": "noop",
                        "type_check": "noop",
                        "format": "noop",
                        "skip_push": True,
                    },
                    "store_version": 1,
                },
                f,
            )

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def run_cmd(self, args, cwd=None):
        result = subprocess.run(  # noqa: PLW1510
            [self.script_path, "tasks", "-j"] + args,
            cwd=cwd or self.repo_dir,
            capture_output=True,
            text=True,
        )
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            return {
                "success": False,
                "error": "JSON Decode Error",
                "stdout": result.stdout,
                "stderr": result.stderr,
            }

    def create_task(self, title="Canonical Main Pipeline Under Verification"):
        res = self.run_cmd(
            [
                "create",
                title,
                "--story",
                "As a user on a main-named repo I need the pipeline to resolve the real default branch.",
                "--tech",
                "Gates, sync and merge paths must not hardcode main.",
                "--criteria",
                "Promotion succeeds on a repo whose default branch is main.",
                "--plan",
                "1. Create task. 2. Promote. 3. Verify merges landed on main.",
            ]
        )
        self.assertTrue(res["success"], f"create failed: {res}")
        return res["data"]

    def complete_criteria(self, task_file):
        for state in (
            "backlog",
            "ready",
            "progressing",
            "testing",
            "review",
            "staging",
            "done",
            "archived",
        ):
            criteria = os.path.join(
                self.repo_dir, ".tasks", state, task_file, "criteria.md"
            )
            if os.path.exists(criteria):
                with open(criteria) as f:
                    content = f.read()
                with open(criteria, "w") as f:
                    f.write(content.replace("- [ ]", "- [x]"))

    def promote(self, data):
        """Drive a task with real commits through the full promotion chain."""
        task_file = data["file"]
        task_id = str(data["id"])
        worktree_path = data.get("worktree") or os.path.join(
            self.repo_dir, ".task-worktrees", data["branch"]
        )

        self.assertTrue(
            self.run_cmd(["modify", task_file, "--research", RESEARCH])["success"],
            "research record failed",
        )
        ready = self.run_cmd(["move", task_file, "READY"])
        self.assertTrue(ready["success"], f"move READY failed: {ready}")
        progressing = self.run_cmd(["move", task_file, "PROGRESSING"])
        self.assertTrue(
            progressing["success"], f"move PROGRESSING failed: {progressing}"
        )

        with open(os.path.join(worktree_path, "feature.py"), "w") as f:
            f.write("def feature():\n    return True\n")
        git(["add", "feature.py"], worktree_path)
        git(["commit", "-m", "Add feature"], worktree_path)

        self.assertTrue(
            self.run_cmd(["checkpoint", task_file])["success"], "checkpoint failed"
        )

        self.complete_criteria(task_file)
        testing = self.run_cmd(["move", task_file, "TESTING"])
        self.assertTrue(testing["success"], f"move TESTING failed: {testing}")

        self.assertTrue(
            self.run_cmd(["move", task_file, "REVIEW"])["success"],
            "move REVIEW failed",
        )

        res = self.run_cmd(["audit", task_file])
        self.assertTrue(res["success"], f"audit failed: {res}")
        while True:
            res = self.run_cmd(["review", task_file])
            self.assertTrue(res["success"], f"review failed: {res}")
            if not res["data"]["remaining"]:
                break
        for args in (
            [
                "modify",
                task_file,
                "--reviewed",
                "Read every patch and confirmed the changes are scoped.",
            ],
            ["verify", task_file, "--proof", "Reviewed patches and criteria."],
            ["modify", task_file, "--regression-check"],
        ):
            res = self.run_cmd(args)
            self.assertTrue(res["success"], f"{args} failed: {res}")

        for state in ("STAGING", "DONE", "ARCHIVED"):
            self.complete_criteria(task_file)
            res = self.run_cmd(
                ["move", task_file, state] + (["-y"] if state == "ARCHIVED" else [])
            )
            self.assertTrue(res["success"], f"move {state} failed: {res}")

        return task_id


class TestCanonicalNamedRepo(CanonicalRepoTestBase):
    def test_promotion_resolves_main(self):
        """create -> move -> checkpoint -> gate -> merge works on a main repo."""
        data = self.create_task()
        self.promote(data)

        # The promotion merges landed on canonical main.
        merged = subprocess.run(  # noqa: PLW1510
            ["git", "log", "--merges", "--oneline", "main"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        ).stdout
        self.assertIn("into main", merged, f"no promotion merge on main: {merged}")
        self.assertIn(
            data["branch"], merged, f"task branch not merged into main: {merged}"
        )

    def test_worktree_sync_merges_main(self):
        """The PROGRESSING sync hook merges canonical main into the worktree."""
        data = self.create_task()
        task_file = data["file"]
        main_tip = git(["rev-parse", "main"], self.repo_dir).stdout.strip()

        self.assertTrue(
            self.run_cmd(["modify", task_file, "--research", RESEARCH])["success"],
            "research record failed",
        )
        ready = self.run_cmd(["move", task_file, "READY"])
        self.assertTrue(ready["success"], f"move READY failed: {ready}")
        progressing = self.run_cmd(["move", task_file, "PROGRESSING"])
        self.assertTrue(
            progressing["success"], f"move PROGRESSING failed: {progressing}"
        )

        worktree_path = os.path.join(self.repo_dir, ".task-worktrees", data["branch"])
        merged = subprocess.run(  # noqa: PLW1510
            ["git", "merge-base", "--is-ancestor", main_tip, "HEAD"],
            cwd=worktree_path,
            capture_output=True,
            text=True,
        )
        self.assertEqual(merged.returncode, 0, "main tip not merged into the worktree")


class TestNoDefaultBranch(CanonicalRepoTestBase):
    default_branch = "trunk"

    def test_promotion_fails_with_actionable_error(self):
        """A repository without canonical main fails before artifact generation."""
        data = self.create_task()
        task_file = data["file"]

        self.assertTrue(
            self.run_cmd(["modify", task_file, "--research", RESEARCH])["success"],
            "research record failed",
        )
        ready = self.run_cmd(["move", task_file, "READY"])
        self.assertTrue(ready["success"], f"move READY failed: {ready}")
        progressing = self.run_cmd(["move", task_file, "PROGRESSING"])
        self.assertTrue(
            progressing["success"], f"move PROGRESSING failed: {progressing}"
        )

        worktree_path = os.path.join(self.repo_dir, ".task-worktrees", data["branch"])
        with open(os.path.join(worktree_path, "feature.py"), "w") as f:
            f.write("def feature():\n    return True\n")
        git(["add", "feature.py"], worktree_path)
        git(["commit", "-m", "Add feature"], worktree_path)

        self.complete_criteria(task_file)
        testing = self.run_cmd(["move", task_file, "TESTING"])
        self.assertTrue(testing["success"], f"move TESTING failed: {testing}")

        review = self.run_cmd(["move", task_file, "REVIEW"])
        self.assertFalse(review["success"], f"REVIEW unexpectedly succeeded: {review}")
        self.assertIn("canonical", (review.get("error") or "").lower())
        self.assertNotIn("Not a valid object name", json.dumps(review))


class TestGetDefaultBranch(unittest.TestCase):
    def setUp(self):
        self.test_dir = _make_test_root()
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        git(["init", "-b", "main"], self.repo_dir)
        git(["config", "user.email", "test@example.com"], self.repo_dir)
        git(["config", "user.name", "Test User"], self.repo_dir)
        with open(os.path.join(self.repo_dir, "README.md"), "w") as f:
            f.write("# probe repo")
        git(["add", "README.md"], self.repo_dir)
        git(["commit", "-m", "Initial commit"], self.repo_dir)

        from tasks_ai.git_service import GitService

        context = types.SimpleNamespace(
            repo_root=self.repo_dir, main_repo_root=self.repo_dir, dev=False
        )
        self.git = GitService(context)

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_returns_canonical_main_when_present(self):
        self.assertEqual(self.git.get_default_branch(), "main")

    def test_ignores_unsupported_master_branch(self):
        git(["checkout", "-b", "master"], self.repo_dir)
        git(["branch", "-D", "main"], self.repo_dir, check=True)
        self.assertIsNone(self.git.get_default_branch())

    def test_returns_none_when_neither_exists(self):
        git(["checkout", "-b", "trunk"], self.repo_dir)
        git(["branch", "-D", "main"], self.repo_dir, check=True)
        self.assertIsNone(self.git.get_default_branch())

    def test_is_merged_false_without_default_branch(self):
        git(["checkout", "-b", "trunk"], self.repo_dir)
        git(["branch", "-D", "main"], self.repo_dir, check=True)
        self.assertFalse(self.git.is_merged("trunk"))


class TestCanonicalDefaultBranchSource(unittest.TestCase):
    def test_runtime_sources_do_not_resolve_legacy_default_branches(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        files = [
            "tasks_ai/git_service.py",
            "tasks_ai/pipeline.py",
            "tasks_ai/commands/move.py",
            "tasks_ai/worktree_manager.py",
            "tasks_ai/commands/cleanup.py",
            "tasks_ai/pipeline_hooks.py",
            "tasks_ai/utils.py",
            "repo.py",
        ]
        for rel in files:
            with open(os.path.join(root, rel)) as handle:
                body = handle.read()
            self.assertNotIn("master", body, f"{rel} still resolves master")
            self.assertNotIn(
                "refs/remotes/origin/HEAD",
                body,
                f"{rel} still uses origin/HEAD",
            )


if __name__ == "__main__":
    unittest.main()
