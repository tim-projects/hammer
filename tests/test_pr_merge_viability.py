import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

from tasks_ai.approval import (
    approval_is_current,
    approval_patch_dir,
    approve_pr,
    refresh_pr_patches,
)
from tasks_ai.audit import (
    generate_audit,
    generate_file_patches,
    get_patch_snapshot,
    verify_audit,
)
from tasks_ai.file_manager import FM
from tasks_ai.git_service import GitService
from tasks_ai.pipeline import PipelineError, PipelineService
from tasks_ai.review_paths import review_audit_path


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


class FakeWorktrees:
    def __init__(self, path):
        self.path = path

    def get_worktree_path(self, task_id):
        return self.path


class FakeCLI:
    def __init__(self, git_service, tasks_path):
        self.git = git_service
        self.context = SimpleNamespace(
            repo_root=git_service.context.main_repo_root,
            main_repo_root=git_service.context.main_repo_root,
        )
        self.tasks_path = tasks_path
        self.root = git_service.context.main_repo_root
        self.validations = []
        self.writes = []

    def log(self, message):
        pass

    def run_tool(self, tool_name=None, fix=False, cwd=None):
        self.validations.append((tool_name, cwd))

    def _atomic_write(self, path, task):
        self.writes.append((path, dict(task.metadata)))
        with open(os.path.join(path, "meta.json"), "w", encoding="utf-8") as handle:
            json.dump(task.metadata, handle)


class PRMergeViabilityTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pr_merge_viability_")
        self.repo = os.path.join(self.root, "repo")
        self.tasks = os.path.join(self.repo, ".tasks")
        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        self.write("base.txt", "base\n")
        git("add", "base.txt", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)
        base = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        git("update-ref", "refs/remotes/origin/main", base, cwd=self.repo)
        context = SimpleNamespace(
            repo_root=self.repo,
            main_repo_root=self.repo,
            dev=False,
        )
        self.git = GitService(context)
        self.git._worktree_manager = FakeWorktrees(self.repo)
        self.cli = FakeCLI(self.git, self.tasks)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, name, content):
        with open(os.path.join(self.repo, name), "w", encoding="utf-8") as handle:
            handle.write(content)

    def make_task(self, task_id="9001"):
        path = os.path.join(self.tasks, "pr", f"{task_id}-task-test")
        os.makedirs(path, exist_ok=True)
        metadata = {
            "Id": int(task_id),
            "Ti": "PR merge viability test",
            "St": "PR",
            "Br": f"{task_id}-task-test",
        }
        with open(os.path.join(path, "meta.json"), "w", encoding="utf-8") as handle:
            json.dump(metadata, handle)
        return path, metadata

    def test_pr_entry_freshness_merges_current_default_branch(self):
        git("branch", "9001-STAGING", cwd=self.repo)
        git("branch", "9001-PR", cwd=self.repo)
        git("checkout", "9001-PR", cwd=self.repo)
        self.write("fresh.txt", "fresh\n")
        git("add", "fresh.txt", cwd=self.repo)
        git("commit", "-m", "main moved forward", cwd=self.repo)
        main_sha = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        git("update-ref", "refs/remotes/origin/main", main_sha, cwd=self.repo)
        git("checkout", "9001-PR", cwd=self.repo)
        git("reset", "--hard", "9001-STAGING", cwd=self.repo)

        self.git.prepare_pr_freshness(self.repo, "9001-PR", "9001-STAGING")

        self.assertEqual(
            0,
            git(
                "merge-base", "--is-ancestor", "origin/main", "9001-PR", cwd=self.repo
            ).returncode,
        )

    def test_pr_merges_provisioning_in_its_checked_out_worktree(self):
        git("branch", "feature-pr", cwd=self.repo)
        git("checkout", "feature-pr", cwd=self.repo)
        self.write("feature.txt", "feature\n")
        git("add", "feature.txt", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("branch", "provisioning", cwd=self.repo)
        owner = os.path.join(self.root, "provisioning-owner")
        git("worktree", "add", owner, "provisioning", cwd=self.repo)

        result = self.git.merge_pr_into_provisioning("feature-pr")

        self.assertTrue(result["created_commit"])
        self.assertEqual(
            0,
            git(
                "merge-base",
                "--is-ancestor",
                "feature-pr",
                "provisioning",
                cwd=self.repo,
            ).returncode,
        )
        self.assertEqual(
            "provisioning",
            git("branch", "--show-current", cwd=owner).stdout.strip(),
        )
        self.assertEqual(
            "main", git("branch", "--show-current", cwd=self.repo).stdout.strip()
        )

    def test_merge_tree_reports_conflict_paths_without_creating_a_commit(self):
        git("branch", "pr", cwd=self.repo)
        git("checkout", "pr", cwd=self.repo)
        self.write("conflict.txt", "pr\n")
        git("add", "conflict.txt", cwd=self.repo)
        git("commit", "-m", "pr change", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("branch", "provisioning", cwd=self.repo)
        git("checkout", "provisioning", cwd=self.repo)
        self.write("conflict.txt", "provisioning\n")
        git("add", "conflict.txt", cwd=self.repo)
        git("commit", "-m", "provisioning change", cwd=self.repo)
        before = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()

        conflicts = self.git.merge_tree_conflicts("pr", "provisioning")

        self.assertEqual(["conflict.txt"], conflicts)
        self.assertEqual(
            before,
            git("rev-parse", "provisioning", cwd=self.repo).stdout.strip(),
        )

    def test_stale_validation_base_reruns_validation_and_refreshes_base(self):
        git("branch", "9001-PR", cwd=self.repo)
        git("branch", "provisioning", cwd=self.repo)
        task_path, metadata = self.make_task()
        metadata.update({"Tp": True, "TpBase": "stale"})
        with open(
            os.path.join(task_path, "meta.json"), "w", encoding="utf-8"
        ) as handle:
            json.dump(metadata, handle)

        pipeline = PipelineService(self.git, logger=self.cli)
        with self.assertRaises(PipelineError) as raised:
            pipeline.validate_pr_exit(
                self.cli, SimpleNamespace(metadata=metadata), task_path
            )

        self.assertEqual("PR_APPROVAL_REQUIRED", raised.exception.code)
        self.assertEqual(
            [("all", self.git.worktrees.get_worktree_path("9001"))],
            self.cli.validations,
        )
        self.assertEqual(
            git("rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
            metadata["TpBase"],
        )

    def test_matching_validation_base_skips_test_rerun(self):
        git("branch", "9002-PR", cwd=self.repo)
        git("branch", "provisioning", cwd=self.repo)
        task_path, metadata = self.make_task(task_id="9002")
        base = git("rev-parse", "origin/main", cwd=self.repo).stdout.strip()
        metadata.update({"Tp": True, "TpBase": base})
        with open(
            os.path.join(task_path, "meta.json"), "w", encoding="utf-8"
        ) as handle:
            json.dump(metadata, handle)

        pipeline = PipelineService(self.git, logger=self.cli)
        with self.assertRaises(PipelineError) as raised:
            pipeline.validate_pr_exit(
                self.cli, SimpleNamespace(metadata=metadata), task_path
            )

        self.assertEqual("PR_APPROVAL_REQUIRED", raised.exception.code)
        self.assertEqual([], self.cli.validations)
        self.assertEqual([], self.cli.writes)
        self.assertEqual(base, metadata["TpBase"])

    def test_pr_patches_match_task_owned_default_branch_diff(self):
        git("branch", "9001-PR", cwd=self.repo)
        git("branch", "provisioning", cwd=self.repo)
        git("checkout", "9001-PR", cwd=self.repo)
        self.write("change.txt", "changed\n")
        git("add", "change.txt", cwd=self.repo)
        git("commit", "-m", "task change", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("checkout", "provisioning", cwd=self.repo)
        self.write("unrelated.txt", "unrelated\n")
        git("add", "unrelated.txt", cwd=self.repo)
        git("commit", "-m", "unrelated provisioning change", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        task_path, metadata = self.make_task()
        task = SimpleNamespace(metadata=metadata, parts={})

        patches_dir = refresh_pr_patches(self.cli, task, task_path)
        refresh_pr_patches(self.cli, task, task_path)

        expected = git(
            "diff", "main..9001-PR", "--", "change.txt", cwd=self.repo
        ).stdout
        with open(os.path.join(patches_dir, "change.txt.patch"), encoding="utf-8") as f:
            self.assertEqual(expected, f.read())
        self.assertFalse(
            os.path.exists(os.path.join(patches_dir, "unrelated.txt.patch"))
        )

    def test_reviewed_task_patch_set_survives_concurrent_provisioning_change(self):
        git("branch", "9001-PROGRESSING", cwd=self.repo)
        git("checkout", "9001-PROGRESSING", cwd=self.repo)
        self.write("change.txt", "changed\n")
        git("add", "change.txt", cwd=self.repo)
        git("commit", "-m", "task change", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("branch", "9001-PR", "9001-PROGRESSING", cwd=self.repo)
        git("branch", "provisioning", cwd=self.repo)
        git("checkout", "provisioning", cwd=self.repo)
        self.write("unrelated.txt", "unrelated\n")
        git("add", "unrelated.txt", cwd=self.repo)
        git("commit", "-m", "unrelated provisioning change", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)

        task_path, metadata = self.make_task()
        metadata["Br"] = "9001-PROGRESSING"
        task = SimpleNamespace(metadata=metadata, parts={})
        patches_dir = approval_patch_dir(self.cli, task_path)
        reviewed = generate_file_patches(
            self.cli,
            "9001",
            task_path,
            "9001-PROGRESSING",
            patches_dir=patches_dir,
        )
        metadata["PatchFiles"] = [
            {
                "file": patch["file"],
                "patch_path": os.path.join(
                    patches_dir, os.path.basename(patch["patch_path"])
                ),
            }
            for patch in reviewed
        ]
        metadata["PatchSnapshot"] = get_patch_snapshot(self.cli, "9001-PROGRESSING")
        FM.dump(task, task_path)
        audit_path = review_audit_path(self.cli, task_path)
        generate_audit("9001", task_path, patches_dir, audit_path)

        refresh_pr_patches(self.cli, task, task_path)

        self.assertEqual(
            ["change.txt.patch"],
            sorted(name for name in os.listdir(patches_dir) if name.endswith(".patch")),
        )
        self.assertTrue(verify_audit(task_path, patches_dir, audit_path))

        approve_pr(self.cli, task, task_path)
        self.assertEqual(["change.txt.patch"], sorted(task.metadata["ApSha256"]))
        self.assertTrue(verify_audit(task_path, patches_dir, audit_path))

        metadata["Rc"] = "PASSED"
        FM.dump(task, task_path)
        criteria_path = os.path.join(task_path, "criteria.md")
        proof_path = os.path.join(task_path, "verification_proof.log")
        with open(criteria_path, "w", encoding="utf-8") as handle:
            handle.write("- [x] reviewed\n")
        with open(proof_path, "w", encoding="utf-8") as handle:
            handle.write("Reviewed task-owned patches.\n")
        integrity = hashlib.sha256()
        for path in (criteria_path, proof_path, audit_path):
            with open(path, "rb") as handle:
                integrity.update(handle.read())
        with open(
            os.path.join(task_path, ".audit_hash"), "w", encoding="utf-8"
        ) as handle:
            handle.write(integrity.hexdigest())

        pipeline = PipelineService(self.git, logger=self.cli)
        self.assertTrue(pipeline.check_audit_integrity(self.cli, "9001", task_path))

    def test_edited_patch_invalidates_approval(self):
        task_path, metadata = self.make_task()
        patches_dir = approval_patch_dir(self.cli, task_path)
        os.makedirs(patches_dir, exist_ok=True)
        patch_path = os.path.join(patches_dir, "base.txt.patch")
        with open(patch_path, "wb") as handle:
            handle.write(b"approved content\n")
        metadata.update(
            {
                "Ap": "APPROVED",
                "ApSha256": {
                    "base.txt.patch": hashlib.sha256(b"approved content\n").hexdigest()
                },
                "ApBase": git("rev-parse", "main", cwd=self.repo).stdout.strip(),
            }
        )
        task = SimpleNamespace(metadata=metadata)
        with open(patch_path, "wb") as handle:
            handle.write(b"edited content\n")

        self.assertFalse(approval_is_current(self.cli, task, patches_dir))


if __name__ == "__main__":
    unittest.main()
