"""Focused regressions for stage-specific task worktree relocation."""

import os
import shutil
import subprocess
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor

from tasks_ai.cli_errors import PipelineDirtyWorktree, PipelineWorktreeConflict
from tasks_ai.git_service import GitService


def git(*args, cwd, check=True):
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=check
    )


class StageWorktreeRelocationTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="stage_worktree_")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        git("config", "commit.gpgsign", "false", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("base\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def context(self):
        return types.SimpleNamespace(
            repo_root=self.repo,
            main_repo_root=self.repo,
            tasks_path=self.repo,
            dev=True,
        )

    def service(self):
        return GitService(self.context())

    def create_task(self, task_id, commit=True):
        branch = f"{task_id}-PROGRESSING"
        git("checkout", "-b", branch, cwd=self.repo)
        if commit:
            with open(os.path.join(self.repo, "task.txt"), "w", encoding="utf-8") as f:
                f.write(f"task {task_id}\n")
            git("add", "task.txt", cwd=self.repo)
            git("commit", "-m", "task work", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        path = os.path.join(self.repo, ".task-worktrees", branch)
        git("worktree", "add", path, branch, cwd=self.repo)
        return branch, path

    def task(self, task_id, branch):
        return types.SimpleNamespace(metadata={"Id": task_id, "Br": branch})

    def worktree(self, path):
        result = git("worktree", "list", "--porcelain", cwd=self.repo, check=False)
        for block in result.stdout.split("\n\n"):
            fields = dict(
                line.split(" ", 1) for line in block.splitlines() if " " in line
            )
            if fields.get("worktree") == path:
                return fields.get("branch", "").removeprefix("refs/heads/")
        return None

    def test_first_entry_to_progressing_does_not_require_existing_worktree(self):
        task = self.task(700, "700-PROGRESSING")

        self.service().promote_task(task, "PROGRESSING", current_state="READY")

        self.assertIsNone(self.service().worktrees.get_worktree_path(700))

    def test_promotion_relocates_and_synchronizes_metadata(self):
        branch, old_path = self.create_task(700)
        service = self.service()
        task = self.task(700, branch)

        service.promote_task(task, "TESTING")

        new_path = os.path.join(self.repo, ".task-worktrees", "700-TESTING")
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.isdir(new_path))
        self.assertEqual(self.worktree(new_path), "700-TESTING")
        self.assertEqual(task.metadata["Wb"], "700-TESTING")
        self.assertEqual(task.metadata["Wp"], new_path)

    def test_done_merges_active_stage_and_relocates(self):
        branch, _ = self.create_task(711)
        service = self.service()
        task = self.task(711, branch)
        service.promote_task(task, "TESTING")
        testing_path = os.path.join(self.repo, ".task-worktrees", "711-TESTING")
        with open(os.path.join(testing_path, "later.txt"), "w", encoding="utf-8") as f:
            f.write("later work\n")
        git("add", "later.txt", cwd=testing_path)
        git("commit", "-m", "later work", cwd=testing_path)
        service.promote_task(task, "REVIEW")
        service.promote_task(task, "STAGING")

        service.promote_task(task, "DONE")

        done_path = os.path.join(self.repo, ".task-worktrees", "711-DONE")
        self.assertTrue(os.path.isdir(done_path))
        self.assertEqual(self.worktree(done_path), "711-DONE")
        self.assertEqual(task.metadata["Wb"], "711-DONE")
        self.assertEqual(task.metadata["Wp"], done_path)
        self.assertEqual(
            git("show", "main:later.txt", cwd=self.repo).stdout, "later work\n"
        )

    def test_demotion_relocates_to_target_stage(self):
        branch, _ = self.create_task(701)
        service = self.service()
        task = self.task(701, branch)
        service.promote_task(task, "TESTING")
        service.promote_task(task, "REVIEW")

        service.demote_task(task, "TESTING")

        new_path = os.path.join(self.repo, ".task-worktrees", "701-TESTING")
        self.assertTrue(os.path.isdir(new_path))
        self.assertEqual(self.worktree(new_path), "701-TESTING")
        self.assertEqual(task.metadata["Wb"], "701-TESTING")
        self.assertEqual(task.metadata["Wp"], new_path)

    def test_dirty_worktree_fails_without_path_branch_content_or_index_change(self):
        branch, path = self.create_task(702)
        service = self.service()
        task = self.task(702, branch)
        pending = os.path.join(path, "pending.txt")
        with open(pending, "w", encoding="utf-8") as f:
            f.write("pending\n")
        before = git("status", "--porcelain=v2", cwd=path).stdout
        index = git("write-tree", cwd=path).stdout

        with self.assertRaises(PipelineDirtyWorktree):
            service.promote_task(task, "TESTING")

        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.worktree(path), branch)
        self.assertEqual(git("status", "--porcelain=v2", cwd=path).stdout, before)
        self.assertEqual(git("write-tree", cwd=path).stdout, index)
        with open(pending, encoding="utf-8") as f:
            self.assertEqual(f.read(), "pending\n")

    def test_conflicting_target_path_fails_before_any_mutation(self):
        branch, path = self.create_task(703)
        service = self.service()
        task = self.task(703, branch)
        target = os.path.join(self.repo, ".task-worktrees", "703-TESTING")
        os.makedirs(target)
        with open(os.path.join(target, "keep.txt"), "w", encoding="utf-8") as f:
            f.write("keep\n")
        refs_before = git(
            "for-each-ref", "--format=%(refname) %(objectname)", cwd=self.repo
        ).stdout

        with self.assertRaises(PipelineWorktreeConflict):
            service.promote_task(task, "TESTING")

        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.worktree(path), branch)
        self.assertTrue(os.path.isdir(target))
        with open(os.path.join(target, "keep.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "keep\n")
        self.assertEqual(
            git(
                "for-each-ref", "--format=%(refname) %(objectname)", cwd=self.repo
            ).stdout,
            refs_before,
        )

    def test_concurrent_tasks_keep_separate_stage_worktrees(self):
        branch_a, path_a = self.create_task(704)
        branch_b, path_b = self.create_task(705)
        service_a = self.service()
        service_b = GitService(self.context())

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    service_a.promote_task, self.task(704, branch_a), "TESTING"
                ),
                executor.submit(
                    service_b.promote_task, self.task(705, branch_b), "TESTING"
                ),
            ]
            for future in futures:
                future.result()

        path_a = os.path.join(self.repo, ".task-worktrees", "704-TESTING")
        path_b = os.path.join(self.repo, ".task-worktrees", "705-TESTING")
        self.assertEqual(self.worktree(path_a), "704-TESTING")
        self.assertEqual(self.worktree(path_b), "705-TESTING")

    def test_cleanup_preserves_active_worktree_and_removes_verified_merged_one(self):
        branch_a, path_a = self.create_task(706)
        _, path_b = self.create_task(707)
        git("merge", branch_a, cwd=self.repo, check=True)
        git("checkout", "main", cwd=self.repo)
        service = self.service()

        self.assertTrue(service.worktrees.remove_task_worktree(706, force=False))
        self.assertFalse(os.path.exists(path_a))
        self.assertTrue(os.path.exists(path_b))

    def test_cleanup_preserves_active_task_worktree(self):
        from tasks_ai.commands import cleanup

        branch_a, path_a = self.create_task(709)
        git("merge", branch_a, cwd=self.repo, check=True)
        git("checkout", "main", cwd=self.repo)
        service = self.service()
        removed = []
        cli = types.SimpleNamespace(
            git=service,
            context=self.context(),
            as_json=False,
            find_task=lambda task_id: (None, "PROGRESSING"),
            console=lambda *args: removed.append(args),
            log=lambda *args: None,
            finish=lambda payload: None,
        )

        cleanup.run(cli)

        self.assertTrue(os.path.exists(path_a))
        self.assertNotIn(("worktree", "removed", branch_a), removed)

    def test_doctor_and_guard_detect_stale_directory(self):
        service = self.service()
        _, path = self.create_task(708)
        drifted = os.path.join(self.repo, ".task-worktrees", "708-DRIFTED")
        git("worktree", "move", path, drifted, cwd=self.repo)
        findings = service.worktrees.audit_worktrees()
        self.assertIn("GUARD_WORKTREE_PATH_DRIFT", [item[0] for item in findings])


if __name__ == "__main__":
    unittest.main()
