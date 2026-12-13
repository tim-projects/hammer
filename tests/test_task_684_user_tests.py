"""User-level invariants for task 683's independent cleanup-ledger review."""

import hashlib
import json
import unittest
from collections import Counter
from pathlib import Path
from typing import ClassVar


class Task684UserTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    proposal_dir = root / "audit/task-681"
    source_dir = root / "audit/task-589"
    review_path = root / "audit/task-683/review.md"

    conflicts: ClassVar[dict[int, str]] = {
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
    repairs: ClassVar[dict[int, tuple[str, int | None]]] = {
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
        "audit/task-589/README.md": (
            "aa1c9a9f9c319efec3211cfa10279a711b08040649f16cc2fa335187650ae026"
        ),
        "audit/task-589/cleanup-plan.json": (
            "0c14d7f4ba6ccd395765da7b042ae9d01d2b2b97486206f7e63ce651e99fc1b1"
        ),
        "audit/task-589/epic-plan.json": (
            "8249a387cd897115536dcf7ac049971fbce0b84dd7a349a899220fa3cbef13c8"
        ),
    }

    def load_json(self, path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_review_publishes_revised_hashes_and_preserves_source_evidence(self):
        review = self.review_path.read_text(encoding="utf-8")
        manifest_path = self.proposal_dir / "artifact-hashes.json"
        manifest = self.load_json(manifest_path)
        verification = self.load_json(self.proposal_dir / "verification.json")

        for item in manifest["artifacts"]:
            actual = hashlib.sha256((self.root / item["path"]).read_bytes()).hexdigest()
            self.assertEqual(item["sha256"], actual, item["path"])
            self.assertIn(actual, review)

        manifest_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        published_manifest = verification["revised_artifact_hashes_manifest"]
        self.assertEqual(
            str(manifest_path.relative_to(self.root)), published_manifest["path"]
        )
        self.assertEqual(manifest_hash, published_manifest["sha256"])
        self.assertIn(manifest_hash, review)

        plan = self.load_json(self.proposal_dir / "cleanup-plan.json")
        source = plan["source_proposal"]
        self.assertTrue(source["preserved_unchanged"])
        source_hashes = {item["path"]: item["sha256"] for item in source["artifacts"]}
        verification_hashes = {
            item["path"]: item["sha256"]
            for item in verification["source_artifacts_preserved"]
        }
        self.assertEqual(self.original_hashes, source_hashes)
        self.assertEqual(self.original_hashes, verification_hashes)
        for path, expected in self.original_hashes.items():
            actual = hashlib.sha256((self.root / path).read_bytes()).hexdigest()
            self.assertEqual(expected, actual, path)
            self.assertIn(actual, review)

    def test_review_conflicts_match_exact_ledger_and_batch_dispositions(self):
        review = self.review_path.read_text(encoding="utf-8")
        plan = self.load_json(self.proposal_dir / "cleanup-plan.json")
        verification = self.load_json(self.proposal_dir / "verification.json")
        actions = {action["id"]: action for action in plan["cleanup_actions"]}
        conflicts = {conflict["id"]: conflict for conflict in plan["action_conflicts"]}
        batch2 = next(batch for batch in plan["batches"] if batch["id"] == 2)
        archive_ids = set(
            next(item for item in batch2["actions"] if item["type"] == "archive")["ids"]
        )

        for record_id, disposition in self.conflicts.items():
            self.assertEqual(disposition, actions[record_id]["action"], record_id)
            self.assertEqual(
                disposition, conflicts[record_id]["disposition"], record_id
            )
            self.assertEqual(
                record_id, conflicts[record_id]["cleanup_action_id"], record_id
            )
            self.assertEqual(2, conflicts[record_id]["batch_id"], record_id)
            self.assertIn(record_id, archive_ids)
            self.assertEqual(
                disposition, verification["conflict_dispositions"][str(record_id)]
            )
            self.assertRegex(
                review,
                rf"\| {record_id} \| {disposition} \| {record_id} \| 2 \|",
            )

    def test_review_repairs_match_exact_operations_and_numeric_targets(self):
        review = self.review_path.read_text(encoding="utf-8")
        plan = self.load_json(self.proposal_dir / "cleanup-plan.json")
        verification = self.load_json(self.proposal_dir / "verification.json")
        repairs = {repair["source_id"]: repair for repair in plan["dependency_repairs"]}

        for source_id, (operation, target) in self.repairs.items():
            repair = repairs[source_id]
            self.assertEqual(operation, repair["operation"], source_id)
            self.assertEqual(target, repair["replacement_target_id"], source_id)
            published = verification["dependency_repair_operations"][str(source_id)]
            self.assertEqual(
                {
                    "operation": operation,
                    "replacement_target_id": target,
                },
                published,
                source_id,
            )
            if target is not None:
                self.assertIsInstance(target, int)
                self.assertNotIsInstance(target, bool)
            target_text = "none" if target is None else str(target)
            self.assertRegex(
                review,
                rf"\| {source_id} \| [^|]+ \| {operation} \| {target_text} \|",
            )

    def test_review_counts_match_readme_ledger_and_batches(self):
        review = self.review_path.read_text(encoding="utf-8")
        readme = (self.proposal_dir / "README.md").read_text(encoding="utf-8")
        plan = self.load_json(self.proposal_dir / "cleanup-plan.json")
        verification = self.load_json(self.proposal_dir / "verification.json")
        actions = {action["id"]: action["action"] for action in plan["cleanup_actions"]}
        counts = Counter(actions.values())

        expected_counts = {
            "remove": 12,
            "archive": 93,
            "supersede": 44,
            "retain": 208,
        }
        self.assertEqual(expected_counts, counts)
        self.assertEqual(357, len(actions))
        self.assertEqual(23, len(plan["dependency_repairs"]))

        batch2 = next(batch for batch in plan["batches"] if batch["id"] == 2)
        batch3 = next(batch for batch in plan["batches"] if batch["id"] == 3)
        batch1 = next(batch for batch in plan["batches"] if batch["id"] == 1)
        batch_ids = {
            action["type"]: set(action["ids"])
            for batch in (batch2, batch3)
            for action in batch["actions"]
        }
        for action in ("archive", "supersede"):
            self.assertEqual(
                {record_id for record_id, kind in actions.items() if kind == action},
                batch_ids[action],
            )
        self.assertEqual(
            {record_id for record_id, kind in actions.items() if kind == "remove"},
            batch_ids["remove"],
        )
        self.assertEqual(
            [{"type": "dependency_repair", "count": 23}], batch1["actions"]
        )

        for action, count in expected_counts.items():
            label = "decisions" if action == "retain" else "candidates"
            self.assertIn(f"- {count} `{action}` {label}", readme)
            self.assertIn(f"| {action} | {count} | {count} |", review)

        self.assertIn("- 23 validated relationship repairs", readme)
        self.assertIn("| dependency repairs | 23 | 23 | batch 1 count: 23 |", review)
        ledger_counts = verification["ledger_counts"]
        self.assertEqual(357, ledger_counts["cleanup_actions"])
        for action, count in expected_counts.items():
            self.assertEqual(count, ledger_counts[action])
        self.assertEqual(23, ledger_counts["dependency_repairs"])

    def test_review_keeps_the_proposal_non_executable(self):
        review = self.review_path.read_text(encoding="utf-8")
        cleanup = self.load_json(self.proposal_dir / "cleanup-plan.json")
        epics = self.load_json(self.proposal_dir / "epic-plan.json")
        verification = self.load_json(self.proposal_dir / "verification.json")

        for proposal in (cleanup, epics):
            self.assertFalse(proposal["mutation_executed"])
            self.assertEqual(
                "proposal_requires_explicit_owner_approval", proposal["status"]
            )
        for executed in verification["mutation_status"].values():
            self.assertFalse(executed)

        self.assertIn("**APPROVE the corrected task-681 proposal", review)
        self.assertIn("It is **not** owner approval", review)
        self.assertIn("**not** authorize or execute", review)
        self.assertIn("No cleanup mutation was performed", review)
        self.assertIn("mutation_executed: false", review)
        self.assertIn('"proposal_requires_explicit_owner_approval"', review)


if __name__ == "__main__":
    unittest.main()
