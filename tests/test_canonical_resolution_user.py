"""User tests for task 532: canonical resolution and approved exceptions.

The public-facing contract has one supported resolution path. Unsupported
default branches, legacy artifact locations, and folder-name aliases fail
explicitly. Missing refs, conflicts, and unavailable remotes fail closed.
Only the documented recovery exceptions remain usable.
"""

import json
import os
import shutil
import subprocess
import sys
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
from tasks_ai.utils import merge_lock, require_task_metadata

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_SCRIPT = os.path.join(PROJECT_ROOT, "repo.py")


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


class CanonicalResolutionUserTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="canonical_resolution_user_")
        self.repo = os.path.join(self.root, "repo")
        self.remote = os.path.join(self.root, "remote.git")
        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("base\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)
        git("init", "--bare", self.remote, cwd=self.repo)
        git("remote", "add", "origin", self.remote, cwd=self.repo)
        git("push", "-u", "origin", "main", cwd=self.repo)

        self.tasks_path = os.path.join(self.repo, ".tasks")
        context = types.SimpleNamespace(
            repo_root=self.repo,
            main_repo_root=self.repo,
            tasks_path=self.tasks_path,
            dev=False,
        )
        self.context = context
        self.git = GitService(context)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def commit_feature(self, branch="feature"):
        git("checkout", "-b", branch, cwd=self.repo)
        with open(os.path.join(self.repo, "feature.py"), "w", encoding="utf-8") as f:
            f.write("feature = True\n")
        git("add", "feature.py", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)

    def test_master_only_repository_reports_an_actionable_error(self):
        git("checkout", "-b", "master", cwd=self.repo)
        git("branch", "-D", "main", cwd=self.repo)

        result = subprocess.run(
            [sys.executable, REPO_SCRIPT, "-j", "sync"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        payload = json.loads(result.stdout)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(payload["error_code"], "NO_DEFAULT_BRANCH")
        self.assertIn("Canonical default branch 'main' is missing", payload["error"])
        self.assertIn("git checkout -b main", payload["error"])

    def test_legacy_artifact_locations_are_not_searched(self):
        task_path = os.path.join(self.tasks_path, "review", "42-task-example")
        legacy_patches = os.path.join(task_path, "patches")
        os.makedirs(legacy_patches)
        with open(os.path.join(task_path, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"Id": 42, "Br": "42-PROGRESSING"}, f)
        with open(
            os.path.join(legacy_patches, "legacy.patch"), "w", encoding="utf-8"
        ) as f:
            f.write("legacy\n")

        self.assertEqual(
            review_patch_dir(self.context, task_path),
            os.path.join(self.tasks_path, "review", "42", "patches"),
        )
        self.assertEqual(
            review_audit_path(self.context, task_path),
            os.path.join(self.tasks_path, "review", "42.audit"),
        )

    def test_folder_name_and_legacy_metadata_are_not_branch_aliases(self):
        task = types.SimpleNamespace(
            metadata={"Id": 42, "Branch": "42-PROGRESSING"},
        )

        with self.assertRaises(TaskMetadataInvalid) as caught:
            require_task_metadata(task, "Br")

        self.assertEqual(caught.exception.field, "Br")
        self.assertIn("missing required metadata 'Br'", str(caught.exception))

    def test_missing_refs_fail_closed(self):
        with self.assertRaises(PipelineBranchMissing) as caught:
            self.git.merge_branches("missing", "main")

        self.assertEqual(caught.exception.branch, "missing")

    def test_failed_merge_aborts_without_changing_main(self):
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
        main_before_merge = git("rev-parse", "main", cwd=self.repo).stdout.strip()

        with self.assertRaises(PipelineMergeConflict):
            self.git.merge_branches("conflict", "main")

        self.assertEqual(
            main_before_merge, git("rev-parse", "main", cwd=self.repo).stdout.strip()
        )
        self.assertNotEqual(
            0,
            git(
                "rev-parse", "--verify", "MERGE_HEAD", cwd=self.repo, check=False
            ).returncode,
        )

    def test_unavailable_remote_fails_the_publication(self):
        self.commit_feature()
        git("remote", "remove", "origin", cwd=self.repo)

        with self.assertRaises(PipelinePushError) as caught:
            self.git.merge_branches("feature", "main", yes=True, pull=False)

        self.assertIn("origin", caught.exception.stderr)

    def test_rejected_push_with_failed_fetch_rolls_back_to_pre_merge_sha(self):
        git("checkout", "-b", "provisioning", cwd=self.repo)
        with open(os.path.join(self.repo, "feature.py"), "w", encoding="utf-8") as f:
            f.write("feature = True\n")
        git("add", "feature.py", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        source = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()
        original_run = self.git.run

        def run(args, **kwargs):
            if args[:2] == ["push", "origin"]:
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=1, stdout="", stderr="rejected"
                )
            if args[:2] == ["fetch", "origin"]:
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=1, stdout="", stderr="unavailable"
                )
            return original_run(args, **kwargs)

        with (
            patch.object(self.git, "run", side_effect=run),
            self.assertRaises(PipelinePushError),
        ):
            self.git.merge_branches(
                "provisioning",
                "main",
                yes=True,
                pull=False,
                expected_source=source,
                expected_target=before,
            )

        self.assertEqual(before, git("rev-parse", "main", cwd=self.repo).stdout.strip())

    def test_remote_tracking_target_falls_back_to_the_local_target(self):
        self.commit_feature()
        git("merge", "--ff-only", "feature", cwd=self.repo)
        git("update-ref", "-d", "refs/remotes/origin/main", cwd=self.repo)
        git(
            "remote",
            "set-url",
            "origin",
            os.path.join(self.root, "unavailable"),
            cwd=self.repo,
        )

        self.assertTrue(self.git.is_merged("feature", "main"))

    def test_merge_lock_falls_back_to_the_common_git_directory(self):
        worktree = os.path.join(self.root, "linked-worktree")
        git(
            "worktree",
            "add",
            "-b",
            "532-PROGRESSING",
            worktree,
            cwd=self.repo,
        )

        with (
            patch(
                "tasks_ai.utils.subprocess.check_output",
                side_effect=OSError("git unavailable"),
            ),
            merge_lock(worktree),
        ):
            pass

        self.assertTrue(
            os.path.isfile(os.path.join(self.repo, ".git", "hammer-merge.lock"))
        )


class ResolutionFallbackRepositoryAllowlistTest(unittest.TestCase):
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

    def test_allowlist_identifies_unapproved_fallback_code(self):
        violations = []
        for relative in self.FILES:
            with open(os.path.join(PROJECT_ROOT, relative), encoding="utf-8") as f:
                body = f.read()
            violations.extend(
                f"{relative}: {forbidden}"
                for forbidden in self.FORBIDDEN
                if forbidden in body
            )

        self.assertEqual([], violations)


if __name__ == "__main__":
    unittest.main()
