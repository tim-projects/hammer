"""Focused invariants for task 683's independent cleanup-ledger review."""

import hashlib
import json
import unittest
from collections import Counter
from pathlib import Path
from typing import ClassVar


class Task683ReviewTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit/task-681"
    review_path = root / "audit/task-683/review.md"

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
    source_hashes: ClassVar[dict[str, str]] = {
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

    def load_json(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_review_publishes_explicit_approval_boundary(self):
        review = self.review_path.read_text(encoding="utf-8")
        self.assertIn("**APPROVE the corrected task-681 proposal", review)
        self.assertIn("It is **not** owner approval", review)
        self.assertIn("**not** authorize or execute", review)
        self.assertIn("No cleanup mutation was performed", review)

    def test_review_publishes_exact_hash_evidence(self):
        review = self.review_path.read_text(encoding="utf-8")
        manifest = self.load_json(self.artifact_dir / "artifact-hashes.json")
        for item in manifest["artifacts"]:
            actual = hashlib.sha256((self.root / item["path"]).read_bytes()).hexdigest()
            self.assertEqual(item["sha256"], actual, item["path"])
            self.assertIn(actual, review)

        for path, expected in self.source_hashes.items():
            actual = hashlib.sha256((self.root / path).read_bytes()).hexdigest()
            self.assertEqual(expected, actual, path)
            self.assertIn(actual, review)

    def test_review_contains_all_conflicts_and_repairs(self):
        review = self.review_path.read_text(encoding="utf-8")
        for record_id in self.conflict_ids:
            self.assertRegex(
                review, rf"\| {record_id} \| archive \| {record_id} \| 2 \|"
            )
        for source_id, (operation, target) in self.repair_operations.items():
            target_text = str(target) if target else "none"
            self.assertRegex(
                review,
                rf"\| {source_id} \| [^|]+ \| {operation} \| {target_text} \|",
            )

    def test_review_counts_match_ledger_and_batches(self):
        review = self.review_path.read_text(encoding="utf-8")
        plan = self.load_json(self.artifact_dir / "cleanup-plan.json")
        counts = Counter(action["action"] for action in plan["cleanup_actions"])
        self.assertEqual(
            {"remove": 12, "archive": 93, "supersede": 44, "retain": 208}, counts
        )
        for action, count in counts.items():
            self.assertIn(f"| {action} | {count} | {count} |", review)

        actions = {action["id"]: action["action"] for action in plan["cleanup_actions"]}
        batch2 = next(batch for batch in plan["batches"] if batch["id"] == 2)
        batch_ids = {action["type"]: set(action["ids"]) for action in batch2["actions"]}
        for action in ("archive", "supersede"):
            self.assertEqual(
                {record_id for record_id, kind in actions.items() if kind == action},
                batch_ids[action],
            )
        removals = next(
            action["ids"]
            for batch in plan["batches"]
            if batch["id"] == 3
            for action in batch["actions"]
            if action["type"] == "remove"
        )
        self.assertEqual(
            {record_id for record_id, kind in actions.items() if kind == "remove"},
            set(removals),
        )


if __name__ == "__main__":
    unittest.main()
