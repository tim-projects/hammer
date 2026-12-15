"""Focused user tests for task 692's independent task-691 verification."""

import hashlib
import json
import re
import unittest
from collections import Counter
from pathlib import Path


class Task692UserTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    audit_dir = root / "audit/task-691"
    verification_dir = root / "audit/task-692"

    def load_json(self, path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    def load_jsonl(self, path: Path):
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
        ]

    def test_snapshot_inventory_rebuilds_exact_counts_and_predicates(self):
        rows = self.load_jsonl(self.audit_dir / "board-inventory.jsonl")
        counts = Counter(row["classification"] for row in rows)

        self.assertEqual(581, len(rows))
        self.assertEqual(581, len({row["id"] for row in rows}))
        self.assertEqual(581, len({row["path"] for row in rows}))
        self.assertEqual(
            {
                "legacy_task_candidate": 319,
                "code_workflow_candidate": 2,
                "missing_type": 188,
                "other_type_missing_workflow": 72,
            },
            dict(counts),
        )
        self.assertEqual(
            {"task_with_both_workflow_fields_absent": 317, "task_with_generic_task_workflow_at_version_1": 2},
            {
                "task_with_both_workflow_fields_absent": sum(
                    row["type"] == "task"
                    and row["workflow"] is None
                    and row["workflow_version"] is None
                    for row in rows
                ),
                "task_with_generic_task_workflow_at_version_1": sum(
                    row["type"] == "task"
                    and row["workflow"] == "generic-task-workflow"
                    and row["workflow_version"] == 1
                    for row in rows
                ),
            },
        )
        self.assertEqual(429, sum(row["state"] != "archived" for row in rows))
        self.assertEqual(
            65,
            sum(
                row["classification"] == "missing_type" and row["state"] != "archived"
                for row in rows
            ),
        )
        self.assertTrue(
            all(row["branch"] == f"{row['id']}-PROGRESSING" for row in rows)
        )

    def test_snapshot_task_and_code_shapes_are_fail_closed(self):
        rows = self.load_jsonl(self.audit_dir / "board-inventory.jsonl")
        task_code_rows = [
            row for row in rows if row["type"] in ("task", "code")
        ]
        for row in task_code_rows:
            with self.subTest(id=row["id"]):
                self.assertEqual(
                    (row["workflow"] is None), (row["workflow_version"] is None)
                )
                if row["workflow"] is not None:
                    expected_owner = {
                        "generic-task-workflow": "task",
                        "task-workflow": "task",
                        "code-delivery-workflow": "code",
                        "code-workflow": "code",
                    }[row["workflow"]]
                    self.assertEqual(expected_owner, row["type"])

    def test_verification_records_every_actionable_discrepancy(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        report = (self.verification_dir / "verification.md").read_text(
            encoding="utf-8"
        )

        self.assertEqual("DISCREPANCIES_FOUND", verification["verdict"])
        discrepancies = {
            item["id"]: item for item in verification["actionable_discrepancies"]
        }
        self.assertEqual({"D01", "D02", "D03", "D04", "D05", "D06"}, set(discrepancies))
        evidence = {
            "D01": "tasks_ai/hooks.py:10-34",
            "D02": "audit/task-691/create-call-sites.txt",
            "D03": "equivalent current troubleshooting ranges",
            "D04": "IDs 696, 698, and 700",
            "D05": "tasks_ai/git_service.py:343-352",
            "D06": "e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e",
        }
        for discrepancy_id, item in discrepancies.items():
            with self.subTest(discrepancy=discrepancy_id):
                self.assertIn(f"### {discrepancy_id} —", report)
                self.assertIn(evidence[discrepancy_id], report)
                self.assertTrue(item["action"])

    def test_verification_recomputes_reference_range_failure(self):
        matrix = (self.audit_dir / "impact-matrix.md").read_text(encoding="utf-8")
        references = []
        for match in re.finditer(
            r"`([^`\n]+?):(\d+)(?:-(\d+))?(?:,(\d+)(?:-(\d+))?)?`",
            matrix,
        ):
            numbers = [
                int(value)
                for value in match.groups()[1:]
                if value is not None
            ]
            references.append((match.group(1), numbers))

        table_start = matrix.index("### 3.1 Workflow registry and dispatch")
        table_end = matrix.index("### 3.10 Board records and artifacts")
        table = matrix[table_start:table_end]
        table_references = []
        for match in re.finditer(
            r"`([^`\n]+?):(\d+)(?:-(\d+))?(?:,(\d+)(?:-(\d+))?)?`",
            table,
        ):
            numbers = [
                int(value)
                for value in match.groups()[1:]
                if value is not None
            ]
            table_references.append((match.group(1), numbers))

        invalid = []
        for path, numbers in table_references:
            line_count = len((self.root / path).read_text(encoding="utf-8").splitlines())
            if max(numbers) > line_count:
                invalid.append((path, numbers, line_count))

        self.assertEqual(96, len(table_references))
        self.assertEqual([("tasks_ai/hooks.py", [10, 34], 33)], invalid)

    def test_verification_records_current_board_delta_and_missing_artifact(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        current = verification["checks"]["current_supplied_board_ledger"]

        self.assertEqual(587, current["physical_records"])
        self.assertEqual(435, current["cli_visible_non_archived_records"])
        self.assertEqual(322, current["classifications"]["legacy_task_candidate"])
        self.assertEqual(3, current["classifications"]["code_workflow_candidate"])
        self.assertEqual(
            [696, 698, 700],
            [
                row["id"]
                for row in current["records_added_since_snapshot"]
                if row["classification"] == "legacy_task_candidate"
            ],
        )
        self.assertEqual(
            [699],
            [
                row["id"]
                for row in current["records_added_since_snapshot"]
                if row["classification"] == "code_workflow_candidate"
            ],
        )
        self.assertFalse((self.audit_dir / "create-call-sites.txt").exists())

    def test_verification_records_omitted_production_consumers(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        omitted = set(verification["omitted_production_references"])
        expected = {
            "tasks_ai/git_service.py:343-352",
            "tasks_ai/utils.py:600-688",
            "tasks_ai/task_id_allocator.py:11-29",
            "tasks_ai/guard_engine.py:266-310",
            "tasks_ai/audit.py:8-175",
            "tasks_ai/review_paths.py:7-31",
            "tasks_ai/cli_engine.py:91-99",
            "tasks_ai/__init__.py:1",
        }
        self.assertTrue(expected <= omitted)

    def test_protected_root_hash_is_unchanged_and_scoped_separately(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        protected = verification["checks"]["protected_files"]

        self.assertEqual(
            "e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e",
            protected["protected_root_agents_sha256"],
        )
        self.assertTrue(protected["protected_root_unchanged"])
        self.assertNotEqual(
            protected["current_main_agents_sha256"],
            protected["protected_root_agents_sha256"],
        )
        main_agents = (self.root / "AGENTS.md").read_bytes()
        self.assertEqual(
            protected["current_main_agents_sha256"],
            hashlib.sha256(main_agents).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()
