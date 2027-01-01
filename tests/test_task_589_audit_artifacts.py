"""Focused tests for task 589's epic and cleanup proposal artifacts."""

import hashlib
import json
import unittest
from pathlib import Path


class Task589AuditArtifactsTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    artifact_dir = root / "audit" / "task-589"

    def load_json(self, name):
        return json.loads((self.artifact_dir / name).read_text(encoding="utf-8"))

    def test_retained_active_work_maps_to_exactly_one_epic(self):
        epics = self.load_json("epic-plan.json")
        retained = json.loads(
            (self.root / "audit/task-588/corrected-retained-work-map.json").read_text(
                encoding="utf-8"
            )
        )
        expected = {
            record_id
            for group in retained["groups"]
            for record_id in group["record_ids"]
        }
        mapped = [
            record_id for epic in epics["epics"] for record_id in epic["record_ids"]
        ]
        self.assertEqual(35, len(expected))
        self.assertEqual(expected, set(mapped))
        self.assertEqual(len(mapped), len(set(mapped)))
        self.assertTrue(epics["retained_record_coverage"]["exactly_once"])

    def test_each_epic_has_complete_measurable_contract(self):
        plan = self.load_json("epic-plan.json")
        self.assertGreater(len(plan["epics"]), 0)
        for epic in plan["epics"]:
            for field in (
                "id",
                "title",
                "priority",
                "outcome",
                "record_ids",
                "dependencies",
                "child_tasks",
                "exclusions",
                "acceptance_criteria",
                "validation",
                "rationale",
            ):
                self.assertIn(field, epic, f"{epic['id']} lacks {field}")
            for field in (
                "id",
                "title",
                "outcome",
                "record_ids",
                "child_tasks",
                "exclusions",
                "acceptance_criteria",
                "validation",
                "rationale",
            ):
                self.assertTrue(epic[field], f"{epic['id']} lacks {field}")

    def test_evidence_source_hashes_match_validated_inputs(self):
        plan = self.load_json("cleanup-plan.json")
        for source in plan["evidence_sources"]:
            path = self.root / source["path"]
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(source["sha256"], actual, source["path"])

    def test_every_cleanup_action_has_evidence_safety_and_rollback(self):
        plan = self.load_json("cleanup-plan.json")
        actions = plan["cleanup_actions"]
        self.assertEqual(len(actions), len({action["id"] for action in actions}))
        self.assertEqual(
            {"remove", "archive", "supersede", "retain"},
            {action["action"] for action in actions},
        )
        self.assertEqual(35, plan["retain_scope"]["active_count"])
        self.assertEqual(
            plan["retain_scope"]["active_record_ids"],
            plan["retained_record_coverage"]["record_ids"],
        )
        for action in actions:
            self.assertTrue(action["source_refs"], action["id"])
            self.assertTrue(action["rationale"], action["id"])
            self.assertTrue(action["safety_condition"], action["id"])
            self.assertTrue(action["rollback"], action["id"])

    def test_all_validated_relationship_repairs_are_explicit(self):
        plan = self.load_json("cleanup-plan.json")
        relationships = json.loads(
            (self.root / "audit/task-588/relationship-validation.json").read_text(
                encoding="utf-8"
            )
        )
        expected = {
            (edge["source_id"], edge["kind"], edge["resolved_target_id"])
            for edge in relationships["edges"]
            if edge["published_recommended_action"] == "repair"
        }
        actual = {
            (edge["source_id"], edge["kind"], edge["resolved_target_id"])
            for edge in plan["dependency_repairs"]
        }
        self.assertEqual(expected, actual)
        self.assertEqual(23, len(actual))
        for edge in plan["dependency_repairs"]:
            self.assertTrue(edge["recommendation"])
            self.assertTrue(edge["safety_condition"])
            self.assertTrue(edge["rollback"])

    def test_batches_are_ordered_and_reversible(self):
        plan = self.load_json("cleanup-plan.json")
        batches = plan["batches"]
        self.assertEqual([0, 1, 2, 3, 4], [batch["id"] for batch in batches])
        for batch in batches:
            self.assertTrue(batch["preconditions"])
            self.assertTrue(batch["rollback"])

    def test_exclusions_and_conflicts_are_not_hidden(self):
        plan = self.load_json("cleanup-plan.json")
        exclusions = plan["explicit_exclusions"]
        self.assertEqual(
            [567, 568], [item["id"] for item in exclusions["needs_decision"]]
        )
        self.assertEqual(25, len(exclusions["current_active_outside_baseline"]["ids"]))
        self.assertIn("docs/HAMMER_VOICE.md", exclusions["protected_documentation"])
        conflict_ids = {item["id"] for item in plan["action_conflicts"]}
        self.assertIn(522, conflict_ids)
        self.assertIn(425, conflict_ids)

    def test_proposal_is_read_only_and_requires_approval(self):
        epics = self.load_json("epic-plan.json")
        cleanup = self.load_json("cleanup-plan.json")
        self.assertFalse(epics["mutation_executed"])
        self.assertFalse(cleanup["mutation_executed"])
        self.assertEqual("proposal_requires_explicit_owner_approval", cleanup["status"])


if __name__ == "__main__":
    unittest.main()
