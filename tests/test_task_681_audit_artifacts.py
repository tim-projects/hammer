"""Focused invariants for task 681's revised cleanup proposal."""

import hashlib
import json
import unittest
from pathlib import Path
from typing import ClassVar


class Task681AuditArtifactsTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit/task-681"
    source_dir = root / "audit/task-589"

    conflict_ids: ClassVar[set[int]] = {
        425,
        426,
        442,
        540,
        542,
        544,
        546,
        548,
        550,
        552,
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
    original_hashes: ClassVar[dict[str, str]] = {
        "README.md": "aa1c9a9f9c319efec3211cfa10279a711b08040649f16cc2fa335187650ae026",
        "cleanup-plan.json": "0c14d7f4ba6ccd395765da7b042ae9d01d2b2b97486206f7e63ce651e99fc1b1",
        "epic-plan.json": "8249a387cd897115536dcf7ac049971fbce0b84dd7a349a899220fa3cbef13c8",
    }

    def load_json(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_original_task_589_artifacts_are_preserved(self):
        for name, expected in self.original_hashes.items():
            actual = hashlib.sha256((self.source_dir / name).read_bytes()).hexdigest()
            self.assertEqual(expected, actual, name)

        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        source = plan["source_proposal"]
        self.assertTrue(source["preserved_unchanged"])
        self.assertEqual(
            self.original_hashes,
            {
                item["path"].removeprefix("audit/task-589/"): item["sha256"]
                for item in source["artifacts"]
            },
        )

    def test_every_conflict_has_one_archive_action_and_batch_membership(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        actions = {action["id"]: action for action in plan["cleanup_actions"]}
        conflicts = {conflict["id"]: conflict for conflict in plan["action_conflicts"]}
        batch2 = next(batch for batch in plan["batches"] if batch["id"] == 2)
        archive_ids = set(
            next(item for item in batch2["actions"] if item["type"] == "archive")["ids"]
        )

        for conflict_id in self.conflict_ids:
            self.assertEqual("archive", actions[conflict_id]["action"], conflict_id)
            self.assertEqual(
                "archive", conflicts[conflict_id]["disposition"], conflict_id
            )
            self.assertEqual(conflict_id, conflicts[conflict_id]["cleanup_action_id"])
            self.assertEqual(2, conflicts[conflict_id]["batch_id"])
            self.assertIn(conflict_id, archive_ids)

    def test_ambiguous_repairs_have_exact_operations_and_targets(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        repairs = {repair["source_id"]: repair for repair in plan["dependency_repairs"]}

        for source_id, (operation, target) in self.repair_operations.items():
            repair = repairs[source_id]
            self.assertEqual(operation, repair["operation"], source_id)
            self.assertEqual(target, repair["replacement_target_id"], source_id)
            if operation == "remove":
                self.assertIn(
                    "Remove the obsolete", repair["recommendation"], source_id
                )
                self.assertIn(
                    "no replacement target", repair["recommendation"], source_id
                )
            else:
                self.assertIn(
                    f"numeric task {target}", repair["recommendation"], source_id
                )

    def test_unaffected_repairs_keep_their_original_recommendations(self):
        source_repairs = {
            (item["source_id"], item["kind"], item["resolved_target_id"]): item
            for item in self.load_json(self.source_dir / "cleanup-plan.json")[
                "dependency_repairs"
            ]
        }
        repairs = self.load_json(self.artifact_dir / "cleanup-plan.json")[
            "dependency_repairs"
        ]

        for repair in repairs:
            if repair["source_id"] in self.repair_operations:
                continue
            key = (repair["source_id"], repair["kind"], repair["resolved_target_id"])
            original = source_repairs[key]
            self.assertEqual(original["recommendation"], repair["recommendation"])
            self.assertEqual(original["safety_condition"], repair["safety_condition"])

    def test_readme_counts_and_approval_language_match_the_ledger(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        readme = (self.artifact_dir / "README.md").read_text(encoding="utf-8")
        counts = {
            action: sum(item["action"] == action for item in plan["cleanup_actions"])
            for action in ("remove", "archive", "supersede", "retain")
        }

        self.assertEqual(
            {"remove": 12, "archive": 93, "supersede": 44, "retain": 208}, counts
        )
        for action, count in counts.items():
            label = "decisions" if action == "retain" else "candidates"
            self.assertIn(f"- {count} `{action}` {label}", readme)
        self.assertIn("Independent re-review must", readme)
        self.assertIn("owner may approve any", readme)
        self.assertIn("does **not** authorize or execute any", readme)
        self.assertIn("12 named removals", readme)
        self.assertIn("93 named archive and", readme)
        self.assertIn("44 named supersede actions", readme)

    def test_batches_and_action_ledger_have_exact_mutating_coverage(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        actions = {action["id"]: action["action"] for action in plan["cleanup_actions"]}
        batch_ids = {
            action["type"]: action["ids"]
            for batch in plan["batches"]
            if batch["id"] == 2
            for action in batch["actions"]
        }
        removal_ids = next(
            action["ids"]
            for batch in plan["batches"]
            if batch["id"] == 3
            for action in batch["actions"]
            if action["type"] == "remove"
        )

        self.assertEqual(
            {id for id, action in actions.items() if action == "archive"},
            set(batch_ids["archive"]),
        )
        self.assertEqual(
            {id for id, action in actions.items() if action == "supersede"},
            set(batch_ids["supersede"]),
        )
        self.assertEqual(
            {id for id, action in actions.items() if action == "remove"},
            set(removal_ids),
        )

    def test_revised_artifact_hashes_are_published(self):
        manifest = self.load_json(self.artifact_dir / "artifact-hashes.json")
        self.assertEqual(681, manifest["task_id"])
        self.assertEqual(589, manifest["source_task_id"])
        self.assertEqual(
            {"README.md", "cleanup-plan.json", "epic-plan.json"},
            {Path(item["path"]).name for item in manifest["artifacts"]},
        )
        for item in manifest["artifacts"]:
            actual = hashlib.sha256((self.root / item["path"]).read_bytes()).hexdigest()
            self.assertEqual(item["sha256"], actual, item["path"])

    def test_validated_evidence_hashes_still_match(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        for source in plan["evidence_sources"]:
            actual = hashlib.sha256(
                (self.root / source["path"]).read_bytes()
            ).hexdigest()
            self.assertEqual(source["sha256"], actual, source["path"])

    def test_proposal_remains_read_only(self):
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        self.assertFalse(plan["mutation_executed"])
        self.assertEqual("proposal_requires_explicit_owner_approval", plan["status"])


if __name__ == "__main__":
    unittest.main()
