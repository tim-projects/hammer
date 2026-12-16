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

    def test_refreshed_inventory_rebuilds_exact_counts_and_predicates(self):
        rows = self.load_jsonl(self.audit_dir / "board-inventory.jsonl")
        manifest = self.load_json(self.audit_dir / "board-snapshot.json")
        counts = Counter(row["classification"] for row in rows)

        self.assertEqual(599, len(rows))
        self.assertEqual(599, len({row["id"] for row in rows}))
        self.assertEqual(599, len({row["path"] for row in rows}))
        self.assertEqual(
            {
                "legacy_task_candidate": 333,
                "code_workflow_candidate": 4,
                "missing_type": 188,
                "other_type_missing_workflow": 72,
                "other_type_with_workflow": 2,
            },
            dict(counts),
        )
        self.assertEqual(manifest["physical_records"], len(rows))
        self.assertEqual(manifest["classifications"], dict(sorted(counts.items())))
        self.assertEqual(
            manifest["non_archived_records"],
            sum(row["state"] != "archived" for row in rows),
        )
        self.assertEqual(
            {"task_with_both_workflow_fields_absent": 317, "task_with_generic_task_workflow_at_version_1": 16},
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
        self.assertTrue(
            all(row["branch"] == f"{row['id']}-PROGRESSING" for row in rows)
        )

    def test_refreshed_task_and_code_shapes_are_fail_closed(self):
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

    def test_verification_records_every_discrepancy_as_resolved(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        report = (self.verification_dir / "verification.md").read_text(
            encoding="utf-8"
        )

        self.assertEqual("RESOLVED_BY_TASK_701", verification["verdict"])
        discrepancies = {
            item["id"]: item for item in verification["actionable_discrepancies"]
        }
        self.assertEqual({"D01", "D02", "D03", "D04", "D05", "D06"}, set(discrepancies))
        evidence = {
            "D01": "tasks_ai/hooks.py:10-33",
            "D02": "audit/task-691/create-call-sites.txt",
            "D03": "171-198",
            "D04": "599-record",
            "D05": "tasks_ai/git_service.py:343-352",
            "D06": "e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e",
        }
        for discrepancy_id, item in discrepancies.items():
            with self.subTest(discrepancy=discrepancy_id):
                self.assertEqual("RESOLVED", item["status"])
                self.assertIn(f"### {discrepancy_id} —", report)
                self.assertIn(evidence[discrepancy_id], report)
                self.assertTrue(item["resolution"])

    def test_verification_recomputes_reference_ranges_as_valid(self):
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

        invalid = []
        for path, numbers in references:
            candidate = self.root / path
            self.assertTrue(candidate.is_file(), path)
            line_count = len(candidate.read_text(encoding="utf-8").splitlines())
            if max(numbers) > line_count:
                invalid.append((path, numbers, line_count))

        self.assertEqual(125, len(references))
        self.assertEqual([], invalid)
        self.assertNotIn("`tasks_ai/hooks.py:10-34`", matrix)

    def test_verification_records_refreshed_board_and_published_artifact(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        current = verification["checks"]["current_supplied_board_ledger"]

        self.assertEqual(599, current["physical_records"])
        self.assertEqual(447, current["cli_visible_non_archived_records"])
        self.assertEqual(333, current["classifications"]["legacy_task_candidate"])
        self.assertEqual(4, current["classifications"]["code_workflow_candidate"])
        self.assertTrue(current["all_published_paths_match_current_ledger"])
        self.assertTrue(current["all_published_metadata_hashes_match_current_ledger"])
        self.assertTrue(current["all_published_classifications_match_current_ledger"])
        self.assertTrue((self.audit_dir / "create-call-sites.txt").is_file())
        self.assertTrue((self.audit_dir / "board-snapshot.json").is_file())

    def test_verification_records_resolved_production_consumers(self):
        verification = self.load_json(self.verification_dir / "verification.json")
        matrix = (self.audit_dir / "impact-matrix.md").read_text(encoding="utf-8")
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
        for reference in expected:
            self.assertIn(f"`{reference}`", matrix)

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
