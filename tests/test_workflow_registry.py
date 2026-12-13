"""Focused tests for the versioned type-to-workflow registry."""

import json
import os
import unittest

from tasks_ai.workflows import (
    WORKFLOW_ID_KEY,
    WORKFLOW_REGISTRY,
    WORKFLOW_TYPES,
    WORKFLOW_VERSION_KEY,
    WorkflowError,
    workflow_for_metadata,
    workflow_for_type,
    workflow_metadata,
)
from tests.hammer_test_base import HammerTestBase

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
REPRO = "Sufficiently long reproduction details here to pass validation"


class WorkflowRegistryTest(unittest.TestCase):
    def test_registry_has_eight_distinct_versioned_workflows(self):
        self.assertEqual(
            {
                "task",
                "code",
                "issue",
                "docs",
                "epic",
                "test",
                "cyber",
                "goal",
            },
            set(WORKFLOW_TYPES),
        )
        self.assertEqual(set(WORKFLOW_TYPES), set(WORKFLOW_REGISTRY))
        identities = {
            (definition.identity, definition.version)
            for definition in WORKFLOW_REGISTRY.values()
        }
        self.assertEqual(len(WORKFLOW_TYPES), len(identities))

    def test_metadata_routing_is_authoritative_and_rejects_mismatches(self):
        metadata = {"Ty": "docs", **workflow_metadata("docs")}
        definition = workflow_for_metadata(metadata)
        self.assertEqual("docs", definition.task_type)
        self.assertEqual("documentation-workflow", definition.identity)

        metadata[WORKFLOW_ID_KEY] = "code-delivery-workflow"
        with self.assertRaises(WorkflowError):
            workflow_for_metadata(metadata)

        metadata = {"Ty": "docs", WORKFLOW_ID_KEY: "documentation-workflow"}
        with self.assertRaises(WorkflowError):
            workflow_for_metadata(metadata)

    def test_unknown_workflow_fails_closed(self):
        with self.assertRaises(WorkflowError):
            workflow_for_type("unknown")
        with self.assertRaises(WorkflowError):
            workflow_for_metadata(
                {
                    "Ty": "docs",
                    WORKFLOW_ID_KEY: "missing-workflow",
                    WORKFLOW_VERSION_KEY: 1,
                }
            )


class WorkflowRegistryUserTest(HammerTestBase):
    def create(self, title, task_type):
        result = self.run_tasks(
            [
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
            + (["--repro", REPRO] if task_type == "issue" else [])
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)["data"]

    def metadata(self, task_file):
        with open(
            os.path.join(self.dev_tasks_dir, "backlog", task_file, "meta.json"),
            encoding="utf-8",
        ) as handle:
            return json.load(handle)

    def test_new_records_persist_workflow_identity_and_version(self):
        for task_type in WORKFLOW_TYPES:
            with self.subTest(task_type=task_type):
                created = self.create(
                    f"Create a {task_type} workflow record", task_type
                )
                metadata = self.metadata(created["file"])
                definition = workflow_for_type(task_type)
                self.assertEqual(task_type, metadata["Ty"])
                self.assertEqual(definition.identity, metadata[WORKFLOW_ID_KEY])
                self.assertEqual(definition.version, metadata[WORKFLOW_VERSION_KEY])

    def test_conversion_replaces_workflow_metadata(self):
        created = self.create("Convert this workflow record", "task")
        result = self.run_tasks(["modify", str(created["id"]), "--type", "cyber"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        metadata = self.metadata(created["file"])
        definition = workflow_for_type("cyber")
        self.assertEqual("cyber", metadata["Ty"])
        self.assertEqual(definition.identity, metadata[WORKFLOW_ID_KEY])
        self.assertEqual(definition.version, metadata[WORKFLOW_VERSION_KEY])

    def test_list_show_and_status_report_the_selected_workflow(self):
        created = self.create("Report this workflow record", "docs")
        expected = workflow_for_type("docs")

        listing = self.run_tasks(["list"])
        records = [
            record
            for state_records in json.loads(listing.stdout)["data"].values()
            for record in state_records
        ]
        record = next(item for item in records if item["id"] == created["id"])
        self.assertEqual(expected.identity, record["workflow"])
        self.assertEqual(expected.version, record["workflow_version"])

        shown = self.run_tasks(["show", str(created["id"])])
        payload = json.loads(shown.stdout)["data"]
        self.assertEqual(expected.identity, payload["workflow"])
        self.assertEqual(expected.version, payload["workflow_version"])

        status = self.run_tasks(["status", "--all"])
        row = next(
            item
            for item in json.loads(status.stdout)["data"]["tasks"]
            if item["id"] == created["id"]
        )
        self.assertEqual(expected.identity, row["workflow"])
        self.assertEqual(expected.version, row["workflow_version"])

    def test_invalid_workflow_metadata_blocks_moves_without_mutation(self):
        created = self.create("Route this invalid workflow record", "task")
        path = os.path.join(self.dev_tasks_dir, "backlog", created["file"], "meta.json")
        with open(path, encoding="utf-8") as handle:
            metadata = json.load(handle)
        metadata[WORKFLOW_ID_KEY] = "missing-workflow"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(metadata, handle)

        result = self.run_tasks(["move", str(created["id"]), "READY"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid task workflow", result.stdout + result.stderr)
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    self.dev_tasks_dir, "backlog", created["file"], "meta.json"
                )
            )
        )


if __name__ == "__main__":
    unittest.main()
