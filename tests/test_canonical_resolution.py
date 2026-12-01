import os
import shutil
import subprocess
import tempfile
import types
import unittest
from unittest.mock import patch

from tasks_ai.cli_errors import (
    PipelineBranchMissing,
    PipelineMergeConflict,
    PipelinePushError,
    TaskMetadataInvalid,
)
from tasks_ai.git_service import GitService
from tasks_ai.review_paths import review_audit_path, review_patch_dir
from tasks_ai.utils import require_task_metadata


def git(*args, cwd, check=True):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result


class CanonicalResolutionTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="canonical_resolution_")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("base\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)
        context = types.SimpleNamespace(
            repo_root=self.repo,
            main_repo_root=self.repo,
            tasks_path=os.path.join(self.repo, ".tasks"),
            dev=False,
        )
        self.git = GitService(context)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_default_branch_is_only_canonical_main(self):
        self.assertEqual(self.git.get_default_branch(), "main")

        git("branch", "master", cwd=self.repo)
        self.assertEqual(self.git.get_default_branch(), "main")

    def test_unsupported_master_only_repository_has_no_default_branch(self):
        git("checkout", "-b", "master", cwd=self.repo)
        git("branch", "-D", "main", cwd=self.repo)
        self.assertIsNone(self.git.get_default_branch())

    def test_task_identity_and_artifacts_use_canonical_metadata(self):
        task_path = os.path.join(
            self.git.context.tasks_path, "review", "42-task-example"
        )
        os.makedirs(task_path)
        with open(os.path.join(task_path, "meta.json"), "w", encoding="utf-8") as f:
            f.write('{"Id": 42, "Br": "42-PROGRESSING"}')

        self.assertEqual(
            review_patch_dir(self.git.context, task_path),
            os.path.join(self.git.context.tasks_path, "review", "42", "patches"),
        )
        self.assertEqual(
            review_audit_path(self.git.context, task_path),
            os.path.join(self.git.context.tasks_path, "review", "42.audit"),
        )

    def test_missing_task_metadata_fails_instead_of_using_filename_aliases(self):
        task = types.SimpleNamespace(metadata={"Id": 42})
        with self.assertRaises(TaskMetadataInvalid) as caught:
            require_task_metadata(task, "Br")
        self.assertEqual(caught.exception.field, "Br")

    def test_remote_target_falls_back_to_canonical_local_target(self):
        git("checkout", "-b", "42-PROGRESSING", cwd=self.repo)
        with open(os.path.join(self.repo, "feature.py"), "w", encoding="utf-8") as f:
            f.write("feature = True\n")
        git("add", "feature.py", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("merge", "--ff-only", "42-PROGRESSING", cwd=self.repo)

        self.assertTrue(self.git.is_merged("42-PROGRESSING", "main"))

    def test_missing_merge_refs_fail_closed(self):
        with self.assertRaises(PipelineBranchMissing):
            self.git.merge_branches("missing", "main")

    def test_failed_merge_fails_closed(self):
        git("checkout", "-b", "conflict", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("task side\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "task side", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("main side\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "main side", cwd=self.repo)

        with (
            patch.object(self.git, "guard_branch", return_value=[]),
            self.assertRaises(PipelineMergeConflict),
        ):
            self.git.merge_branches("conflict", "main")

    def test_unavailable_remote_fails_closed_for_default_branch_publication(self):
        git("checkout", "-b", "42-PROGRESSING", cwd=self.repo)
        with open(os.path.join(self.repo, "feature.py"), "w", encoding="utf-8") as f:
            f.write("feature = True\n")
        git("add", "feature.py", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)

        with (
            patch.object(self.git, "guard_branch", return_value=[]),
            self.assertRaises(PipelinePushError) as caught,
        ):
            self.git.merge_branches("42-PROGRESSING", "main", yes=True)
        self.assertIn("origin", caught.exception.stderr)


class ResolutionFallbackAllowlistTest(unittest.TestCase):
    FORBIDDEN = (
        "refs/remotes/origin/HEAD",
        '["main", "master"]',
        "fallback_base",
        "legacy_patches_dir",
        "legacy_reviews_path",
        'metadata.get("Br") or',
        'metadata.get("Id") or',
        "or parse_filename",
        "or str(task_id)",
    )
    FILES = (
        "repo.py",
        "tasks_ai/cli.py",
        "tasks_ai/commands/audit.py",
        "tasks_ai/commands/current.py",
        "tasks_ai/commands/list.py",
        "tasks_ai/commands/modify.py",
        "tasks_ai/commands/mount.py",
        "tasks_ai/commands/move.py",
        "tasks_ai/commands/review.py",
        "tasks_ai/commands/show.py",
        "tasks_ai/git_service.py",
        "tasks_ai/pipeline.py",
        "tasks_ai/pipeline_hooks.py",
        "tasks_ai/review_paths.py",
        "tasks_ai/utils.py",
    )

    def test_runtime_has_no_unapproved_resolution_fallback(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for relative in self.FILES:
            with open(os.path.join(root, relative), encoding="utf-8") as f:
                body = f.read()
            for forbidden in self.FORBIDDEN:
                self.assertNotIn(forbidden, body, f"{relative} contains {forbidden}")


if __name__ == "__main__":
    unittest.main()
