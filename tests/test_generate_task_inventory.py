"""Tests for the read-only task inventory generator."""

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "generate_task_inventory.py"
SPEC = importlib.util.spec_from_file_location("generate_task_inventory", SCRIPT)
assert SPEC and SPEC.loader
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)


class TaskInventoryTest(unittest.TestCase):
    def test_inventory_covers_tasks_malformed_records_and_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tasks = root / ".tasks"
            backlog = tasks / "backlog"
            backlog.mkdir(parents=True)
            record = backlog / "7-task-example"
            record.mkdir()
            (record / "meta.json").write_text(
                json.dumps(
                    {
                        "Id": 7,
                        "Ti": "Example task",
                        "Ty": "task",
                        "Pr": 2,
                        "Pt": 3,
                        "Bl": ["3-task-blocker"],
                        "Br": "7-PROGRESSING",
                        "St": "BACKLOG",
                    }
                )
            )
            (record / "criteria.md").write_text("- [ ] done\n")
            malformed = tasks / "hammer-bug-missing-metadata-7.md"
            malformed.write_text("# Bug Report: missing metadata\n")
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "user.email", "test@example.com"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(root), "config", "user.name", "Test"], check=True
            )
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(
                ["git", "-C", str(root), "commit", "-qm", "fixture"], check=True
            )

            rows, summary = GENERATOR.build_inventory(tasks, root)

            self.assertEqual(2, len(rows))
            self.assertEqual(2, summary["row_count"])
            self.assertEqual(1, summary["task_count"])
            self.assertEqual(1, summary["malformed_record_count"])
            task = next(row for row in rows if row["record_type"] == "task")
            self.assertEqual(7, task["id"])
            self.assertEqual("task", task["type"])
            self.assertEqual(3, task["parent"])
            self.assertEqual(["3-task-blocker"], task["blockers"])
            self.assertIn("7-PROGRESSING", task["branches"])
            self.assertIn(
                ".tasks/backlog/7-task-example/criteria.md",
                [artifact["path"] for artifact in task["available_artifacts"]],
            )
            self.assertIn(
                ".tasks/hammer-bug-missing-metadata-7.md",
                [artifact["path"] for artifact in task["available_artifacts"]],
            )


if __name__ == "__main__":
    unittest.main()
