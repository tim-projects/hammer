"""User-level regression tests for task 681's cleanup approval ledger."""

import hashlib
import json
import unittest
from collections import Counter
from pathlib import Path
from typing import ClassVar


class Task682CleanupProposalTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit/task-681"
    source_dir = root / "audit/task-589"

    conflict_dispositions: ClassVar[dict[int, str]] = {
        425: "archive",
        426: "archive",
        442: "archive",
        540: "archive",
        542: "archive",
        544: "archive",
        546: "archive",
        548: "archive",
        550: "archive",
        552: "archive",
    }
    repair_operations: ClassVar[dict[int, tuple[str, int | None]]] = {
        151: ("remove", None),
        158: ("remove", None),
        163: ("remove", None),
        165: ("remove", None),
        168: ("remove", None),
        250: ("replace", 312),
        355: ("remove", None),
        377: ("replace", 441),
        403: ("replace", 410),
        572: ("replace", 561),
    }
    source_hashes: ClassVar[dict[str, str]] = {
        "README.md": "aa1c9a9f9c319efec3211cfa10279a711b08040649f16cc2fa335187650ae026",
        "cleanup-plan.json": "0c14d7f4ba6ccd395765da7b042ae9d01d2b2b97486206f7e63ce651e99fc1b1",
        "epic-plan.json": "8249a387cd897115536dcf7ac049971fbce0b84dd7a349a899220fa3cbef13c8",
    }

    def load_json(self, path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_all_ten_conflicts_have_one_exact_ledger_and_batch_disposition(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        raw_conflicts = plan["action_conflicts"]
        conflicts = {conflict["id"]: conflict for conflict in raw_conflicts}
        actions = {action["id"]: action for action in plan["cleanup_actions"]}
        batch2 = next(batch for batch in plan["batches"] if batch["id"] == 2)
        batch_actions = {action["type"]: action for action in batch2["actions"]}

        self.assertEqual(len(actions), len(plan["cleanup_actions"]))
        for conflict_id, disposition in self.conflict_dispositions.items():
            self.assertEqual(
                1, sum(item["id"] == conflict_id for item in raw_conflicts)
            )
            conflict = conflicts[conflict_id]
            self.assertEqual(disposition, conflict["disposition"], conflict_id)
            self.assertEqual(conflict_id, conflict["cleanup_action_id"], conflict_id)
            self.assertEqual(2, conflict["batch_id"], conflict_id)
            self.assertEqual(disposition, actions[conflict_id]["action"], conflict_id)
            self.assertIn(conflict_id, batch_actions[disposition]["ids"], conflict_id)

    def test_all_ten_ambiguous_repairs_have_explicit_executable_operations(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        repairs = {repair["source_id"]: repair for repair in plan["dependency_repairs"]}

        for source_id, (operation, target) in self.repair_operations.items():
            repair = repairs[source_id]
            self.assertEqual(operation, repair["operation"], source_id)
            self.assertEqual(target, repair["replacement_target_id"], source_id)
            if operation == "remove":
                self.assertIsNone(repair["replacement_target_id"], source_id)
                self.assertRegex(repair["recommendation"], r"^Remove ")
                self.assertIn(
                    "no replacement target", repair["recommendation"], source_id
                )
            else:
                self.assertIsInstance(repair["replacement_target_id"], int)
                self.assertNotIsInstance(repair["replacement_target_id"], bool)
                self.assertRegex(
                    repair["recommendation"], rf"^Replace .* numeric task {target}\."
                )
                self.assertNotEqual(source_id, repair["replacement_target_id"])

    def test_readme_ledger_batches_and_verification_counts_agree(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        verification = self.load_json(self.artifact_dir / "verification.json")
        readme = (self.artifact_dir / "README.md").read_text(encoding="utf-8")
        counts = Counter(action["action"] for action in plan["cleanup_actions"])

        self.assertEqual(357, sum(counts.values()))
        self.assertEqual(
            {"remove": 12, "archive": 93, "supersede": 44, "retain": 208}, counts
        )
        expected = {
            "cleanup_actions": 357,
            "remove": 12,
            "archive": 93,
            "supersede": 44,
            "retain": 208,
            "dependency_repairs": 23,
            "batch_2_archive": 93,
            "batch_2_supersede": 44,
            "batch_3_remove": 12,
        }
        self.assertEqual(expected, verification["ledger_counts"])

        for action, count in counts.items():
            label = "decisions" if action == "retain" else "candidates"
            self.assertRegex(readme, rf"- {count} `{action}` {label}\b")
        self.assertIn("23 validated relationship repairs", readme)
        self.assertIn("12 named removals", readme)
        self.assertIn("93 named archive and", readme)
        self.assertIn("44 named supersede actions", readme)

        action_ids = {
            action["id"]: action["action"] for action in plan["cleanup_actions"]
        }
        batch2 = next(batch for batch in plan["batches"] if batch["id"] == 2)
        batch2_ids = {
            action["type"]: set(action["ids"]) for action in batch2["actions"]
        }
        batch3 = next(batch for batch in plan["batches"] if batch["id"] == 3)
        removals = next(
            action["ids"] for action in batch3["actions"] if action["type"] == "remove"
        )
        self.assertEqual(
            {
                record_id
                for record_id, action in action_ids.items()
                if action == "archive"
            },
            batch2_ids["archive"],
        )
        self.assertEqual(
            {
                record_id
                for record_id, action in action_ids.items()
                if action == "supersede"
            },
            batch2_ids["supersede"],
        )
        self.assertEqual(
            {
                record_id
                for record_id, action in action_ids.items()
                if action == "remove"
            },
            set(removals),
        )
        repair_batch = next(batch for batch in plan["batches"] if batch["id"] == 1)
        repair_action = next(
            action
            for action in repair_batch["actions"]
            if action["type"] == "dependency_repair"
        )
        self.assertEqual(len(plan["dependency_repairs"]), repair_action["count"])

    def test_revised_hashes_are_published_and_match_the_artifacts(self):
        manifest_path = self.artifact_dir / "artifact-hashes.json"
        manifest = self.load_json(manifest_path)
        verification = self.load_json(self.artifact_dir / "verification.json")

        self.assertEqual(681, manifest["task_id"])
        self.assertEqual(589, manifest["source_task_id"])
        self.assertEqual(
            {"README.md", "cleanup-plan.json", "epic-plan.json"},
            {Path(item["path"]).name for item in manifest["artifacts"]},
        )
        for item in manifest["artifacts"]:
            actual = hashlib.sha256((self.root / item["path"]).read_bytes()).hexdigest()
            self.assertEqual(item["sha256"], actual, item["path"])

        manifest_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        self.assertEqual(
            manifest_hash,
            verification["revised_artifact_hashes_manifest"]["sha256"],
        )

    def test_original_proposal_and_validated_source_evidence_are_preserved(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        source_proposal = plan["source_proposal"]

        self.assertTrue(source_proposal["preserved_unchanged"])
        self.assertEqual(
            self.source_hashes,
            {
                item["path"].removeprefix("audit/task-589/"): item["sha256"]
                for item in source_proposal["artifacts"]
            },
        )
        for name, expected in self.source_hashes.items():
            actual = hashlib.sha256((self.source_dir / name).read_bytes()).hexdigest()
            self.assertEqual(expected, actual, name)

        self.assertGreaterEqual(len(plan["evidence_sources"]), 8)
        for source in plan["evidence_sources"]:
            actual = hashlib.sha256(
                (self.root / source["path"]).read_bytes()
            ).hexdigest()
            self.assertEqual(source["sha256"], actual, source["path"])
            self.assertRegex(source["path"], r"^audit/task-(584|586|588)/")

    def test_proposal_remains_read_only_and_requires_exact_owner_approval(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        readme = (self.artifact_dir / "README.md").read_text(encoding="utf-8")

        self.assertFalse(plan["mutation_executed"])
        self.assertEqual("proposal_requires_explicit_owner_approval", plan["status"])
        self.assertIn("does **not** authorize or execute any", readme)
        self.assertIn("approve any", readme)
        self.assertIn("cleanup batch or dependency repair explicitly", readme)


if __name__ == "__main__":
    unittest.main()
