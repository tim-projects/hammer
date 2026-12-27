"""User-level coverage for task 661's type-to-workflow routing."""

import json
import os
import unittest
from pathlib import Path

from tests.hammer_test_base import HammerTestBase

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
REPRO = "Sufficiently long reproduction details here to pass validation"

EXPECTED_WORKFLOWS = {
    "task": "generic-task-workflow",
    "code": "code-delivery-workflow",
    "issue": "issue-resolution-workflow",
    "docs": "documentation-workflow",
    "epic": "epic-delivery-workflow",
    "test": "test-delivery-workflow",
    "cyber": "cybersecurity-assessment-workflow",
    "goal": "goal-achievement-workflow",
}


class Task662UserTests(HammerTestBase):
    def create(self, title, task_type):
        args = [
            "create",
            title,
            "--type",
            task_type,
            "--story",
            STORY,
            "--tech",
            TECH,
            "--criteria",
            CRITERIA,
            "--plan",
            PLAN,
        ]
        if task_type == "issue":
            args.extend(["--repro", REPRO])
        result = self._run_tasks(args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)["data"]

    def metadata_path(self, task_file):
        return os.path.join(self.dev_tasks_dir, "backlog", task_file, "meta.json")

    def metadata(self, task_file):
        with open(self.metadata_path(task_file), encoding="utf-8") as handle:
            return json.load(handle)

    def write_metadata(self, task_file, metadata):
        with open(self.metadata_path(task_file), "w", encoding="utf-8") as handle:
            json.dump(metadata, handle)

    def test_cli_persists_distinct_routing_for_exactly_eight_public_types(self):
        identities = set()
        for task_type, expected_identity in EXPECTED_WORKFLOWS.items():
            with self.subTest(task_type=task_type):
                created = self.create(
                    f"Create a routed {task_type} workflow record", task_type
                )
                metadata = self.metadata(created["file"])
                self.assertEqual(task_type, metadata["Ty"])
                self.assertEqual(expected_identity, metadata["Wf"])
                self.assertEqual(1, metadata["Wv"])
                identities.add(metadata["Wf"])

        self.assertEqual(set(EXPECTED_WORKFLOWS.values()), identities)
        self.assertEqual(8, len(identities))

        rejected = self._run_tasks(
            ["create", "Reject an unknown workflow type", "--type", "bug"]
        )
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("invalid choice", rejected.stdout + rejected.stderr)

    def test_conversion_and_read_surfaces_report_the_selected_workflow(self):
        created = self.create("Convert this routed workflow record", "task")
        result = self._run_tasks(["modify", str(created["id"]), "--type", "goal"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        metadata = self.metadata(created["file"])
        self.assertEqual("goal", metadata["Ty"])
        self.assertEqual("goal-achievement-workflow", metadata["Wf"])
        self.assertEqual(1, metadata["Wv"])

        listing = self._run_tasks(["list"])
        records = [
            record
            for state_records in json.loads(listing.stdout)["data"].values()
            for record in state_records
        ]
        listed = next(record for record in records if record["id"] == created["id"])
        self.assertEqual("goal-achievement-workflow", listed["workflow"])
        self.assertEqual(1, listed["workflow_version"])

        shown = self._run_tasks(["show", str(created["id"])])
        payload = json.loads(shown.stdout)["data"]
        self.assertEqual("goal-achievement-workflow", payload["workflow"])
        self.assertEqual(1, payload["workflow_version"])

        status = self._run_tasks(["status", "--all"])
        row = next(
            item
            for item in json.loads(status.stdout)["data"]["tasks"]
            if item["id"] == created["id"]
        )
        self.assertEqual("goal-achievement-workflow", row["workflow"])
        self.assertEqual(1, row["workflow_version"])

    def test_invalid_workflow_metadata_blocks_moves_without_mutation(self):
        created = self.create("Route this invalid workflow record", "task")
        original = self.metadata(created["file"])
        invalid_variants = (
            {**original, "Wf": "missing-workflow"},
            {**original, "Wv": 99},
            {**original, "Wf": "code-delivery-workflow"},
            {key: value for key, value in original.items() if key != "Wv"},
        )

        for metadata in invalid_variants:
            with self.subTest(workflow=metadata.get("Wf"), version=metadata.get("Wv")):
                self.write_metadata(created["file"], metadata)
                before = Path(self.metadata_path(created["file"])).read_bytes()
                result = self._run_tasks(["move", str(created["id"]), "READY"])
                after = Path(self.metadata_path(created["file"])).read_bytes()

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Invalid task workflow", result.stdout + result.stderr)
                self.assertEqual(before, after)
                self.assertTrue(
                    os.path.exists(
                        os.path.join(
                            self.dev_tasks_dir, "backlog", created["file"], "meta.json"
                        )
                    )
                )

    def test_doctor_and_cleanup_report_invalid_workflow_metadata(self):
        created = self.create("Diagnose this invalid workflow record", "docs")
        metadata = self.metadata(created["file"])
        self.write_metadata(created["file"], {**metadata, "Wf": "missing-workflow"})

        doctor = self._run_tasks(["doctor"])
        self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)
        bugs = json.loads(doctor.stdout)["data"]["bugs"]
        self.assertTrue(
            any("workflow metadata" in bug["title"] for bug in bugs),
            bugs,
        )

        cleanup = self._run_tasks(["cleanup", "--dry-run"])
        self.assertNotEqual(cleanup.returncode, 0)
        self.assertIn("Invalid task workflow", cleanup.stdout + cleanup.stderr)


if __name__ == "__main__":
    unittest.main()
