"""User tests for task 530: audit patches come only from the canonical branch diff.

The scenarios drive the public ``tasks audit`` and ``tasks review`` commands over
real Git repositories. They also inspect the generated patch bytes and prove
that task-store-only records cannot become review patches.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

from tasks_ai.audit import generate_file_patches

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK_ID = 42
TASK_FOLDER = f"{TASK_ID}-task-example"
BRANCH = f"{TASK_ID}-PROGRESSING"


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


class SyntheticAuditPatchRemovalUserTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="synthetic_audit_patch_user_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.repo = os.path.join(self.root, "repo")
        self.store = os.path.join(self.root, "store")
        self.dev_repo = f"{self.store}-repo"
        self.env = os.environ.copy()
        self.env["HAMMER_DEV_TASKS_DIR"] = self.store
        self.env["PYTHONPATH"] = (
            PROJECT_ROOT + os.pathsep + self.env.get("PYTHONPATH", "")
        )

        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        with open(os.path.join(self.repo, "base.txt"), "w", encoding="utf-8") as f:
            f.write("base\n")
        git("add", "base.txt", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)

        os.makedirs(self.store)
        git("init", "-b", "tasks", cwd=self.store)
        git("config", "user.email", "test@example.com", cwd=self.store)
        git("config", "user.name", "Test User", cwd=self.store)
        with open(os.path.join(self.store, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("secret.txt\n")
        with open(os.path.join(self.store, "config.yaml"), "w", encoding="utf-8") as f:
            f.write("store_version: 1\n")
        self.task_path = os.path.join(self.store, "review", TASK_FOLDER)
        os.makedirs(self.task_path)
        self.write_task_metadata()
        git("add", "--", ".gitignore", "config.yaml", "review", cwd=self.store)
        git("commit", "-m", "task record", cwd=self.store)

        git("clone", "--shared", self.repo, self.dev_repo, cwd=self.root)
        git("config", "user.email", "test@example.com", cwd=self.dev_repo)
        git("config", "user.name", "Test User", cwd=self.dev_repo)
        git("branch", BRANCH, "main", cwd=self.dev_repo)

    def write_task_metadata(self, **overrides):
        metadata = {
            "Id": TASK_ID,
            "Ti": "Synthetic audit patch removal test",
            "Ty": "task",
            "Br": BRANCH,
            "St": "REVIEW",
            "Rv": 2,
            "Reviewed": False,
            "Rc": "",
            "PatchFiles": [],
        }
        metadata.update(overrides)
        with open(
            os.path.join(self.task_path, "meta.json"), "w", encoding="utf-8"
        ) as f:
            json.dump(metadata, f, indent=2)

    def run_tasks(self, *args):
        result = subprocess.run(
            [
                sys.executable,
                os.path.join(PROJECT_ROOT, "tasks.py"),
                "-j",
                "--dev",
                *args,
            ],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
            env=self.env,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            self.fail(
                f"invalid JSON for tasks {' '.join(args)}: {error}\n{result.stdout}"
            )
        payload["_returncode"] = result.returncode
        return payload

    def commit_code_change(self):
        git("checkout", BRANCH, cwd=self.dev_repo)
        with open(
            os.path.join(self.dev_repo, "feature.py"), "w", encoding="utf-8"
        ) as f:
            f.write("feature = True\n")
        git("add", "feature.py", cwd=self.dev_repo)
        git("commit", "-m", "feature", cwd=self.dev_repo)
        git("checkout", "main", cwd=self.dev_repo)

    def patches_dir(self):
        return os.path.join(self.store, "review", str(TASK_ID), "patches")

    def patch_path(self, name):
        return os.path.join(self.patches_dir(), name)

    def test_code_only_audit_generates_exact_canonical_bytes_and_review_exposes_them(
        self,
    ):
        self.commit_code_change()

        audited = self.run_tasks("audit", str(TASK_ID))
        self.assertTrue(audited["success"], audited)

        expected = git(
            "diff",
            "main..42-PROGRESSING",
            "--",
            "feature.py",
            cwd=self.dev_repo,
        ).stdout
        patch_path = self.patch_path("feature.py.patch")
        self.assertTrue(os.path.isfile(patch_path))
        with open(patch_path, "rb") as f:
            self.assertEqual(expected.encode(), f.read())

        reviewed = self.run_tasks("review", str(TASK_ID))
        self.assertTrue(reviewed["success"], reviewed)
        self.assertEqual(expected, reviewed["data"]["content"])

    def test_task_store_only_commit_never_becomes_a_patch(self):
        progress = os.path.join(self.task_path, "progress.md")
        with open(progress, "w", encoding="utf-8") as f:
            f.write("record-only change\n")
        git("add", "--", "review", cwd=self.store)
        git("commit", "-m", "task record only", cwd=self.store)

        audited = self.run_tasks("audit", str(TASK_ID))
        self.assertTrue(audited["success"], audited)
        self.assertEqual([], audited["data"]["patches"])
        self.assertEqual(
            [],
            [
                name
                for name in os.listdir(self.patches_dir())
                if name.endswith(".patch")
            ],
        )

        reviewed = self.run_tasks("review", str(TASK_ID))
        self.assertTrue(reviewed["success"], reviewed)
        self.assertEqual(0, reviewed["data"]["reviewed"])
        self.assertEqual(0, reviewed["data"]["total"])

    def test_missing_declared_patch_has_an_explicit_review_and_verify_failure(self):
        patch_path = self.patch_path("feature.py.patch")
        self.write_task_metadata(
            PatchFiles=[
                {
                    "file": "feature.py",
                    "patch_path": patch_path,
                }
            ]
        )

        reviewed = self.run_tasks("review", str(TASK_ID))
        self.assertFalse(reviewed["success"])
        self.assertEqual("next_step", reviewed["status"])
        self.assertIn("generate patches", reviewed["hint"].lower())

        os.makedirs(self.patches_dir(), exist_ok=True)
        verified = self.run_tasks(
            "verify", str(TASK_ID), "--proof", "Reviewed the declared patch."
        )
        self.assertFalse(verified["success"])
        self.assertEqual("next_step", verified["status"])
        self.assertIn("missing", verified["hint"].lower())

    def test_stale_patch_set_is_rejected_by_public_review(self):
        self.commit_code_change()
        audited = self.run_tasks("audit", str(TASK_ID))
        self.assertTrue(audited["success"], audited)

        git("checkout", BRANCH, cwd=self.dev_repo)
        with open(
            os.path.join(self.dev_repo, "feature.py"), "a", encoding="utf-8"
        ) as f:
            f.write("feature = False\n")
        git("add", "feature.py", cwd=self.dev_repo)
        git("commit", "-m", "stale feature", cwd=self.dev_repo)
        git("checkout", "main", cwd=self.dev_repo)

        reviewed = self.run_tasks("review", str(TASK_ID))
        self.assertFalse(reviewed["success"])
        self.assertEqual("next_step", reviewed["status"])
        self.assertIn("stale", reviewed["hint"].lower())

    def test_tampered_patch_is_rejected_by_public_integrity_check(self):
        self.commit_code_change()
        audited = self.run_tasks("audit", str(TASK_ID))
        self.assertTrue(audited["success"], audited)

        with open(self.patch_path("feature.py.patch"), "a", encoding="utf-8") as f:
            f.write("+ tampered line\n")

        verified = self.run_tasks(
            "verify", str(TASK_ID), "--proof", "Reviewed the generated patch."
        )
        self.assertFalse(verified["success"])
        self.assertEqual("next_step", verified["status"])
        self.assertIn("mismatch", verified["hint"].lower())

    def test_generator_does_not_force_add_or_mutate_the_central_task_store(self):
        with open(os.path.join(self.store, "secret.txt"), "w", encoding="utf-8") as f:
            f.write("must remain untracked\n")
        output_dir = os.path.join(self.root, "generated-patches")
        before_status = git("status", "--porcelain", cwd=self.store).stdout
        before_head = git("rev-parse", "HEAD", cwd=self.store).stdout

        def run(args, cwd=None, check=False):
            return subprocess.run(
                ["git", *args],
                cwd=cwd or self.repo,
                capture_output=True,
                text=True,
                check=check,
            )

        cli = SimpleNamespace(
            root=self.repo,
            tasks_path=self.store,
            context=SimpleNamespace(main_repo_root=self.repo),
            git=SimpleNamespace(
                run=run,
                get_default_branch=lambda: "main",
            ),
            _run_git=run,
            log=lambda message: None,
        )
        patches = generate_file_patches(
            cli,
            str(TASK_ID),
            self.task_path,
            "main",
            patches_dir=output_dir,
        )

        self.assertEqual([], patches)
        self.assertEqual(
            before_status, git("status", "--porcelain", cwd=self.store).stdout
        )
        self.assertEqual(before_head, git("rev-parse", "HEAD", cwd=self.store).stdout)
        self.assertNotEqual(
            0,
            git(
                "ls-files",
                "--error-unmatch",
                "secret.txt",
                cwd=self.store,
                check=False,
            ).returncode,
        )


if __name__ == "__main__":
    unittest.main()
