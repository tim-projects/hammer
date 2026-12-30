"""User tests for task 528: legacy task stores are never migrated at runtime."""

import hashlib
import json
import os
import unittest

from tasks_ai.version import RECORD_VERSION
from tests.hammer_test_base import HammerTestBase

BASE_ID = 9800


class RuntimeMigrationRemovalUserTest(HammerTestBase):
    """Drive public commands against representative legacy task stores."""

    def setUp(self):
        super().setUp()
        self.seed_task_id_floor(BASE_ID - 1)

    def run_json(self, args):
        result = self.run_tasks(args)
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"no JSON report for {args}: {result.stdout}") from exc
        return result, payload

    def create_current_task(self, title):
        result, payload = self.run_json(
            [
                "create",
                title,
                "--story",
                "Sufficiently long story content here to pass validation",
                "--tech",
                "Sufficiently long technical description here to pass validation",
                "--criteria",
                "Sufficiently long acceptance criteria content to pass validation",
                "--plan",
                "Sufficiently long planning details here to pass validation",
            ]
        )
        self.assertEqual(result.returncode, 0, payload)
        self.assertTrue(payload["success"], payload)
        return payload["data"]["id"], payload["data"]["file"]

    @staticmethod
    def tree_snapshot(root):
        found = {}
        for base, dirs, names in os.walk(root):
            dirs[:] = [name for name in dirs if name not in {".git", ".hammer-lock"}]
            for name in names:
                path = os.path.join(base, name)
                with open(path, "rb") as handle:
                    found[os.path.relpath(path, root)] = hashlib.sha256(
                        handle.read()
                    ).hexdigest()
        return found

    def test_legacy_live_store_is_rejected_without_being_moved_or_deleted(self):
        live = os.path.join(self.dev_tasks_dir, "live", "1-task-legacy-live")
        os.makedirs(live)
        with open(os.path.join(live, "meta.json"), "w") as handle:
            json.dump(
                {
                    "Id": 1,
                    "Ti": "Legacy live task title",
                    "St": "DONE",
                    "Br": "1-PROGRESSING",
                    "Rv": RECORD_VERSION,
                },
                handle,
            )
        before = self.tree_snapshot(self.dev_tasks_dir)

        for command in (
            ["list"],
            ["create", "Rejected while legacy live store exists"],
            ["delete", "1"],
        ):
            result, payload = self.run_json(command)
            self.assertEqual(result.returncode, 1, payload)
            self.assertFalse(payload["success"], payload)
            self.assertEqual(
                payload["error_code"], "LEGACY_STORE_LAYOUT_UNSUPPORTED", payload
            )

        self.assertEqual(before, self.tree_snapshot(self.dev_tasks_dir))
        self.assertTrue(os.path.isdir(live), "the legacy task must remain in live/")
        self.assertFalse(
            os.path.exists(
                os.path.join(self.dev_tasks_dir, "done", "1-task-legacy-live")
            ),
            "the legacy task must not be moved to done/",
        )

    def test_commands_do_not_remove_legacy_counters_or_worktree_manifest(self):
        legacy_files = {
            ".task_counter": b"41\n",
            "task_counter": b"41\n",
            "worktrees.json": b'{"9800": "9800-PROGRESSING"}\n',
        }
        for name, content in legacy_files.items():
            with open(os.path.join(self.dev_tasks_dir, name), "wb") as handle:
                handle.write(content)

        result, payload = self.run_json(["list"])
        self.assertEqual(result.returncode, 0, payload)
        self.create_current_task("Current task beside legacy identity files")
        result, payload = self.run_json(["init"])
        self.assertEqual(result.returncode, 1, payload)
        self.assertEqual(payload["error_code"], "DEV_ALREADY_INITIALIZED", payload)

        for name, content in legacy_files.items():
            with open(os.path.join(self.dev_tasks_dir, name), "rb") as handle:
                self.assertEqual(handle.read(), content, f"{name} must be preserved")

    def test_doctor_rejects_a_legacy_slug_branch_without_rewriting_the_record(self):
        task_id, record = self.create_current_task(
            "Legacy slug branch doctor rejection task title"
        )
        meta_path = os.path.join(self.dev_tasks_dir, "backlog", record, "meta.json")
        with open(meta_path) as handle:
            metadata = json.load(handle)
        legacy_branch = record
        metadata["Br"] = legacy_branch
        with open(meta_path, "w") as handle:
            json.dump(metadata, handle)
        with open(meta_path, "rb") as handle:
            before = handle.read()

        result, payload = self.run_json(["doctor", "--fix"])

        self.assertEqual(result.returncode, 1, payload)
        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "LEGACY_RECORD_UNSUPPORTED", payload)
        with open(meta_path, "rb") as handle:
            self.assertEqual(handle.read(), before)
        self.assertTrue(
            os.path.isdir(os.path.join(self.dev_tasks_dir, "backlog", record))
        )
        self.assertTrue(task_id)

    def test_old_record_is_rejected_without_being_rewritten(self):
        task_id, record = self.create_current_task(
            "Old record migration rejection task title"
        )
        meta_path = os.path.join(self.dev_tasks_dir, "backlog", record, "meta.json")
        with open(meta_path) as handle:
            metadata = json.load(handle)
        metadata["Rv"] = RECORD_VERSION - 1
        metadata["ApMd5"] = {"example.patch": "0" * 32}
        with open(meta_path, "w") as handle:
            json.dump(metadata, handle)
        with open(meta_path, "rb") as handle:
            before = handle.read()

        result, payload = self.run_json(["move", str(task_id), "PROGRESSING"])

        self.assertEqual(result.returncode, 1, payload)
        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "RECORD_VERSION_UNSUPPORTED", payload)
        with open(meta_path, "rb") as handle:
            self.assertEqual(handle.read(), before)
        self.assertTrue(
            os.path.isdir(os.path.join(self.dev_tasks_dir, "backlog", record))
        )

    def test_current_delete_mark_and_confirmation_remain_operational(self):
        task_id, record = self.create_current_task(
            "Current delete mark behavior task title"
        )

        result, marked = self.run_json(["delete", str(task_id)])
        self.assertEqual(result.returncode, 0, marked)
        self.assertEqual(marked["data"]["state"], "REJECTED", marked)
        delete_code = marked["data"]["delete_code"]
        self.assertTrue(delete_code)

        # Permanent deletion is refused by task 378: confirmation is automation-only.
        result, deleted = self.run_json(
            ["delete", str(task_id), "--confirm", delete_code]
        )
        self.assertEqual(result.returncode, 1, deleted)
        self.assertFalse(deleted["success"], deleted)
        self.assertEqual(deleted["error_code"], "MANUAL_DELETE_FORBIDDEN", deleted)
        # Record remains in REJECTED for automatic cleanup after the grace period.
        self.assertTrue(
            os.path.exists(os.path.join(self.dev_tasks_dir, "rejected", record))
        )


if __name__ == "__main__":
    unittest.main()
