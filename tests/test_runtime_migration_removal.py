"""Regression tests for task 527: runtime migrations are removed."""

import json
import os
import unittest

from tasks_ai.version import RECORD_VERSION
from tests.hammer_test_base import HammerTestBase


class RuntimeMigrationRemovalTest(HammerTestBase):
    def setUp(self):
        super().setUp()
        self.legacy_files = [
            os.path.join(self.dev_tasks_dir, ".task_counter"),
            os.path.join(self.dev_tasks_dir, "worktrees.json"),
        ]

    def snapshot(self):
        return {
            path: open(path, "rb").read() if os.path.isfile(path) else None
            for path in self.legacy_files
        }

    def test_commands_do_not_remove_legacy_identity_files(self):
        before = self.snapshot()
        payload = self.run_tasks(["list"])
        self.assertEqual(payload.returncode, 0, payload.stdout + payload.stderr)
        self.assertEqual(before, self.snapshot())

    def test_init_does_not_remove_legacy_identity_files(self):
        before = self.snapshot()
        payload = self.run_tasks(["init", "--force"])
        self.assertEqual(payload.returncode, 0, payload.stdout + payload.stderr)
        self.assertEqual(before, self.snapshot())

    def test_live_layout_is_rejected_without_being_migrated(self):
        live = os.path.join(self.dev_tasks_dir, "live", "1-task-legacy-live")
        os.makedirs(live)
        with open(os.path.join(live, "meta.json"), "w") as handle:
            json.dump({"Id": 1, "St": "DONE", "Rv": RECORD_VERSION}, handle)

        payload = self.run_tasks(["list"])

        self.assertEqual(payload.returncode, 1, payload.stdout)
        self.assertEqual(
            json.loads(payload.stdout)["error_code"],
            "LEGACY_STORE_LAYOUT_UNSUPPORTED",
        )
        self.assertTrue(os.path.isdir(live), "the legacy task must remain in live/")
        self.assertFalse(
            os.path.exists(
                os.path.join(self.dev_tasks_dir, "done", "1-task-legacy-live")
            ),
            "the legacy task must not be migrated",
        )

    def test_doctor_rejects_a_legacy_slug_branch_without_rewriting_it(self):
        created = json.loads(
            self.run_tasks(
                [
                    "create",
                    "Legacy branch doctor rejection task title",
                    "--story",
                    "Sufficiently long story content here to pass validation",
                    "--tech",
                    "Sufficiently long technical description here to pass validation",
                    "--criteria",
                    "Sufficiently long acceptance criteria content to pass validation",
                    "--plan",
                    "Sufficiently long planning details here to pass validation",
                ]
            ).stdout
        )
        record = created["data"]["file"]
        meta_path = os.path.join(self.dev_tasks_dir, "backlog", record, "meta.json")
        with open(meta_path) as handle:
            metadata = json.load(handle)
        legacy_branch = record
        metadata["Br"] = legacy_branch
        with open(meta_path, "w") as handle:
            json.dump(metadata, handle)

        payload = self.run_tasks(["doctor", "--fix"])

        self.assertEqual(payload.returncode, 1, payload.stdout)
        self.assertEqual(
            json.loads(payload.stdout)["error_code"], "LEGACY_RECORD_UNSUPPORTED"
        )
        with open(meta_path) as handle:
            self.assertEqual(json.load(handle)["Br"], legacy_branch)

    def test_doctor_rejects_a_legacy_record_without_rewriting_it(self):
        created = json.loads(
            self.run_tasks(
                [
                    "create",
                    "Legacy record doctor rejection task title",
                    "--story",
                    "Sufficiently long story content here to pass validation",
                    "--tech",
                    "Sufficiently long technical description here to pass validation",
                    "--criteria",
                    "Sufficiently long acceptance criteria content to pass validation",
                    "--plan",
                    "Sufficiently long planning details here to pass validation",
                ]
            ).stdout
        )
        record = created["data"]["file"]
        meta_path = os.path.join(self.dev_tasks_dir, "backlog", record, "meta.json")
        with open(meta_path) as handle:
            metadata = json.load(handle)
        metadata.pop("Rv")
        with open(meta_path, "w") as handle:
            json.dump(metadata, handle)

        payload = self.run_tasks(["doctor", "--fix"])

        self.assertEqual(payload.returncode, 1, payload.stdout)
        self.assertEqual(
            json.loads(payload.stdout)["error_code"], "RECORD_VERSION_UNSUPPORTED"
        )
        with open(meta_path) as handle:
            self.assertNotIn("Rv", json.load(handle))

    def test_current_delete_mark_confirmation_still_works(self):
        created = json.loads(
            self.run_tasks(
                [
                    "create",
                    "Current delete mark behavior task title",
                    "--story",
                    "Sufficiently long story content here to pass validation",
                    "--tech",
                    "Sufficiently long technical description here to pass validation",
                    "--criteria",
                    "Sufficiently long acceptance criteria content to pass validation",
                    "--plan",
                    "Sufficiently long planning details here to pass validation",
                ]
            ).stdout
        )
        task_id = created["data"]["id"]
        marked = json.loads(self.run_tasks(["delete", str(task_id)]).stdout)
        code = marked["data"]["delete_code"]
        # Permanent deletion is refused by task 378: confirmation is automation-only.
        deleted = json.loads(
            self.run_tasks(["delete", str(task_id), "--confirm", code]).stdout
        )
        self.assertFalse(deleted["success"], deleted)
        self.assertEqual(deleted["error_code"], "MANUAL_DELETE_FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
