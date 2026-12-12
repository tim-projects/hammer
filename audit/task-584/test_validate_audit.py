"""Tests for task 584's independent structural-audit validation."""

import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("validate_audit.py")
SPEC = importlib.util.spec_from_file_location("validate_task_584_audit", SCRIPT)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


class Task584ValidationTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[2]
    artifact_dir = Path(__file__).resolve().parent

    def validated_rows(self):
        return [
            json.loads(line)
            for line in (self.artifact_dir / "validated-classifications.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]

    def test_every_baseline_record_is_validated_exactly_once(self):
        rows = self.validated_rows()
        self.assertEqual(len(rows), 671)
        self.assertEqual(len({row["candidate_id"] for row in rows}), 671)
        self.assertEqual(
            sum(row["candidate_kind"] == "task_record" for row in rows), 500
        )
        self.assertEqual(
            sum(row["candidate_kind"] == "doctor_anomaly_record" for row in rows), 171
        )

    def test_every_row_has_independent_evidence_and_a_valid_classification(self):
        for row in self.validated_rows():
            self.assertTrue(row["checks"]["classification_independently_checked"])
            self.assertTrue(row["checks"]["required_decision_fields"])
            self.assertTrue(row["checks"]["source_artifact_present"])
            self.assertIn(
                row["validated_classification"],
                {
                    "archive",
                    "broken removal",
                    "completed evidence",
                    "needs decision",
                    "superseded",
                },
            )

    def test_two_stale_worktree_reports_are_corrected(self):
        corrections = [
            json.loads(line)
            for line in (self.artifact_dir / "corrections.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual(len(corrections), 2)
        self.assertEqual(
            {row["candidate_id"] for row in corrections},
            {
                "anomaly:.tasks/hammer-bug-guard-worktree-missing-worktree.md",
                "anomaly:.tasks/hammer-bug-guard-worktree-path-drift.md",
            },
        )
        self.assertTrue(
            all(
                row["parent_classification"] == "completed evidence"
                and row["validated_classification"] == "needs decision"
                for row in corrections
            )
        )

    def test_removal_candidates_remain_the_four_title_less_rejected_shells(self):
        rows = self.validated_rows()
        removals = {
            row["task_id"]
            for row in rows
            if row["validated_classification"] == "broken removal"
        }
        self.assertEqual(removals, {600, 601, 602, 603})

    def test_source_mutation_proof_is_clean(self):
        proof = json.loads(
            (self.artifact_dir / "source-mutation-verification.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertTrue(proof["unchanged"])
        self.assertEqual(
            proof["before_aggregate_sha256"], proof["after_aggregate_sha256"]
        )
        self.assertEqual(proof["source_task_records_changed_by_task_584_validation"], 0)

    def test_summary_invariants_are_true(self):
        summary = json.loads(
            (self.artifact_dir / "summary.json").read_text(encoding="utf-8")
        )
        self.assertEqual(summary["validated_rows"], 671)
        self.assertEqual(summary["confirmed_rows"], 669)
        self.assertEqual(summary["corrected_rows"], 2)
        self.assertTrue(summary["all_records_classified_once"])
        self.assertTrue(summary["all_required_evidence_present"])
        self.assertTrue(summary["source_unchanged"])


if __name__ == "__main__":
    unittest.main()
