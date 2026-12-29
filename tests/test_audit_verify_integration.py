"""End-to-end tests for the verifiable, non-skippable patch-review gate.

These exercise the full `tasks` CLI over a real git repo (no stubs) and
validate that the REVIEW -> STAGING gate is *not* skippable for tasks with
real patch changes:

* STAGING is blocked until a verifiable, per-patch review is recorded
  (--regression-check / Rc == PASSED).
* `tasks modify --regression-check` fails WITHOUT --reviewed when there are
  real patch changes.
* The full audit -> verify -> --reviewed -> --regression-check -> STAGING
  flow succeeds.
* A patch tampered with after review makes --regression-check fail (SHA-256
  mismatch) and blocks STAGING.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

from tasks_ai.file_manager import FM
from tests.hammer_test_base import cleanup_dev_store, cleanup_path, ensure_dev_repo


class ReviewGateIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.addCleanup(cleanup_path, self.test_dir)
        self.dev_tasks_dir = tempfile.mkdtemp(prefix="hammer_tasks_")
        self.addCleanup(cleanup_dev_store, self.dev_tasks_dir)
        # Restore the variable even if setUp fails later: this file runs before
        # tests that issue non-dev commands, and a leaked value pointing at a
        # deleted store silently redirects their store (task 364).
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
        subprocess.run(["git", "init"], cwd=self.repo_dir, capture_output=True)  # noqa: PLW1510
        subprocess.run(  # noqa: PLW1510
            ["git", "branch", "-m", "master", "main"], cwd=self.repo_dir
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "config", "user.email", "test@example.com"], cwd=self.repo_dir
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "config", "user.name", "Test User"], cwd=self.repo_dir
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "config", "commit.gpgsign", "false"], cwd=self.repo_dir
        )
        with open(os.path.join(self.repo_dir, "README.md"), "w") as f:
            f.write("# Test Repo")
        subprocess.run(
            ["git", "add", "README.md"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Initial commit"], cwd=self.repo_dir
        )
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.script_path = os.path.abspath(os.path.join(self.repo_dir, "hammer"))
        os.symlink(os.path.join(project_root, "hammer"), self.script_path)
        subprocess.run(  # noqa: PLW1510
            ["git", "add", "hammer"], cwd=self.repo_dir, capture_output=True
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Add hammer"],
            cwd=self.repo_dir,
            capture_output=True,
        )

        # Manually initialize dev tasks dir (init in dev mode tries to clone 'tasks' branch which doesn't exist)
        from tasks_ai.constants import STATE_FOLDERS

        os.makedirs(self.dev_tasks_dir, exist_ok=True)
        for folder in STATE_FOLDERS.values():
            os.makedirs(os.path.join(self.dev_tasks_dir, folder), exist_ok=True)
            open(os.path.join(self.dev_tasks_dir, folder, ".gitkeep"), "w").close()
        # Write config so validation passes
        config_data = {
            "repo": {
                "lint": "ruff",
                "test": "noop",
                "type_check": "noop",
                "format": "ruff",
            },
            "store_version": 1,
        }
        with open(os.path.join(self.dev_tasks_dir, "config.yaml"), "w") as f:
            json.dump(config_data, f)

    # --- helpers (mirror tests/test_tasks.py proven patterns) ---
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
        result = subprocess.run(  # noqa: PLW1510
            [self.script_path, "tasks", "-j", "--dev", *args],
            cwd=self.repo_dir,
            capture_output=True,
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
        """Read each review patch in turn via 'tasks review' until none remain."""
        while True:
            res = self.run_cmd(["review", file])
            self.assertTrue(res["success"], f"review failed for {file}: {res}")
            if not res["data"]["remaining"]:
                return

    def complete_review_gate(self, file):
        """audit -> review every patch -> --reviewed summary -> verify -> --regression-check."""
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
        """Create a task, commit a work file on its branch, move to REVIEW.

        Mirrors the proven cycle in tests/test_tasks.py::test_full_lifecycle.
        Returns the task filename (basename).
        """
        res = self.run_cmd(
            [
                "create",
                title,
                "--story",
                "As a user I want to validate the review gate is enforced.",
                "--tech",
                "Git and Python orchestration for verifiable reviews.",
                "--criteria",
                "- [ ] Sufficient acceptance criteria for the review gate.",
                "--plan",
                "1. Create\n2. Progress\n3. Test\n4. Review",
            ]
        )
        self.assertTrue(res["success"], res)
        task_file = res["data"]["file"]
        branch = res["data"]["branch"]

        self.run_cmd(
            [
                "modify",
                task_file,
                "--research",
                "Read pipeline_hooks.py and audit.py to trace the review gate.",
            ]
        )
        self.run_cmd(["move", task_file, "READY"])
        progressing = self.run_cmd(["move", task_file, "PROGRESSING"])
        self.assertTrue(progressing["success"], progressing)
        worktree_path = self.get_worktree(task_file)

        # Commit real work in the worktree (not main repo) so the branch gets the commit
        work_dir = worktree_path
        subprocess.run(["git", "checkout", branch], cwd=work_dir, capture_output=True)  # noqa: PLW1510
        work_files = [work_file] if isinstance(work_file, str) else work_file
        for filename in work_files:
            with open(os.path.join(work_dir, filename), "w") as f:
                f.write("def func():\n    pass\n")
            subprocess.run(  # noqa: PLW1510
                ["git", "add", filename], cwd=work_dir, capture_output=True
            )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Work"], cwd=work_dir, capture_output=True
        )

        # TESTING move requires checkboxes complete in the task's CURRENT stage.
        self.complete_current_criteria(task_file)
        self.run_cmd(["move", task_file, "TESTING"])

        # REVIEW move: testing->review needs tests-passed; sync testing branch.
        subprocess.run(
            ["git", "checkout", "main"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        self.run_cmd(["modify", task_file, "--tests-passed"])
        subprocess.run(  # noqa: PLW1510
            ["git", "checkout", "-b", "testing"], cwd=self.repo_dir, capture_output=True
        )
        subprocess.run(["git", "merge", branch], cwd=self.repo_dir, capture_output=True)  # noqa: PLW1510
        subprocess.run(["git", "checkout", branch], cwd=work_dir, capture_output=True)  # noqa: PLW1510
        # REVIEW (current stage=testing) also needs checkboxes complete.
        self.complete_current_criteria(task_file)
        self.run_cmd(["move", task_file, "REVIEW"])
        return task_file

    def complete_current_criteria(self, file):
        """Mark the criteria file in the task's current pipeline stage as done."""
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

    def patches_dir(self, task_file):
        task_id = self.get_meta(task_file).get("Id")
        return os.path.join(self.dev_tasks_dir, "review", str(task_id), "patches")

    def get_worktree(self, task_file):
        task_id = task_file.split("-", 1)[0]
        mounted = self.run_cmd(["mount", task_id])
        self.assertTrue(mounted["success"], mounted)
        return mounted["data"]["worktree_path"]

    def reenter_review(self, task_file):
        self.complete_current_criteria(task_file)
        res = self.run_cmd(["move", task_file, "TESTING"])
        self.assertTrue(res["success"], f"move to TESTING failed: {res}")
        self.complete_current_criteria(task_file)
        res = self.run_cmd(["move", task_file, "REVIEW"])
        self.assertTrue(res["success"], f"move to REVIEW failed: {res}")

    # --- tests ---
    def test_staging_blocked_without_regression_check(self):
        task_file = self.create_and_reach_review(
            "Review Gate Blocked Test Task", "code.py"
        )
        # In REVIEW only; no audit/verify/--reviewed/--regression-check yet.
        res = self.run_cmd(["move", task_file, "STAGING"])
        self.assertFalse(res["success"], res)
        self.assertIn(
            "regression",
            res.get("next_step", "").lower() + " " + res.get("hint", "").lower(),
        )

    def test_missing_proof_returns_next_step_with_hash_guidance(self):
        task_file = self.create_and_reach_review(
            "Missing Proof Action Required Test", "code.py"
        )
        self.review_every_patch(task_file)
        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--reviewed",
                "Read every patch: the fix is scoped and the tests cover it.",
            ]
        )
        self.assertTrue(res["success"], res)
        res = self.run_cmd(["audit", task_file])
        self.assertTrue(res["success"], res)

        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertEqual(res.get("status"), "next_step", res)
        self.assertNotIn("error", res)
        self.assertNotIn("error_code", res)
        self.assertNotEqual(res.get("_returncode"), 0, res)
        self.assertNotEqual(self.get_meta(task_file).get("Rc"), "PASSED")
        hint = res.get("hint", "")
        task_id = str(self.get_meta(task_file).get("Id"))
        self.assertIn(f"./hammer tasks review {task_id}", hint)
        self.assertIn(f"./hammer tasks modify {task_id} --reviewed", hint)
        self.assertIn(f"./hammer tasks verify {task_id} --proof", hint)
        self.assertIn(f"./hammer tasks modify {task_id} --regression-check", hint)

    def test_regression_check_requires_reviewed(self):
        task_file = self.create_and_reach_review(
            "Regression Check Requires Reviewed Test", "code.py"
        )
        # audit + verify alone do NOT satisfy the gate; Reviewed is still False.
        self.run_cmd(["audit", task_file])
        self.run_cmd(
            ["verify", task_file, "--proof", "Reviewed patches and criteria pass."]
        )
        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertFalse(res["success"], res)
        self.assertIn(
            "regression",
            res.get("next_step", "").lower() + " " + res.get("hint", "").lower(),
        )
        # Rc must NOT have been flipped to PASSED.
        self.assertNotEqual(self.get_meta(task_file).get("Rc"), "PASSED")

    def test_full_review_flow_succeeds_then_staging_passes(self):
        task_file = self.create_and_reach_review(
            "Full Review Flow Success Test Task", "code.py"
        )
        self.complete_review_gate(task_file)
        # Rc is now PASSED after the full, verifiable gate.
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")
        self.assertTrue(self.get_meta(task_file).get("Reviewed"))

        res = self.run_cmd(["move", task_file, "STAGING"])
        self.assertTrue(res["success"], f"STAGING should succeed after review: {res}")

    def test_regression_check_fails_on_tampered_patch(self):
        task_file = self.create_and_reach_review(
            "Tampered Patch Rejection Test Task", "code.py"
        )
        self.complete_review_gate(task_file)
        # Full gate passed; now corrupt a patch and re-run regression-check.
        patches_dir = self.patches_dir(task_file)
        patches = [f for f in os.listdir(patches_dir) if f.endswith(".patch")]
        self.assertTrue(patches, "expected generated patches")
        with open(os.path.join(patches_dir, patches[0]), "a") as f:
            f.write("\n+ tampered line\n")

        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertFalse(res["success"], res)
        low = res.get("next_step", "").lower() + " " + res.get("hint", "").lower()
        self.assertIn("do not cover", low)

    def test_cli_audit_uses_sha256_and_rejects_tampered_patch(self):
        task_file = self.create_and_reach_review(
            "SHA-256 Audit Artifact Test Task", "code.py"
        )
        res = self.run_cmd(["audit", task_file])
        self.assertTrue(res["success"], res)

        task_id = str(self.get_meta(task_file).get("Id"))
        audit_path = os.path.join(self.dev_tasks_dir, "review", f"{task_id}.audit")
        with open(audit_path) as f:
            audit = json.load(f)
        self.assertEqual(len(audit["patch_sha256"]), 64)
        self.assertNotIn("patch_hash", audit)
        self.assertNotIn("md5", audit)

        patch_path = os.path.join(self.patches_dir(task_file), "code.py.patch")
        with open(patch_path, "a") as f:
            f.write("\n+ tampered line\n")
        res = self.run_cmd(
            ["verify", task_file, "--proof", "Reviewed patches and criteria pass."]
        )
        self.assertFalse(res["success"], res)
        self.assertEqual(res.get("status"), "next_step")
        self.assertIn("audit mismatch", res.get("hint", "").lower())

    def test_cli_approval_uses_sha256_and_tampering_blocks_promotion(self):
        task_file = self.create_and_reach_review(
            "SHA-256 Approval Metadata Test Task", "code.py"
        )
        task_id = str(self.get_meta(task_file).get("Id"))
        self.complete_review_gate(task_file)
        res = self.run_cmd(["move", task_file, "STAGING"])
        self.assertTrue(res["success"], res)
        res = self.run_cmd(["move", task_file, "PR"])
        self.assertTrue(res["success"], res)

        res = self.run_cmd(["modify", task_file, "--approve"])
        self.assertTrue(res["success"], res)

        pr_dir = os.path.join(self.dev_tasks_dir, "pr", task_file)
        with open(os.path.join(pr_dir, "meta.json")) as f:
            metadata = json.load(f)
        self.assertNotIn("ApMd5", metadata)
        hashes = metadata["ApSha256"]
        self.assertTrue(hashes)
        patches_dir = os.path.join(self.dev_tasks_dir, "review", task_id, "patches")
        for patch_name, digest in hashes.items():
            self.assertEqual(len(digest), 64)
            with open(os.path.join(patches_dir, patch_name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), digest)

        patch_path = os.path.join(patches_dir, "code.py.patch")
        with open(patch_path, "a") as f:
            f.write("\n+ tampered line\n")
        res = self.run_cmd(["move", task_file, "PROVISIONING", "--force"])
        self.assertFalse(res["success"], res)
        self.assertEqual(res.get("status"), "next_step")
        self.assertIn("no current explicit approval", res.get("hint", "").lower())

    def test_audit_refreshes_stale_patches_without_round_trip(self):
        """A stale or missing patch set must be regenerated by audit alone.

        Regression: patches kept stale base content while --reviewed/audit
        SHA-256 hashes bound over them, and audit skipped regeneration whenever
        Rc == PASSED, so the stale set could not self-heal.
        """
        task_file = self.create_and_reach_review("Stale Patch Task", "work.py")
        branch = self.get_meta(task_file).get("Br")
        patches_dir = self.patches_dir(task_file)

        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        res = subprocess.run(
            ["git", "diff", "--name-only", f"main...{branch}"],
            cwd=dev_repo,
            capture_output=True,
            text=True,
            check=False,
        )
        changed_files = [f for f in res.stdout.splitlines() if f]
        self.assertTrue(
            changed_files,
            f"branch has changed files vs main (rc={res.returncode}, err={res.stderr})",
        )

        # simulate the stale artifact: corrupt one patch
        target = changed_files[0].replace(os.sep, "_") + ".patch"
        with open(os.path.join(patches_dir, target), "w") as f:
            f.write("stale content from an old base\n")

        # audit alone must refresh it to the branch tip - no state round-trip
        res = self.run_cmd(["audit", task_file])
        self.assertTrue(res["success"], res)
        res = subprocess.run(
            ["git", "diff", f"main..{branch}", "--", changed_files[0]],
            cwd=dev_repo,
            capture_output=True,
            text=True,
            check=False,
        )
        with open(os.path.join(patches_dir, target)) as f:
            self.assertEqual(
                f.read(),
                res.stdout,
                f"patch {target} was not refreshed to the branch tip",
            )
        with open(os.path.join(patches_dir, target)) as fh:
            self.assertNotIn("stale content", fh.read())

        # and again with the regression gate already passed (the Rc==PASSED
        # skip path used to refuse regeneration outright)
        self.complete_review_gate(task_file)
        with open(os.path.join(patches_dir, target), "w") as f:
            f.write("stale content after rc passed\n")
        res = self.run_cmd(["audit", task_file])
        self.assertTrue(res["success"], res)
        with open(os.path.join(patches_dir, target)) as f:
            self.assertNotIn("stale content", f.read())

    def test_non_empty_task_with_missing_patch_set_cannot_use_empty_shortcut(self):
        task_file = self.create_and_reach_review(
            "Missing Patch Enforcement Test Task", "code.py"
        )
        self.complete_review_gate(task_file)
        patches_dir = self.patches_dir(task_file)
        for patch in os.listdir(patches_dir):
            os.remove(os.path.join(patches_dir, patch))

        self.assertTrue(self.get_meta(task_file).get("PatchFiles"))
        from tasks_ai.pipeline import PipelineError, PipelineService

        task_path = os.path.join(self.dev_tasks_dir, "review", task_file)
        pipeline = PipelineService(types.SimpleNamespace(tasks_path=self.dev_tasks_dir))
        with self.assertRaises(PipelineError) as raised:
            pipeline.check_audit_integrity(
                types.SimpleNamespace(tasks_path=self.dev_tasks_dir),
                task_file.split("-", 1)[0],
                task_path,
            )

        self.assertEqual("AUDIT_PATCH_MISSING", raised.exception.code)

    def test_review_reentry_refreshes_branch_changes_and_invalidates_receipts(self):
        task_file = self.create_and_reach_review(
            "Review Reentry Refresh Task", "code.py"
        )
        self.complete_review_gate(task_file)
        worktree = self.get_worktree(task_file)
        with open(os.path.join(worktree, "code.py"), "w") as f:
            f.write("def func():\n    return 2\n")
        subprocess.run(  # noqa: PLW1510
            ["git", "add", "code.py"], cwd=worktree, capture_output=True
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Change reviewed code"],
            cwd=worktree,
            capture_output=True,
        )

        self.reenter_review(task_file)

        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        branch = self.get_meta(task_file).get("Br")
        expected = subprocess.run(
            ["git", "diff", f"main..{branch}", "--", "code.py"],
            cwd=dev_repo,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        patch_path = os.path.join(self.patches_dir(task_file), "code.py.patch")
        with open(patch_path) as f:
            self.assertEqual(f.read(), expected)
        meta = self.get_meta(task_file)
        self.assertFalse(meta.get("Reviewed"))
        self.assertFalse(meta.get("Rc"))
        for patch_info in meta.get("PatchFiles", []):
            self.assertTrue(os.path.exists(patch_info["patch_path"]))
            self.assertNotIn(".ops/staging", patch_info["patch_path"])
        self.assertFalse(
            os.path.exists(
                os.path.join(self.dev_tasks_dir, "review", task_file, "reviews.json")
            )
        )
        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertFalse(res["success"], res)

    def test_review_reentry_prunes_patches_outside_changed_set(self):
        task_file = self.create_and_reach_review(
            "Review Prune Task", ["keep.py", "remove.py"]
        )
        worktree = self.get_worktree(task_file)
        os.remove(os.path.join(worktree, "remove.py"))
        subprocess.run(  # noqa: PLW1510
            ["git", "add", "-A"], cwd=worktree, capture_output=True
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Remove reviewed file"],
            cwd=worktree,
            capture_output=True,
        )

        self.reenter_review(task_file)

        patches_dir = self.patches_dir(task_file)
        patch_names = {
            name for name in os.listdir(patches_dir) if name.endswith(".patch")
        }
        self.assertIn("keep.py.patch", patch_names)
        self.assertNotIn("remove.py.patch", patch_names)

    def test_review_reentry_refreshes_after_main_sync_merge(self):
        task_file = self.create_and_reach_review("Review Sync Merge Task", "code.py")
        self.complete_review_gate(task_file)
        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        subprocess.run(  # noqa: PLW1510
            ["git", "checkout", "main"], cwd=dev_repo, capture_output=True
        )
        with open(os.path.join(dev_repo, "sync.txt"), "w") as f:
            f.write("main moved\n")
        subprocess.run(  # noqa: PLW1510
            ["git", "add", "sync.txt"], cwd=dev_repo, capture_output=True
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Advance main"],
            cwd=dev_repo,
            capture_output=True,
        )

        self.reenter_review(task_file)

        merged = subprocess.run(
            [
                "git",
                "merge-base",
                "--is-ancestor",
                "main",
                self.get_meta(task_file).get("Br"),
            ],
            cwd=dev_repo,
            capture_output=True,
            check=False,
        )
        self.assertEqual(merged.returncode, 0, "task branch did not sync main")
        expected = subprocess.run(
            [
                "git",
                "diff",
                f"main..{self.get_meta(task_file).get('Br')}",
                "--",
                "code.py",
            ],
            cwd=dev_repo,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        patch_path = os.path.join(self.patches_dir(task_file), "code.py.patch")
        with open(patch_path) as f:
            self.assertEqual(f.read(), expected)
        self.assertFalse(self.get_meta(task_file).get("Reviewed"))

    def test_audit_refreshes_new_branch_file_without_manual_deletion(self):
        task_file = self.create_and_reach_review(
            "Audit Refresh New File Task", "code.py"
        )
        self.complete_review_gate(task_file)
        worktree = self.get_worktree(task_file)
        with open(os.path.join(worktree, "new.py"), "w") as f:
            f.write("value = 1\n")
        subprocess.run(  # noqa: PLW1510
            ["git", "add", "new.py"], cwd=worktree, capture_output=True
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "commit", "-m", "Add new file"],
            cwd=worktree,
            capture_output=True,
        )

        res = self.run_cmd(["audit", task_file])
        self.assertTrue(res["success"], res)
        patches_dir = self.patches_dir(task_file)
        self.assertTrue(
            os.path.exists(os.path.join(patches_dir, "new.py.patch")),
            "audit did not add the new branch file",
        )
        self.assertFalse(self.get_meta(task_file).get("Reviewed"))
        self.assertFalse(self.get_meta(task_file).get("Rc"))
        self.assertFalse(
            os.path.exists(
                os.path.join(self.dev_tasks_dir, "review", task_file, "reviews.json")
            )
        )

    def test_regression_check_requires_receipt_for_every_current_patch(self):
        task_file = self.create_and_reach_review("Receipt Coverage Task", "code.py")
        self.complete_review_gate(task_file)
        reviews_path = os.path.join(
            self.dev_tasks_dir, "review", task_file, "reviews.json"
        )
        with open(reviews_path) as f:
            reviews = json.load(f)
        reviews["reviews"] = []
        with open(reviews_path, "w") as f:
            json.dump(reviews, f)

        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertFalse(res["success"], res)
        self.assertIn(
            "do not cover",
            res.get("next_step", "").lower() + " " + res.get("hint", "").lower(),
        )

    # --- per-file review flow (task 376) ---
    def _patches(self, task_file):
        patches_dir = self.patches_dir(task_file)
        return sorted(f for f in os.listdir(patches_dir) if f.endswith(".patch"))

    def _reviews(self, task_file):
        with open(
            os.path.join(self.dev_tasks_dir, "review", task_file, "reviews.json")
        ) as f:
            return json.load(f)

    def _add_patch(self, task_file, name, content):
        """Materialize an extra patch file and register it in PatchFiles."""
        patches_dir = self.patches_dir(task_file)
        with open(os.path.join(patches_dir, f"{name}.patch"), "w") as f:
            f.write(content)
        review_dir = os.path.join(self.dev_tasks_dir, "review", task_file)
        task = FM.load(review_dir)
        task.metadata["PatchFiles"].append(
            {"file": name, "patch_path": os.path.join(patches_dir, f"{name}.patch")}
        )
        FM.dump(task, review_dir)

    def test_review_reads_one_patch_and_records_a_receipt(self):
        task_file = self.create_and_reach_review(
            "Review One Patch Test Task", "code.py"
        )
        patches = self._patches(task_file)
        self.assertTrue(patches, "expected generated patches")

        res = self.run_cmd(["review", task_file])
        self.assertTrue(res["success"], res)
        self.assertEqual(res["data"]["reviewed"], 1)
        self.assertEqual(res["data"]["total"], len(patches))
        self.assertEqual(res["data"]["remaining"], [])
        self.assertEqual(res["data"]["patch"], patches[0])
        self.assertIn("diff", res["data"]["content"])

        reviews = self._reviews(task_file)
        receipt = reviews["reviews"][0]
        self.assertEqual(receipt["patch"], patches[0])
        self.assertEqual(receipt["seq"], 1)
        self.assertIsNone(receipt["prev_hash"])
        with open(os.path.join(self.patches_dir(task_file), patches[0]), "rb") as f:
            patch_bytes = f.read()
        self.assertEqual(receipt["bytes"], len(patch_bytes))
        self.assertEqual(receipt["sha256"], hashlib.sha256(patch_bytes).hexdigest())
        self.assertNotIn("md5", receipt)

    def test_review_is_repeatable_and_reports_finalize(self):
        task_file = self.create_and_reach_review("Repeat Review Report Task", "code.py")
        self.review_every_patch(task_file)
        text = subprocess.run(  # noqa: PLW1510
            [self.script_path, "tasks", "--dev", "review", task_file],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("already reviewed", text.stdout)
        self.assertIn("Finalize the review", text.stdout)

    def test_review_reports_what_is_left_and_refuses_unknown_patches(self):
        task_file = self.create_and_reach_review(
            "Review Remaining Test Task", "code.py"
        )
        res = self.run_cmd(["review", task_file, "not_a_patch.patch"])
        self.assertFalse(res["success"], res)

    def test_finalize_refused_until_every_patch_is_read(self):
        task_file = self.create_and_reach_review("Review Coverage Test Task", "code.py")
        self._add_patch(
            task_file, "extra.py", "diff --git a/extra.py b/extra.py\n+second file\n"
        )
        self.run_cmd(["review", task_file])  # first patch only

        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--reviewed",
                "Read the first patch carefully and nothing else yet.",
            ]
        )
        self.assertFalse(res["success"], res)
        low = res.get("next_step", "").lower() + " " + res.get("hint", "").lower()
        self.assertIn("extra.py.patch", low, f"the unread patch must be named: {res}")

    def test_incidental_open_does_not_satisfy_the_review(self):
        task_file = self.create_and_reach_review("Incidental Open Test Task", "code.py")
        # Every tool that merely opens the file: not a review.
        for patch in self._patches(task_file):
            with open(os.path.join(self.patches_dir(task_file), patch)) as f:
                f.read()

        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--reviewed",
                "I never ran tasks review, only opened the files.",
            ]
        )
        self.assertFalse(res["success"], res)
        self.assertIn("review the remaining", res.get("next_step", "").lower(), res)

    def test_finalize_requires_a_substantive_summary(self):
        task_file = self.create_and_reach_review("Review Summary Test Task", "code.py")
        self.review_every_patch(task_file)

        bare = self.run_cmd(["modify", task_file, "--reviewed"])
        self.assertFalse(bare["success"], bare)
        short = self.run_cmd(["modify", task_file, "--reviewed", "looks fine"])
        self.assertFalse(short["success"], short)

        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--reviewed",
                "Read every patch: the fix is scoped and the tests cover it.",
            ]
        )
        self.assertTrue(res["success"], res)
        self.assertTrue(self.get_meta(task_file).get("Reviewed"))
        self.assertIn("summary", self._reviews(task_file))

    def test_repeating_review_keeps_the_summary(self):
        task_file = self.create_and_reach_review("Repeat Review Test Task", "code.py")
        self.review_every_patch(task_file)
        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--reviewed",
                "Read every patch: the fix is scoped and the tests cover it.",
            ]
        )
        self.assertTrue(res["success"], res)

        res = self.run_cmd(["review", task_file])
        self.assertTrue(res["success"], res)
        self.assertEqual(res["data"]["remaining"], [])
        self.assertIn("summary", self._reviews(task_file))

    def test_tampered_review_record_fails_integrity(self):
        task_file = self.create_and_reach_review(
            "Tampered Review Record Task", "code.py"
        )
        self.review_every_patch(task_file)
        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--reviewed",
                "Read every patch: the fix is scoped and the tests cover it.",
            ]
        )
        self.assertTrue(res["success"], res)
        self.run_cmd(["audit", task_file])
        res = self.run_cmd(
            ["verify", task_file, "--proof", "Reviewed patches and criteria pass."]
        )
        self.assertTrue(res["success"], res)

        reviews_path = os.path.join(
            self.dev_tasks_dir, "review", task_file, "reviews.json"
        )
        with open(reviews_path) as f:
            data = json.load(f)
        data["summary"] = "Rewritten after the fact to dodge the review."
        with open(reviews_path, "w") as f:
            json.dump(data, f)

        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertFalse(res["success"], res)
        self.assertIn(
            "integrity", (res.get("next_step", "") + res.get("hint", "")).lower(), res
        )

    def test_review_rejects_unknown_patch_and_non_review_state(self):
        task_file = self.create_and_reach_review("Review Unknown Patch Task", "code.py")
        res = self.run_cmd(["review", task_file, "not_a_patch.patch"])
        self.assertFalse(res["success"], res)

        back = self.run_cmd(["move", task_file, "TESTING"])
        self.assertTrue(back["success"], back)
        res = self.run_cmd(["review", task_file])
        self.assertFalse(res["success"], res)

    def test_empty_diff_auto_passes_regression_check(self):
        task_file = self.create_and_reach_review(
            "Empty Diff Auto Pass Test Task", "code.py"
        )
        # Simulate "no actual changes to review": clear PatchFiles + patch dir,
        # reset Reviewed/Rc. The gate must auto-pass without a review record.
        review_dir = os.path.join(self.dev_tasks_dir, "review", task_file)
        patches_dir = os.path.join(review_dir, "patches")
        task = FM.load(review_dir)
        task_id = str(task.metadata["Id"])
        audit_path = os.path.join(self.dev_tasks_dir, "review", f"{task_id}.audit")
        task.metadata["PatchFiles"] = []
        task.metadata["Reviewed"] = False
        task.metadata["Rc"] = ""
        FM.dump(task, review_dir)
        if os.path.isdir(patches_dir):
            shutil.rmtree(patches_dir, ignore_errors=True)
        if os.path.exists(audit_path):
            os.remove(audit_path)

        res = self.run_cmd(["modify", task_file, "--regression-check"])
        self.assertTrue(res["success"], res)
        self.assertEqual(self.get_meta(task_file).get("Rc"), "PASSED")

    def test_verify_refreshes_audit_hash_for_rc_passed_patched_task(self):
        """A patched task with Rc=PASSED refreshes its audit hash on re-verify.

        Regression: verify previously skipped update_audit_hash whenever
        RegressionCheck=PASSED, so a changed proof left .audit_hash stale and
        terminal promotion failed with INTEGRITY_MISMATCH.
        """
        task_file = self.create_and_reach_review(
            "Hash Refresh Rc Passed Task", "code.py"
        )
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

        # Terminal integrity must pass without demotion or force transitions.
        import types

        from tasks_ai.pipeline import PipelineService

        pipeline = PipelineService(types.SimpleNamespace(tasks_path=self.dev_tasks_dir))
        pipeline.check_audit_integrity(
            types.SimpleNamespace(tasks_path=self.dev_tasks_dir),
            str(self.get_meta(task_file).get("Id")),
            task_path,
        )


if __name__ == "__main__":
    unittest.main()
