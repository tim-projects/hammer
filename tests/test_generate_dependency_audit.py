"""Tests for the task 587 dependency audit generator."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "generate_dependency_audit.py"
SPEC = importlib.util.spec_from_file_location("generate_dependency_audit", SCRIPT)
assert SPEC and SPEC.loader
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)


class DependencyAuditTest(unittest.TestCase):
    def test_mixed_parent_and_blocker_graph_is_not_reported_as_blocker_cycle(self):
        tasks = [
            {
                "id": 1,
                "title": "Parent",
                "state": "BACKLOG",
                "type": "task",
                "priority": 1,
                "parent": None,
                "blockers": [],
                "location": {
                    "state": "BACKLOG",
                    "path": ".tasks/backlog/1-task-parent",
                },
            },
            {
                "id": 2,
                "title": "Child",
                "state": "BACKLOG",
                "type": "task",
                "priority": 1,
                "parent": 1,
                "blockers": ["1-task-parent"],
                "location": {"state": "BACKLOG", "path": ".tasks/backlog/2-task-child"},
            },
        ]
        with tempfile.TemporaryDirectory() as temporary:
            tasks_root = Path(temporary) / ".tasks"
            (tasks_root / "backlog" / "1-task-parent").mkdir(parents=True)
            (tasks_root / "backlog" / "2-task-child").mkdir(parents=True)
            edges, summary = GENERATOR.build_relationships(tasks, tasks_root)

        self.assertEqual(2, len(edges))
        self.assertEqual([], summary["blocker_cycle_components"])
        self.assertEqual([], summary["parent_cycle_components"])
        self.assertEqual([[1, 2]], summary["mixed_semantic_components"])
        self.assertEqual(1, summary["redundant_parent_blocker_count"])

    def test_stale_blocker_filename_resolves_by_numeric_id(self):
        tasks = [
            {
                "id": 1,
                "title": "Target",
                "state": "BACKLOG",
                "type": "task",
                "priority": 1,
                "parent": None,
                "blockers": [],
                "location": {
                    "state": "BACKLOG",
                    "path": ".tasks/backlog/1-task-current-title",
                },
            },
            {
                "id": 2,
                "title": "Dependent",
                "state": "BACKLOG",
                "type": "task",
                "priority": 1,
                "parent": None,
                "blockers": ["1-task-old-title"],
                "location": {
                    "state": "BACKLOG",
                    "path": ".tasks/backlog/2-task-dependent",
                },
            },
        ]
        with tempfile.TemporaryDirectory() as temporary:
            tasks_root = Path(temporary) / ".tasks"
            (tasks_root / "backlog" / "1-task-current-title").mkdir(parents=True)
            (tasks_root / "backlog" / "2-task-dependent").mkdir(parents=True)
            _edges, summary = GENERATOR.build_relationships(tasks, tasks_root)

        self.assertEqual(1, summary["stale_filename_count"])
        self.assertEqual(0, summary["missing_target_count"])

    def test_committed_artifacts_cover_every_active_record_once(self):
        output = Path(__file__).parents[1] / "audit" / "task-587"
        rows = [
            json.loads(line)
            for line in (output / "record-dispositions.jsonl").read_text().splitlines()
        ]
        verification = json.loads((output / "verification.json").read_text())
        retained = json.loads((output / "retained-work-map.json").read_text())

        self.assertEqual(157, len(rows))
        self.assertEqual(157, len({row["id"] for row in rows}))
        self.assertTrue(verification["disposition_coverage_ok"])
        self.assertTrue(verification["retained_coverage_ok"])
        self.assertTrue(verification["retained_groups_unique"])
        self.assertTrue(verification["source_unchanged"])
        self.assertEqual(
            {row["id"] for row in rows if row["disposition"] == "retain"},
            {
                record_id
                for group in retained["groups"]
                for record_id in group["record_ids"]
            },
        )


if __name__ == "__main__":
    unittest.main()
