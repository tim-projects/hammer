"""User-level coverage for the first-class epic task type."""

import json
import os

from tests.hammer_test_base import HammerTestBase

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
REPRO = "Sufficiently long reproduction details here to pass validation"


class EpicTaskTypeTest(HammerTestBase):
    def create(self, title, task_type="task", parent=None):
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
        if parent is not None:
            args.extend(["--parent", str(parent)])
        result = self.run_tasks(args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def backlog_records(self):
        backlog = os.path.join(self.dev_tasks_dir, "backlog")
        return [
            name
            for name in os.listdir(backlog)
            if os.path.isdir(os.path.join(backlog, name)) and name[0].isdigit()
        ]

    def metadata(self, task_file):
        with open(
            os.path.join(self.dev_tasks_dir, "backlog", task_file, "meta.json"),
            encoding="utf-8",
        ) as handle:
            return json.load(handle)

    def test_epic_creation_allocates_and_creates_exactly_one_record(self):
        result = self.create("Coordinate the epic delivery work", "epic")
        payload = json.loads(result.stdout)["data"]

        self.assertEqual(payload["type"], "epic")
        self.assertEqual(self.backlog_records(), [payload["file"]])
        metadata = self.metadata(payload["file"])
        self.assertEqual(metadata["Ty"], "epic")
        self.assertEqual(metadata["Id"], payload["id"])

    def test_normal_task_and_issue_creation_retain_pairing(self):
        task = json.loads(self.create("Deliver a normal task").stdout)["data"]
        issue = json.loads(self.create("Deliver an issue", "issue").stdout)["data"]

        records = self.backlog_records()
        self.assertEqual(len(records), 4)
        self.assertIn(task["file"], records)
        self.assertIn(issue["file"], records)
        self.assertEqual(len([name for name in records if "-task-" in name]), 3)
        self.assertEqual(len([name for name in records if "-issue-" in name]), 1)

    def test_existing_task_converts_to_epic_without_changing_identity_or_relationships(
        self,
    ):
        parent = json.loads(self.create("Coordinate the parent epic", "epic").stdout)[
            "data"
        ]
        task = json.loads(
            self.create("Convert this focused task", parent=parent["id"]).stdout
        )["data"]
        before = self.metadata(task["file"])
        history_before = os.path.join(
            self.dev_tasks_dir, "backlog", task["file"], "progress.md"
        )
        with open(history_before, encoding="utf-8") as handle:
            history_before_text = handle.read()

        result = self.run_tasks(["modify", str(task["id"]), "--type", "epic"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)["data"]
        after = self.metadata(task["file"])

        self.assertEqual(payload["type"], "epic")
        expected_metadata = {
            **before,
            "Ty": "epic",
            "Wf": "epic-delivery-workflow",
            "Wv": 1,
        }
        self.assertEqual(after, expected_metadata)
        self.assertIn(task["file"], self.backlog_records())
        with open(history_before, encoding="utf-8") as handle:
            self.assertIn(history_before_text, handle.read())

    def test_epic_parent_relationships_and_display(self):
        parent = json.loads(self.create("Coordinate the parent task").stdout)["data"]
        epic = json.loads(
            self.create(
                "Coordinate focused child work", "epic", parent=parent["id"]
            ).stdout
        )["data"]
        child = json.loads(
            self.create("Implement one focused child", parent=epic["id"]).stdout
        )["data"]

        self.assertEqual(self.metadata(epic["file"])["Pt"], parent["id"])
        self.assertEqual(self.metadata(child["file"])["Pt"], epic["id"])
        listing = self.run_tasks(["list"])
        self.assertEqual(listing.returncode, 0, listing.stdout + listing.stderr)
        records = [
            record
            for state_records in json.loads(listing.stdout)["data"].values()
            for record in state_records
        ]
        self.assertEqual(
            next(r for r in records if r["id"] == epic["id"])["type"], "epic"
        )
        shown = self.run_tasks(["show", str(epic["id"])])
        self.assertEqual(shown.returncode, 0, shown.stdout + shown.stderr)
        self.assertEqual(json.loads(shown.stdout)["data"]["type"], "epic")

    def test_epic_uses_the_normal_state_workflow(self):
        epic = json.loads(
            self.create("Promote an epic through workflow", "epic").stdout
        )["data"]

        ready = self.run_tasks(["move", str(epic["id"]), "READY"])
        self.assertEqual(ready.returncode, 0, ready.stdout + ready.stderr)
        progressing = self.run_tasks(["move", str(epic["id"]), "PROGRESSING"])
        self.assertEqual(
            progressing.returncode, 0, progressing.stdout + progressing.stderr
        )

        listing = self.run_tasks(["list"])
        records = [
            record
            for state_records in json.loads(listing.stdout)["data"].values()
            for record in state_records
        ]
        self.assertEqual(
            next(r for r in records if r["id"] == epic["id"])["state"], "PROGRESSING"
        )
