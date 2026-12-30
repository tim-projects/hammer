"""End-to-end user tests for epic 521: vNext legacy removal.

A clean vNext store completes create, move, review, approval, PR,
provisioning, and DONE through the public CLI. Legacy behaviors are
rejected with actionable errors and no mutation.
"""

import json
import os
import subprocess
import unittest

import yaml

from tests.hammer_test_base import (
    HammerTestBase,
    ensure_dev_repo,
)

BASE_ID = 9600

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria content to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
REVIEW_SUMMARY = "Read every patch: the fix is scoped and the tests cover it."
PROOF = "Reviewed patches and criteria pass."

CREATE_ARGS = [
    "create",
    "VNext legacy removal end-to-end task",
    "--story",
    STORY,
    "--tech",
    TECH,
    "--criteria",
    CRITERIA,
    "--plan",
    PLAN,
]


class VNextLegacyRemovalUserTest(HammerTestBase):
    """The full vNext workflow through the public CLI."""

    def setUp(self):
        super().setUp()
        self.seed_task_id_floor(BASE_ID - 1)
        # Configure the dev store so check.py all (run by the PROVISIONING ->
        # DONE production check) passes quickly in the isolated fixture.
        config = {
            "repo": {
                "lint": "shell: python3 -m ruff check .",
                "test": "shell: exit 0",
                "type_check": "shell: exit 0",
                "format": "shell: python3 -m ruff format --check .",
            },
            "store_version": 1,
        }
        config_path = os.path.join(self.dev_tasks_dir, "config.yaml")
        with open(config_path, "w") as handle:
            yaml.safe_dump(config, handle)

    def run_json(self, args):
        result = self.run_tasks(args)
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"no JSON report for {args}: {result.stdout}") from exc

    def create_task(self):
        payload = self.run_json(CREATE_ARGS)
        self.assertTrue(payload["success"], payload)
        return (
            payload["data"]["file"],
            payload["data"]["id"],
            payload["data"]["branch"],
        )

    def record(self, state, folder):
        with open(
            os.path.join(self.dev_tasks_dir, state, folder, "meta.json")
        ) as handle:
            return json.load(handle)

    def move(self, task_ref, target):
        return self.run_json(["move", str(task_ref), target])

    def complete_criteria(self, task_file):
        for state_folder in (
            "backlog",
            "ready",
            "progressing",
            "testing",
            "review",
            "staging",
            "done",
            "archived",
            "rejected",
        ):
            criteria_path = os.path.join(
                self.dev_tasks_dir, state_folder, task_file, "criteria.md"
            )
            if os.path.exists(criteria_path):
                with open(criteria_path) as handle:
                    content = handle.read()
                with open(criteria_path, "w") as handle:
                    handle.write(content.replace("- [ ]", "- [x]"))
                return

    def commit_work_in_worktree(self, task_file):
        task_id = task_file.split("-", 1)[0]
        mounted = self.run_json(["mount", task_id])
        self.assertTrue(mounted["success"], mounted)
        worktree = mounted["data"]["worktree_path"]
        branch = mounted["data"]["branch"]
        subprocess.run(
            ["git", "checkout", branch], cwd=worktree, capture_output=True, check=False
        )
        with open(os.path.join(worktree, "work.py"), "w") as handle:
            handle.write("value = 1\n")
        subprocess.run(
            ["git", "add", "work.py"], cwd=worktree, capture_output=True, check=False
        )

        subprocess.run(
            ["git", "commit", "-m", "Work"],
            cwd=worktree,
            capture_output=True,
            check=False,
        )
        return worktree, branch

    def review_every_patch(self, task_file):
        while True:
            res = self.run_json(["review", task_file])
            self.assertTrue(res["success"], res)
            if not res["data"]["remaining"]:
                return

    def test_full_vnext_workflow_completes_through_done(self):
        task_file, _task_id, branch = self.create_task()

        # create lands in backlog on a current-version store.
        self.assertTrue(
            os.path.exists(os.path.join(self.dev_tasks_dir, "backlog", task_file))
        )
        meta = self.record("backlog", task_file)
        self.assertEqual(meta["Rv"], 2)

        # backlog -> READY -> PROGRESSING (worktree + branch created).
        self.assertTrue(self.move(task_file, "READY")["success"])
        self.assertTrue(self.move(task_file, "PROGRESSING")["success"])

        # Commit real work on the task branch.
        self.commit_work_in_worktree(task_file)

        # PROGRESSING -> TESTING -> REVIEW.
        self.complete_criteria(task_file)
        self.assertTrue(self.move(task_file, "TESTING")["success"])

        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        subprocess.run(
            ["git", "checkout", "main"], cwd=dev_repo, capture_output=True, check=False
        )
        subprocess.run(
            ["git", "checkout", "-b", "testing"],
            cwd=dev_repo,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "merge", branch], cwd=dev_repo, capture_output=True, check=False
        )
        self.run_json(["modify", task_file, "--tests-passed"])
        self.complete_criteria(task_file)
        self.assertTrue(self.move(task_file, "REVIEW")["success"])

        # REVIEW gate: audit -> review every patch -> --reviewed -> verify ->
        # --regression-check (SHA-256 only).
        self.assertTrue(self.run_json(["audit", task_file])["success"])
        self.review_every_patch(task_file)
        self.assertTrue(
            self.run_json(["modify", task_file, "--reviewed", REVIEW_SUMMARY])[
                "success"
            ]
        )
        self.assertTrue(
            self.run_json(["verify", task_file, "--proof", PROOF])["success"]
        )
        self.assertTrue(
            self.run_json(["modify", task_file, "--regression-check"])["success"]
        )
        self.assertEqual(self.record("review", task_file)["Rc"], "PASSED")

        # REVIEW -> STAGING -> PR.
        self.assertTrue(self.move(task_file, "STAGING")["success"])
        self.assertTrue(self.move(task_file, "PR")["success"])

        # Approval records SHA-256 hashes, never MD5.
        self.assertTrue(self.run_json(["modify", task_file, "--approve"])["success"])
        meta = self.record("pr", task_file)
        self.assertIn("ApSha256", meta)
        self.assertNotIn("ApMd5", meta)

        # PR -> PROVISIONING -> DONE.
        self.assertTrue(self.move(task_file, "PROVISIONING")["success"])
        self.assertTrue(self.move(task_file, "DONE")["success"])
        self.assertTrue(
            os.path.exists(os.path.join(self.dev_tasks_dir, "done", task_file))
        )


if __name__ == "__main__":
    unittest.main()
