"""User tests for task 649's fast normalized board status report."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from tasks_ai.commands import status as status_cmd
from tasks_ai.store_inventory import StoreInventory
from tests.hammer_test_base import HammerTestBase


class StatusReportingTest(HammerTestBase):
    def setUp(self):
        super().setUp()
        self.seed_task_id_floor(9000)

    def status(self, *args):
        result = self.run_tasks(["status", *args])
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["success"])
        return payload["data"]

    def create_task(self, title="Status reporting user test task"):
        result = self.run_tasks(
            [
                "create",
                title,
                "--type",
                "epic",
                "--story",
                "Sufficiently long story content here to pass validation",
                "--tech",
                "Sufficiently long technical description here to pass validation",
                "--criteria",
                "- [x] First criterion\n- [ ] Second criterion",
                "--plan",
                "Sufficiently long planning details here to pass validation",
            ]
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["data"]["file"]

    def task_path(self, filename):
        for state in os.listdir(self.dev_tasks_dir):
            candidate = os.path.join(self.dev_tasks_dir, state, filename)
            if os.path.isdir(candidate):
                return candidate
        self.fail(f"task directory not found: {filename}")

    def move_to_state(self, filename, state):
        result = self.run_tasks(["move", filename.split("-", 1)[0], state])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_empty_board_has_normalized_empty_report(self):
        data = self.status()
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["scope"], "actionable")
        self.assertEqual(data["summary"]["task_count"], 0)
        self.assertEqual(data["summary"]["counts_by_state"], {})
        self.assertEqual(data["tasks"], [])
        self.assertEqual(data["issues"], [])

    def test_normal_board_reports_stable_fields_and_scope(self):
        filename = self.create_task()
        self.move_to_state(filename, "READY")
        data = self.status()
        self.assertEqual(data["summary"]["counts_by_state"], {"READY": 1})
        self.assertEqual(len(data["tasks"]), 1)
        row = data["tasks"][0]
        for field in (
            "id",
            "title",
            "type",
            "state",
            "folder_state",
            "priority",
            "branch",
            "parent",
            "blocked_by",
            "blocker_states",
            "blockers_satisfied",
            "criteria",
            "gates",
            "worktree_path",
            "next_action",
            "integrity",
        ):
            self.assertIn(field, row)
        self.assertEqual(row["criteria"], {"completed": 1, "total": 2})
        self.assertTrue(row["state_matches"])
        self.assertEqual(row["integrity"]["status"], "ok")

        all_data = self.status("--all")
        self.assertEqual(all_data["scope"], "all")
        self.assertEqual(len(all_data["tasks"]), 1)

    def test_backlog_is_counted_but_not_returned_by_default(self):
        self.create_task()
        data = self.status()
        self.assertEqual(data["summary"]["counts_by_state"], {"BACKLOG": 1})
        self.assertEqual(data["tasks"], [])
        self.assertEqual(len(self.status("--all")["tasks"]), 1)

    def test_corrupt_and_missing_metadata_remain_visible_with_issues(self):
        corrupt = self.create_task("Corrupt status reporting task")
        corrupt_path = self.task_path(corrupt)
        with open(os.path.join(corrupt_path, "meta.json"), "w") as handle:
            handle.write("not json")
        missing = self.create_task("Missing status reporting task")
        missing_path = self.task_path(missing)
        os.remove(os.path.join(missing_path, "meta.json"))

        data = self.status()
        ids = {row["id"] for row in data["tasks"]}
        self.assertIn(int(corrupt.split("-", 1)[0]), ids)
        self.assertIn(int(missing.split("-", 1)[0]), ids)
        codes = {issue["code"] for issue in data["issues"]}
        self.assertIn("INVALID_METADATA", codes)
        self.assertIn("MISSING_METADATA", codes)

    def test_state_mismatch_and_duplicate_ids_are_issues_and_rows(self):
        first = self.create_task("First duplicate status reporting task")
        second = self.create_task("Second duplicate status reporting task")
        first_path = self.task_path(first)
        with open(os.path.join(first_path, "meta.json")) as handle:
            metadata = json.load(handle)
        metadata["Id"] = int(second.split("-", 1)[0])
        metadata["St"] = "PROGRESSING"
        with open(os.path.join(first_path, "meta.json"), "w") as handle:
            json.dump(metadata, handle)

        data = self.status()
        codes = {issue["code"] for issue in data["issues"]}
        self.assertIn("STATE_MISMATCH", codes)
        self.assertIn("DUPLICATE_ID", codes)
        mismatched = [row for row in data["tasks"] if not row["state_matches"]]
        self.assertEqual(len(mismatched), 1)
        self.assertEqual(mismatched[0]["state"], "PROGRESSING")
        self.assertEqual(mismatched[0]["folder_state"], "BACKLOG")

    def test_blocked_task_exposes_blocker_facts(self):
        blocker = self.create_task("Blocker status reporting task")
        blocked = self.create_task("Blocked status reporting task")
        result = self.run_tasks(
            ["link", blocked.split("-", 1)[0], blocker.split("-", 1)[0]]
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.move_to_state(blocked, "READY")
        row = self.status()["tasks"][0]
        self.assertEqual(row["blocked_by"], [int(blocker.split("-", 1)[0])])
        self.assertEqual(row["blocker_states"][0]["state"], "BACKLOG")
        self.assertFalse(row["blockers_satisfied"])
        self.assertIn(row["id"], self.status()["summary"]["blocked_task_ids"])

    def test_review_artifact_directory_is_not_a_task(self):
        review_path = os.path.join(self.dev_tasks_dir, "review", "999")
        os.makedirs(os.path.join(review_path, "patches"))
        with open(os.path.join(review_path, "patches", "feature.patch"), "w") as handle:
            handle.write("patch")
        data = self.status("--all")
        self.assertNotIn(999, [row["id"] for row in data["tasks"]])
        self.assertNotIn("REVIEW", data["summary"]["counts_by_state"])

    def test_status_uses_one_inventory_and_one_worktree_lookup(self):
        captured = {}

        class FakeCLI:
            tasks_path = tempfile.gettempdir()
            context = type("Context", (), {"main_repo_root": tempfile.gettempdir()})()

            def finish(self, data):
                captured["data"] = data

        with (
            patch(
                "tasks_ai.commands.status.inventory_store",
                return_value=StoreInventory(records=[], issues=[]),
            ) as inventory,
            patch.object(status_cmd, "_worktree_paths", return_value={}) as worktrees,
        ):
            status_cmd.run(FakeCLI())
        inventory.assert_called_once_with(tempfile.gettempdir())
        worktrees.assert_called_once()
        self.assertEqual(captured["data"]["tasks"], [])

    def test_status_is_read_only_and_does_not_clear_delete_marks(self):
        filename = self.create_task()
        path = self.task_path(filename)
        with open(os.path.join(path, "meta.json")) as handle:
            metadata = json.load(handle)
        metadata["DeleteCode"] = "DELETE"
        with open(os.path.join(path, "meta.json"), "w") as handle:
            json.dump(metadata, handle)
        before = os.stat(os.path.join(path, "meta.json"))
        self.status()
        with open(os.path.join(path, "meta.json")) as handle:
            self.assertEqual(json.load(handle)["DeleteCode"], "DELETE")
        self.assertEqual(
            os.stat(os.path.join(path, "meta.json")).st_mtime_ns, before.st_mtime_ns
        )

    def test_list_json_keeps_state_keys_and_excludes_review_artifacts(self):
        corrupt = self.create_task("Corrupt list reporting task")
        corrupt_path = self.task_path(corrupt)
        with open(os.path.join(corrupt_path, "meta.json"), "w") as handle:
            handle.write("not json")
        review_path = os.path.join(self.dev_tasks_dir, "review", "998")
        os.makedirs(review_path)
        result = self.run_tasks(["list"])
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)["data"]
        self.assertEqual(set(data), {"BACKLOG"})
        self.assertNotIn("REVIEW", data)
        row = next(item for item in data["BACKLOG"] if item["file"] == corrupt)
        self.assertEqual(row["id"], int(corrupt.split("-", 1)[0]))
        self.assertEqual(row["summary"], "CORRUPTED TASK")
        self.assertEqual(row["branch"], f"{row['id']}-PROGRESSING")

    def test_status_reports_gate_flags_and_deterministic_order(self):
        first = self.create_task("First ordered status reporting task")
        second = self.create_task("Second ordered status reporting task")
        self.move_to_state(first, "READY")
        self.move_to_state(second, "READY")
        first_path = self.task_path(first)
        with open(os.path.join(first_path, "meta.json")) as handle:
            metadata = json.load(handle)
        metadata.update(
            {
                "Tp": True,
                "Rc": "PASSED",
                "Reviewed": True,
                "Ap": "APPROVED",
            }
        )
        with open(os.path.join(first_path, "meta.json"), "w") as handle:
            json.dump(metadata, handle)

        rows = self.status()["tasks"]
        self.assertEqual([row["id"] for row in rows], sorted(row["id"] for row in rows))
        first_row = next(row for row in rows if row["id"] == metadata["Id"])
        self.assertEqual(
            first_row["gates"],
            {
                "tests_passed": True,
                "regression_check": True,
                "reviewed": True,
                "approved": True,
            },
        )

    def test_show_all_contract_is_unchanged(self):
        filename = self.create_task()
        result = self.run_tasks(["show", "--all"])
        self.assertEqual(result.returncode, 0, result.stderr)
        records = json.loads(result.stdout)["data"]
        record = next(item for item in records if item["name"] == filename)
        self.assertEqual(
            set(record),
            {
                "state",
                "file",
                "name",
                "type",
                "branch",
                "metadata",
                "raw_metadata",
                "files",
            },
        )
        self.assertIn("story", record["files"])
        self.assertIn("criteria", record["files"])


if __name__ == "__main__":
    unittest.main()
