import json
import unittest
from pathlib import Path


class Task586ValidationArtifactsTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit/task-586"

    def findings(self):
        return [
            json.loads(line)
            for line in (self.artifact_dir / "validation-findings.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]

    def test_every_assessed_record_is_unique_and_independently_checked(self):
        findings = self.findings()
        self.assertEqual(len(findings), 53)
        self.assertEqual(len({row["id"] for row in findings}), len(findings))
        for row in findings:
            self.assertTrue(row["independently_checked"])
            self.assertTrue(row["independent_evidence"])
            self.assertTrue(row["removal_safety"])
            self.assertFalse(row["source_record_modified"])

    def test_corrections_and_added_scope_are_explicit(self):
        findings = {row["id"]: row for row in self.findings()}
        self.assertEqual(findings[76]["classification"], "remove as obsolete legacy")
        self.assertEqual(findings[76]["validation_status"], "corrected")
        self.assertIn(551, findings)
        self.assertIn(552, findings)
        self.assertEqual(findings[551]["validation_status"], "added")
        self.assertEqual(findings[552]["validation_status"], "added")

    def test_every_removal_names_a_surviving_task_or_epic(self):
        removals = [
            row
            for row in self.findings()
            if row["classification"] in {"supersede", "remove as obsolete legacy"}
        ]
        self.assertEqual(len(removals), 33)
        removal_ids = {row["id"] for row in removals}
        for row in removals:
            survivors = row["surviving_task_or_epic_ids"]
            self.assertTrue(survivors)
            self.assertEqual(len(survivors), len(set(survivors)))
            self.assertNotIn(row["id"], survivors)
            self.assertFalse(set(survivors) & removal_ids)

    def test_summary_counts_match_findings(self):
        findings = self.findings()
        summary = json.loads(
            (self.artifact_dir / "validation-summary.json").read_text(encoding="utf-8")
        )
        counts = {}
        for row in findings:
            counts[row["classification"]] = counts.get(row["classification"], 0) + 1
        self.assertEqual(summary["assessed_record_count"], len(findings))
        self.assertEqual(summary["classification_counts"], counts)
        self.assertEqual(summary["removal_recommendation_count"], 33)
        self.assertTrue(summary["all_classifications_independently_checked"])
        self.assertFalse(summary["title_age_used_as_removal_evidence"])

    def test_source_mutation_proof_is_clean(self):
        proof = json.loads(
            (self.artifact_dir / "source-mutation-verification.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertTrue(proof["unchanged"])
        self.assertEqual(proof["before_count"], 53)
        self.assertEqual(proof["after_count"], 53)
        self.assertEqual(
            proof["before_aggregate_sha256"], proof["after_aggregate_sha256"]
        )


if __name__ == "__main__":
    unittest.main()
