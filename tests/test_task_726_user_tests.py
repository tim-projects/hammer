"""User-level regression tests for issue 725: refresh task audit hashes after proof changes.

Verifies through the public ``hammer tasks`` CLI over an isolated fixture store
(never the live board) that:

1. A patched task with RegressionCheck=PASSED refreshes its stored audit hash
   when re-verified with a new proof, and terminal integrity still passes.
2. A changed review receipt invalidates the hash before terminal promotion:
   promotion fails, re-verify refreshes the hash, and promotion then succeeds
   without demotion or --force.
3. Regression-check after a proof change still leads to a clean terminal
   promotion.
4. Tasks without patch artifacts retain the no-patch exemption: verify skips
   the hash, regression-check auto-passes, and promotion still succeeds.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

from tasks_ai.constants import STATE_FOLDERS
from tasks_ai.file_manager import FM
from tasks_ai.pipeline import PipelineError, PipelineService
from tests.hammer_test_base import cleanup_dev_store, cleanup_path


class TestAuditHashRefreshOnProofChange(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(cleanup_path, self.test_dir)
        self.dev_tasks_dir = tempfile.mkdtemp(prefix="hammer_tasks_")
        self.addCleanup(cleanup_dev_store, self.dev_tasks_dir)
        prev_env = os.environ.get("HAMMER_DEV_TASKS_DIR")
        self.addCleanup(
            lambda: (
                os.environ.__setitem__("HAMMER_DEV_TASKS_DIR", prev_env)
                if prev_env is not None
                else os.environ.pop("HAMMER_DEV_TASKS_DIR", None)
            )
        )
        os.environ["HAMMER_DEV_TASKS_DIR"] = self.dev_tasks_dir
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        subprocess.run(
            ["git", "init"], cwd=self.repo_dir, capture_output=True, check=False
        )
        branches = subprocess.run(
            ["git", "branch", "--format=%(refname:short)"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
            text=True,
        ).stdout.split()
        if "master" in branches:
            subprocess.run(
                ["git", "branch", "-m", "master", "main"],
                cwd=self.repo_dir,
                check=False,
            )
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.repo_dir,
            check=False,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"],
            cwd=self.repo_dir,
            check=False,
        )
        subprocess.run(
            ["git", "config", "commit.gpgsign", "false"],
            cwd=self.repo_dir,
            check=False,
        )
        with open(os.path.join(self.repo_dir, "README.md"), "w") as f:
            f.write("# Test Repo")
        subprocess.run(
            ["git", "add", "README.md"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "commit", "-m", "Initial commit"],
            cwd=self.repo_dir,
            check=False,
        )
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.script_path = os.path.abspath(os.path.join(self.repo_dir, "hammer"))
        os.symlink(os.path.join(project_root, "hammer"), self.script_path)
        subprocess.run(
            ["git", "add", "hammer"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "commit", "-m", "Add hammer"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        os.makedirs(self.dev_tasks_dir, exist_ok=True)
        for folder in STATE_FOLDERS.values():
            os.makedirs(os.path.join(self.dev_tasks_dir, folder), exist_ok=True)
            open(os.path.join(self.dev_tasks_dir, folder, ".gitkeep"), "w").close()
        config_data = {
            "repo": {
                "lint": "noop",
                "test": "noop",
                "type_check": "noop",
                "format": "noop",
            },
            "store_version": 1,
        }
        with open(os.path.join(self.dev_tasks_dir, "config.yaml"), "w") as f:
            json.dump(config_data, f)

    # --- helpers (mirror tests/test_audit_verify_integration.py) ---

    def run_cmd(self, args):
        env = os.environ.copy()
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env["PYTHONPATH"] = (
            project_root
            + ":"
            + os.path.dirname(project_root)
            + ":"
            + env.get("PYTHONPATH", "")
        )
        result = subprocess.run(
            [self.script_path, "tasks", "-j", "--dev", *args],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
            text=True,
            env=env,
        )
        try:
            data = json.loads(result.stdout)
            if not data.get("success"):
                print(f"CMD FAILED: tasks {' '.join(args)}", file=sys.stderr)
                print(f"STDOUT: {result.stdout}", file=sys.stderr)
                print(f"STDERR: {result.stderr}", file=sys.stderr)
            data["_returncode"] = result.returncode
            return data
        except json.JSONDecodeError:
            print(f"JSON ERROR: tasks {' '.join(args)}", file=sys.stderr)
            print(f"STDOUT: {result.stdout}", file=sys.stderr)
            print(f"STDERR: {result.stderr}", file=sys.stderr)
            return {
                "success": False,
                "error": "JSON Decode Error",
                "stdout": result.stdout,
                "stderr": result.stderr,
            }

    def review_every_patch(self, file):
        while True:
            res = self.run_cmd(["review", file])
            self.assertTrue(res["success"], f"review failed for {file}: {res}")
            if not res["data"]["remaining"]:
                return

    def complete_review_gate(self, file):
        """audit -> review every patch -> --reviewed -> verify -> --regression-check."""
        res = self.run_cmd(["audit", file])
        self.assertTrue(res["success"], f"audit failed for {file}: {res}")
        self.review_every_patch(file)
        res = self.run_cmd(
            [
                "modify",
                file,
                "--reviewed",
                "Read every patch: the fix is scoped and the tests cover it.",
            ]
        )
        self.assertTrue(res["success"], f"--reviewed failed for {file}: {res}")
        res = self.run_cmd(
            ["verify", file, "--proof", "Reviewed patches and criteria pass."]
        )
        self.assertTrue(res["success"], f"verify failed for {file}: {res}")
        res = self.run_cmd(["modify", file, "--regression-check"])
        self.assertTrue(res["success"], f"--regression-check failed for {file}: {res}")

    def create_and_reach_review(self, title, work_file):
        res = self.run_cmd(
            [
                "create",
                title,
                "--story",
                "As a user I want to validate audit hash refresh behavior.",
                "--tech",
                "Git and Python orchestration for verifiable reviews.",
                "--criteria",
                "- [ ] Sufficient acceptance criteria for the audit hash gate.",
                "--plan",
                "1. Create\n2. Progress\n3. Test\n4. Review",
            ]
        )
        self.assertTrue(res["success"], res)
        task_file = res["data"]["file"]
        self.run_cmd(
            ["modify", task_file, "--research", "Trace the verify/audit path."]
        )
        self.run_cmd(["move", task_file, "READY"])
        progressing = self.run_cmd(["move", task_file, "PROGRESSING"])
        self.assertTrue(progressing["success"], progressing)
        worktree_path = self.get_worktree(task_file)
        subprocess.run(
            ["git", "checkout", res["data"]["branch"]],
            cwd=worktree_path,
            capture_output=True,
            check=False,
        )
        with open(os.path.join(worktree_path, work_file), "w") as f:
            f.write("def func():\n    pass\n")
        subprocess.run(
            ["git", "add", work_file],
            cwd=worktree_path,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "commit", "-m", "Work"],
            cwd=worktree_path,
            capture_output=True,
            check=False,
        )
        self.complete_current_criteria(task_file)
        self.run_cmd(["move", task_file, "TESTING"])
        subprocess.run(
            ["git", "checkout", "main"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        self.run_cmd(["modify", task_file, "--tests-passed"])
        subprocess.run(
            ["git", "checkout", "-b", "testing"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "merge", res["data"]["branch"]],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "checkout", res["data"]["branch"]],
            cwd=worktree_path,
            capture_output=True,
            check=False,
        )
        self.complete_current_criteria(task_file)
        self.run_cmd(["move", task_file, "REVIEW"])
        return task_file

    def complete_current_criteria(self, file):
        tasks_root = self.dev_tasks_dir
        for stage in [
            "backlog",
            "ready",
            "progressing",
            "testing",
            "review",
            "staging",
            "done",
            "archived",
            "rejected",
        ]:
            criteria_path = os.path.join(tasks_root, stage, file, "criteria.md")
            if os.path.exists(criteria_path):
                with open(criteria_path) as f:
                    content = f.read()
                with open(criteria_path, "w") as f:
                    f.write(content.replace("- [ ]", "- [x]"))
                return

    def get_meta(self, task_file):
        review_dir = os.path.join(self.dev_tasks_dir, "review", task_file)
        meta_path = os.path.join(review_dir, "meta.json")
        with open(meta_path) as f:
            return json.load(f)

    def get_worktree(self, task_file):
        task_id = task_file.split("-", 1)[0]
        mounted = self.run_cmd(["mount", task_id])
        self.assertTrue(mounted["success"], mounted)
        return mounted["data"]["worktree_path"]

    def task_in(self, task_file, state):
        return os.path.isdir(os.path.join(self.dev_tasks_dir, state, task_file))

    # --- tests ---

    def test_verify_refreshes_audit_hash_for_rc_passed_patched_task(self):
        """A patched task with Rc=PASSED refreshes its audit hash after proof changes."""
        task_file = self.create_and_reach_review("Hash Refresh Task", "code.py")
        self.complete_review_gate(task_file)
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")

        task_path = os.path.join(self.dev_tasks_dir, "review", task_file)
        hash_path = os.path.join(task_path, ".audit_hash")
        self.assertTrue(os.path.exists(hash_path), "audit hash must exist after verify")
        with open(hash_path) as f:
            hash_before = f.read().strip()

        # Re-verify with a new proof while Rc stays PASSED.
        res = self.run_cmd(
            [
                "verify",
                task_file,
                "--proof",
                "Second proof after regression check passed.",
            ]
        )
        self.assertTrue(res["success"], f"re-verify failed: {res}")

        with open(hash_path) as f:
            hash_after = f.read().strip()
        self.assertNotEqual(
            hash_before, hash_after, "audit hash must refresh after proof change"
        )

        # Terminal integrity passes without demotion or force transitions.
        self._pipeline().check_audit_integrity(
            SimpleNamespace(tasks_path=self.dev_tasks_dir),
            str(self.get_meta(task_file).get("Id")),
            task_path,
        )

    def _pipeline(self):
        return PipelineService(SimpleNamespace(tasks_path=self.dev_tasks_dir))

    def test_review_receipt_change_invalidates_hash_before_terminal_promotion(self):
        """A changed review receipt invalidates the hash; verify refreshes it and promotion succeeds."""
        task_file = self.create_and_reach_review("Receipt Change Task", "code.py")
        self.complete_review_gate(task_file)
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")

        task_path = os.path.join(self.dev_tasks_dir, "review", task_file)
        reviews_path = os.path.join(task_path, "reviews.json")
        self.assertTrue(os.path.exists(reviews_path))

        # Tamper with the review receipt: the stored hash is now stale, so the
        # terminal integrity check must fail before promotion.
        with open(reviews_path) as f:
            reviews = json.load(f)
        reviews["summary"] = "Rewritten after the fact to dodge the review."
        with open(reviews_path, "w") as f:
            json.dump(reviews, f)

        with self.assertRaises(PipelineError) as raised:
            self._pipeline().check_audit_integrity(
                SimpleNamespace(tasks_path=self.dev_tasks_dir),
                str(self.get_meta(task_file).get("Id")),
                task_path,
            )
        self.assertEqual(raised.exception.code, "INTEGRITY_MISMATCH")

        # Re-verify with a fresh proof: this refreshes the hash over the new receipt.
        res = self.run_cmd(
            ["verify", task_file, "--proof", "Proof after review receipt change."]
        )
        self.assertTrue(res["success"], f"re-verify failed: {res}")
        self._pipeline().check_audit_integrity(
            SimpleNamespace(tasks_path=self.dev_tasks_dir),
            str(self.get_meta(task_file).get("Id")),
            task_path,
        )

        # Terminal promotion now succeeds without demotion or --force.
        res = self.run_cmd(["move", task_file, "STAGING"])
        self.assertTrue(
            res["success"], f"STAGING must succeed after hash refresh: {res}"
        )
        self.assertTrue(self.task_in(task_file, "staging"))
        self.assertFalse(self.task_in(task_file, "review"))

    def test_regression_check_after_proof_change_then_staging_succeeds(self):
        """Regression-check after a proof change keeps promotion clean."""
        task_file = self.create_and_reach_review(
            "Regression Check Then Stage Task", "code.py"
        )
        self.complete_review_gate(task_file)
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")

        task_path = os.path.join(self.dev_tasks_dir, "review", task_file)
        hash_path = os.path.join(task_path, ".audit_hash")
        with open(hash_path) as f:
            hash_before = f.read().strip()

        # New proof while Rc=PASSED refreshes the hash.
        res = self.run_cmd(
            ["verify", task_file, "--proof", "Third proof after regression check."]
        )
        self.assertTrue(res["success"], res)
        with open(hash_path) as f:
            hash_after = f.read().strip()
        self.assertNotEqual(hash_before, hash_after)

        # Regression-check still passes and terminal promotion succeeds directly.
        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertTrue(res["success"], res)
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")
        res = self.run_cmd(["move", task_file, "STAGING"])
        self.assertTrue(res["success"], f"STAGING must succeed: {res}")
        self.assertTrue(self.task_in(task_file, "staging"))

    def test_task_without_patch_artifacts_keeps_no_patch_exemption(self):
        """No-patch tasks skip the hash, auto-pass regression-check, and promote."""
        task_file = self.create_and_reach_review("No Patch Exemption Task", "code.py")
        self.complete_review_gate(task_file)

        # Strip the patch artifacts so the task has no patch changes.
        review_dir = os.path.join(self.dev_tasks_dir, "review", task_file)
        patches_dir = os.path.join(review_dir, "patches")
        task = FM.load(review_dir)
        task_id = str(task.metadata["Id"])
        audit_path = os.path.join(self.dev_tasks_dir, "review", f"{task_id}.audit")
        task.metadata["PatchFiles"] = []
        task.metadata["Reviewed"] = False
        task.metadata["Rc"] = ""
        FM.dump(task, review_dir)
        shutil.rmtree(patches_dir, ignore_errors=True)
        for artifact in (audit_path, os.path.join(review_dir, ".audit_hash")):
            if os.path.exists(artifact):
                os.remove(artifact)

        # Verify skips the audit hash for a no-patch task.
        hash_path = os.path.join(review_dir, ".audit_hash")
        res = self.run_cmd(["verify", task_file, "--proof", "No-patch proof."])
        self.assertTrue(res["success"], res)
        self.assertFalse(
            os.path.exists(hash_path), "no-patch task must not get an audit hash"
        )

        # Regression-check auto-passes and promotion still succeeds.
        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertTrue(res["success"], res)
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")
        res = self.run_cmd(["move", task_file, "STAGING"])
        self.assertTrue(
            res["success"], f"STAGING must succeed for no-patch task: {res}"
        )
        self.assertTrue(self.task_in(task_file, "staging"))


if __name__ == "__main__":
    unittest.main()
