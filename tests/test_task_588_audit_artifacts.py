"""Tests for task 588's independent dependency validation artifacts."""

import json
import unittest
from pathlib import Path


class Task588AuditArtifactsTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit" / "task-588"

    def load_json(self, name):
        return json.loads((self.artifact_dir / name).read_text(encoding="utf-8"))

    def load_jsonl(self, name):
        return [
            json.loads(line)
            for line in (self.artifact_dir / name)
            .read_text(encoding="utf-8")
            .splitlines()
        ]

    def test_all_published_relationship_edges_are_independently_rebuilt(self):
        verification = self.load_json("verification.json")
        summary = verification["relationship_summary"]
        self.assertEqual(288, summary["rebuilt_edge_count"])
        self.assertEqual(288, summary["published_edge_count"])
        self.assertEqual(288, summary["matched_edge_count"])
        self.assertTrue(summary["all_edges_match"])

    def test_dependency_cycles_are_reported_by_direction_and_repair_effect(self):
        summary = self.load_json("verification.json")["relationship_summary"]
        self.assertEqual([], summary["blocker_cycle_components"])
        self.assertEqual([], summary["parent_cycle_components"])
        self.assertEqual(
            [
                [453, 455, 457, 459, 461],
                list(range(521, 539)),
                list(range(581, 593)),
            ],
            summary["combined_directed_cycle_components"],
        )
        self.assertEqual(
            [[453, 455, 457, 459, 461]],
            summary["cycle_components_after_published_repairs"],
        )

    def test_every_baseline_active_record_has_one_supported_disposition(self):
        rows = self.load_jsonl("disposition-validation.jsonl")
        summary = self.load_json("verification.json")["disposition_summary"]
        self.assertEqual(157, len(rows))
        self.assertEqual(157, len({row["id"] for row in rows}))
        self.assertTrue(all(row["supported"] for row in rows))
        self.assertTrue(summary["disposition_coverage_ok"])
        self.assertTrue(summary["all_dispositions_supported"])

    def test_corrected_retained_map_is_active_unique_and_deduplicated(self):
        retained = self.load_json("corrected-retained-work-map.json")
        summary = self.load_json("verification.json")["retained_summary"]
        record_ids = [
            record_id
            for group in retained["groups"]
            for record_id in group["record_ids"]
        ]
        self.assertEqual(len(record_ids), len(set(record_ids)))
        self.assertTrue(summary["retained_record_ids_unique"])
        self.assertTrue(summary["no_duplicate_obligations"])
        self.assertEqual(
            summary["corrected_active_retained_record_count"], len(record_ids)
        )
        self.assertEqual(
            summary["corrected_active_group_count"], len(retained["groups"])
        )

    def test_source_task_records_are_unchanged(self):
        proof = self.load_json("source-mutation-verification.json")
        self.assertTrue(proof["unchanged"])
        self.assertEqual([], proof["changed_paths"])
        self.assertEqual(
            proof["before_aggregate_sha256"], proof["after_aggregate_sha256"]
        )


if __name__ == "__main__":
    unittest.main()
