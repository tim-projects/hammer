"""User test for task 579: plain task show exposes complete records."""

import json
import os
import subprocess

from tests.hammer_test_base import HammerTestBase


class ShowCompleteTest(HammerTestBase):
    def test_show_displays_every_metadata_value_and_stored_file(self):
        created = self.run_tasks(
            [
                "create",
                "Complete task show user test",
                "--story",
                "Sufficiently long story content here to pass validation",
                "--tech",
                "Sufficiently long technical description here to pass validation",
                "--criteria",
                "Sufficiently long acceptance criteria here to pass validation",
                "--plan",
                "Sufficiently long planning details here to pass validation",
            ]
        )
        self.assertEqual(created.returncode, 0, created.stderr)
        created_data = json.loads(created.stdout)["data"]
        task_dir = os.path.join(self.dev_tasks_dir, "backlog", created_data["file"])

        with open(os.path.join(task_dir, "meta.json"), encoding="utf-8") as handle:
            metadata = json.load(handle)
        metadata.update(
            {
                "Ap": "APPROVED",
                "ApAt": None,
                "ApBase": "",
                "ApSha256": {"feature.patch": "abc123"},
                "Bl": [12],
                "Rr": True,
                "Rv": 2,
                "Tp": False,
                "Ty": "issue",
                "Vp": True,
            }
        )
        with open(os.path.join(task_dir, "meta.json"), "w", encoding="utf-8") as handle:
            json.dump(metadata, handle)

        stored_files = {
            "research.md": "Research findings stored for the user",
            "notes.md": "Notes stored for the user",
            "current-task.md": "Current task progress stored for the user",
        }
        for filename, content in stored_files.items():
            with open(
                os.path.join(task_dir, filename), "w", encoding="utf-8"
            ) as handle:
                handle.write(content)

        result = subprocess.run(
            [self.script_path, "tasks", "--dev", "show", str(metadata["Id"])],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

        for key, value in metadata.items():
            self.assertIn(f"- **{key}**:", result.stdout)
            self.assertIn(json.dumps(value, ensure_ascii=False), result.stdout)
        for filename, content in stored_files.items():
            self.assertIn(f"## {filename}", result.stdout)
            self.assertIn(content, result.stdout)

        json_result = self.run_tasks(["show", str(metadata["Id"])])
        self.assertEqual(json_result.returncode, 0, json_result.stderr)
        record = json.loads(json_result.stdout)["data"]
        self.assertEqual(record["raw_metadata"], metadata)
        for key, value in metadata.items():
            self.assertEqual(record["metadata"][key], value)
        self.assertEqual(
            record["files"]["research"].strip(), stored_files["research.md"]
        )
        self.assertEqual(record["files"]["notes"].strip(), stored_files["notes.md"])
        self.assertEqual(
            record["files"]["current-task"].strip(), stored_files["current-task.md"]
        )
