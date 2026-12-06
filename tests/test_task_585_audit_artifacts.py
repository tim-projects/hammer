import json
import unittest
from pathlib import Path


class Task585AuditArtifactsTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit/task-585"

    def findings(self):
        return [
            json.loads(line)
            for line in (self.artifact_dir / "legacy-superseded-findings.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]

    def test_every_assessed_record_is_unique_and_has_evidence(self):
        findings = self.findings()
        self.assertEqual(len(findings), 51)
        self.assertEqual(len({row["id"] for row in findings}), len(findings))
        for row in findings:
            self.assertTrue(row["evidence"])
            self.assertTrue(row["removal_safety"])
            self.assertFalse(row["source_record_modified"])

    def test_every_removal_names_a_surviving_task_or_epic(self):
        removals = [
            row
            for row in self.findings()
            if row["classification"] in {"supersede", "remove as obsolete legacy"}
        ]
        self.assertEqual(len(removals), 32)
        removal_ids = {row["id"] for row in removals}
        for row in removals:
            survivors = row["surviving_task_or_epic_ids"]
            self.assertTrue(survivors)
            self.assertEqual(len(survivors), len(set(survivors)))
            self.assertNotIn(row["id"], survivors)
            self.assertFalse(set(survivors) & removal_ids)

    def test_migration_era_cohort_is_complete(self):
        assessed = {row["id"] for row in self.findings()}
        self.assertTrue(set(range(521, 551)).issubset(assessed))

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


if __name__ == "__main__":
    unittest.main()
