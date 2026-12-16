"""Focused tests for the independent task-713 audit verification."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.verify_task_713_audit import (
    STATE_FOLDERS,
    check_range_references,
    classify,
    parse_range_references,
    scan_board,
)

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "audit/task-713/verification.json"
MATRIX = ROOT / "audit/task-691/impact-matrix.md"
REVISION = "ec19d3ecc092952e9e514c0263b810268defa498"


class Task713AuditVerificationTests(unittest.TestCase):
    def test_exact_metadata_predicates(self):
        cases = {
            ("task", None, None): "legacy_task_candidate",
            ("task", "generic-task-workflow", 1): "legacy_task_candidate",
            ("code", "code-delivery-workflow", 1): "code_workflow_candidate",
            ("task", "task-workflow", 1): "final_task",
            ("code", "code-workflow", 1): "final_code",
            (None, None, None): "missing_type",
            ("task", "generic-task-workflow", 2): "partial_or_invalid_task_code",
            ("task", None, 1): "partial_or_invalid_task_code",
            ("task", "task-workflow", 2): "partial_or_invalid_task_code",
            ("code", "code-workflow", 2): "partial_or_invalid_task_code",
            ("issue", None, None): "other_type_missing_workflow",
            ("issue", "issue-resolution-workflow", 1): "other_type_with_workflow",
        }
        for (task_type, workflow, version), expected in cases.items():
            with self.subTest(task_type=task_type, workflow=workflow, version=version):
                metadata = {"Ty": task_type}
                if workflow is not None:
                    metadata["Wf"] = workflow
                if version is not None:
                    metadata["Wv"] = version
                self.assertEqual(expected, classify(metadata))

    def test_board_scan_uses_metadata_not_folder_or_branch(self):
        with tempfile.TemporaryDirectory() as temporary:
            board = Path(temporary)
            for folder in STATE_FOLDERS.values():
                (board / folder).mkdir()
            record = board / "backlog/7-code-looking-folder"
            record.mkdir()
            (record / "meta.json").write_text(
                json.dumps(
                    {
                        "Id": 7,
                        "Ty": "code",
                        "Wf": "code-delivery-workflow",
                        "Wv": 1,
                        "Br": "not-a-guessed-branch",
                    }
                ),
                encoding="utf-8",
            )
            result = scan_board(board)
            self.assertEqual(1, result["physical_records"])
            self.assertEqual(1, result["classifications"]["code_workflow_candidate"])
            self.assertEqual([7], result["code_workflow_candidate_ids"])
            self.assertEqual(
                [" .tasks/backlog/7-code-looking-folder".strip()],
                [result["branch_pattern_violations"][0]],
            )

    def test_range_parser_does_not_treat_timestamp_as_path(self):
        references = parse_range_references(
            "Generated at: `2026-12-16T05:21:30Z`; "
            "read `tasks_ai/hooks.py:10-33` and `README.md:1-14,49-74`."
        )
        self.assertEqual(
            [
                {"path": "tasks_ai/hooks.py", "ranges": [(10, 33)]},
                {"path": "README.md", "ranges": [(1, 14), (49, 74)]},
            ],
            references,
        )

    def test_all_canonical_matrix_ranges_are_valid(self):
        result = check_range_references(
            ROOT, REVISION, MATRIX.read_text(encoding="utf-8")
        )
        self.assertEqual("PASS", result["status"])
        self.assertEqual(133, result["references_checked"])
        self.assertEqual(127, result["unique_references_checked"])
        self.assertEqual(0, result["missing_or_out_of_range"])

    def test_multi_range_references_are_checked_in_full(self):
        references = parse_range_references(MATRIX.read_text(encoding="utf-8"))
        by_path = {}
        for reference in references:
            by_path.setdefault(reference["path"], []).append(reference["ranges"])
        self.assertIn(
            [(1, 14), (49, 74), (119, 147), (172, 199)],
            by_path["README.md"],
        )
        self.assertIn(
            [(38, 110), (157, 213), (304, 338)],
            by_path["docs/TROUBLESHOOTING.md"],
        )
        self.assertIn(
            [(331, 510), (651, 807), (809, 1006)],
            by_path["tasks_ai/pipeline_hooks.py"],
        )

    def test_omitted_production_consumers_have_exact_matrix_dispositions(self):
        matrix = MATRIX.read_text(encoding="utf-8")
        expected = {
            "K01": ("tasks_ai/git_service.py", "get_next_logical_state"),
            "K02": ("tasks_ai/utils.py", "perform_move"),
            "K03": ("tasks_ai/task_id_allocator.py", "STATE_FOLDERS"),
            "K04": ("tasks_ai/guard_engine.py", "STATE_FOLDERS"),
            "K05": ("tasks_ai/audit.py", "patch"),
            "K06": ("tasks_ai/review_paths.py", "review"),
            "K07": ("tasks_ai/cli_engine.py", "find_task"),
            "K08": ("tasks_ai/__init__.py", "TasksCLI"),
            "K09": ("tasks_ai/cli.py", "_clear_delete_marks"),
            "K10": ("tasks_ai/cli.py", "_auto_archive"),
            "K11": ("tasks_ai/cli.py", "STATE_FOLDERS"),
            "K12": ("tasks_ai/cli.py", "reconcile"),
            "K13": ("tasks_ai/cli.py", "archive"),
            "K14": ("tasks_ai/cli.py", "undo"),
            "K15": ("tasks_ai/cli.py", "STATE_FOLDERS"),
            "K16": ("tasks_ai/watch.py", "publish"),
            "K17": ("tasks_ai/commit_whitelist.py", "commit"),
        }
        for identifier, (path, symbol) in expected.items():
            with self.subTest(identifier=identifier):
                self.assertIn(f"| {identifier} | `{path}:", matrix)
                source = subprocess.run(
                    ["git", "show", f"{REVISION}:{path}"],
                    cwd=ROOT,
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout
                self.assertIn(symbol, source)

    def test_final_workflow_identities_and_obsolete_registry_state(self):
        evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        check = evidence["checks"]["final_workflow_identities"]
        self.assertEqual("PASS", check["status"])
        self.assertEqual(
            {"Ty": "task", "Wf": "task-workflow", "Wv": 1},
            check["required_final_identities"]["task"],
        )
        self.assertEqual(
            {"Ty": "code", "Wf": "code-workflow", "Wv": 1},
            check["required_final_identities"]["code"],
        )
        self.assertEqual(
            1, check["current_registry_literal_counts"]["generic-task-workflow"]
        )
        self.assertEqual(
            1, check["current_registry_literal_counts"]["code-delivery-workflow"]
        )
        self.assertEqual(0, check["current_registry_literal_counts"]["task-workflow"])
        self.assertEqual(0, check["current_registry_literal_counts"]["code-workflow"])

    def test_machine_evidence_distinguishes_historical_snapshot_from_current_board(
        self,
    ):
        evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        self.assertEqual("PASS", evidence["verdict"])
        self.assertEqual([], evidence["discrepancies"])
        source = evidence["checks"]["source_revision"]
        self.assertEqual(REVISION, source["selected_revision"])
        self.assertTrue(source["audit_current_for_selected_main_revision"])
        self.assertEqual([], source["production_runtime_changes_since_audit_source"])
        board = evidence["checks"]["current_physical_board"]
        self.assertNotEqual(
            evidence["checks"]["source_revision"]["audit_board_snapshot_generated_at"],
            board["recomputed_at"],
        )
        self.assertTrue(board["snapshot_counts_are_timestamps_not_caps"])
        self.assertEqual(
            {
                "e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e",
            },
            {evidence["checks"]["protected_hashes"]["protected_root"]["sha256"]},
        )

    def test_published_d01_d06_dispositions_are_all_confirmed(self):
        evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        check = evidence["checks"]["task_692_discrepancies"]
        self.assertEqual("PASS", check["status"])
        self.assertEqual(
            {f"D{number:02d}" for number in range(1, 7)}, set(check["resolved"])
        )
        self.assertTrue(all(check["resolved"].values()))


if __name__ == "__main__":
    unittest.main()
