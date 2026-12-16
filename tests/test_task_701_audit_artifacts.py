"""Focused checks for the refreshed task 691 audit artifacts."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts.generate_task_code_audit import (
    build_create_call_sites,
    classify,
)

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "audit/task-691"
REFERENCE_PATTERN = re.compile(r"`([^`\n]+?):(\d+)(?:-(\d+))?(?:,(\d+)(?:-(\d+))?)?`")


def matrix_reference_failures(matrix: str, root: Path) -> list[dict[str, object]]:
    failures = []
    for match in REFERENCE_PATTERN.finditer(matrix):
        path = match.group(1)
        numbers = [int(value) for value in match.groups()[1:] if value is not None]
        candidate = root / path
        if not candidate.is_file():
            failures.append({"path": path, "numbers": numbers, "reason": "missing"})
            continue
        line_count = len(candidate.read_text(encoding="utf-8").splitlines())
        if max(numbers) > line_count:
            failures.append(
                {
                    "path": path,
                    "numbers": numbers,
                    "line_count": line_count,
                    "reason": "out_of_range",
                }
            )
    return failures


class Task701AuditArtifactTests(unittest.TestCase):
    def test_metadata_predicates_are_unchanged_and_fail_closed(self):
        self.assertEqual(
            (
                "legacy_task_candidate",
                "Ty=task and Wf/Wv both absent",
            ),
            classify({"Ty": "task"}),
        )
        self.assertEqual(
            (
                "legacy_task_candidate",
                "Ty=task and obsolete generic-task-workflow@1",
            ),
            classify({"Ty": "task", "Wf": "generic-task-workflow", "Wv": 1}),
        )
        self.assertEqual(
            (
                "code_workflow_candidate",
                "Ty=code and obsolete code-delivery-workflow@1",
            ),
            classify({"Ty": "code", "Wf": "code-delivery-workflow", "Wv": 1}),
        )
        self.assertEqual("missing_type", classify({})[0])
        self.assertEqual(
            "partial_or_invalid_task_code",
            classify({"Ty": "task", "Wf": "generic-task-workflow", "Wv": 2})[0],
        )

    def test_published_ledger_is_timestamped_evidence(self):
        rows = [
            json.loads(line)
            for line in (AUDIT / "board-inventory.jsonl").read_text().splitlines()
        ]
        manifest = json.loads((AUDIT / "board-snapshot.json").read_text())
        counts = Counter(row["classification"] for row in rows)

        self.assertEqual(manifest["physical_records"], len(rows))
        self.assertEqual(manifest["physical_records"], len({row["id"] for row in rows}))
        self.assertEqual(
            manifest["physical_records"], len({row["path"] for row in rows})
        )
        self.assertEqual(
            manifest["non_archived_records"],
            sum(row["state"] != "archived" for row in rows),
        )
        self.assertEqual(dict(sorted(counts.items())), manifest["classifications"])
        self.assertEqual(
            "timestamped_board_evidence_snapshot",
            manifest["artifact_kind"],
        )
        self.assertTrue(manifest["contract"]["counts_are_timestamped_evidence"])
        self.assertFalse(manifest["contract"]["counts_are_invariant_totals"])
        self.assertFalse(manifest["contract"]["counts_are_migration_caps"])
        self.assertIn(
            "recompute the exact candidate set",
            manifest["contract"]["migration_selection"],
        )

    def test_snapshot_counts_are_not_encoded_as_migration_caps(self):
        matrix = (AUDIT / "impact-matrix.md").read_text(encoding="utf-8")
        verification = json.loads((AUDIT / "verification.json").read_text())
        physical = verification["checks"]["physical_board_records"]

        self.assertFalse(physical["counts_are_invariant_totals"])
        self.assertFalse(physical["counts_are_migration_caps"])
        self.assertTrue(
            physical[
                "migration_must_recompute_candidates_from_metadata_at_execution_time"
            ]
        )
        self.assertIn(
            "evidence snapshots, not invariant totals or migration caps",
            matrix,
        )
        self.assertIn(
            "recompute the exact candidate set from each record's metadata",
            matrix,
        )

    def test_generator_reproduces_a_physical_ledger(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            board = root / "board"
            output = root / "output"
            for folder in (
                "backlog",
                "ready",
                "progressing",
                "testing",
                "review",
                "staging",
                "pr",
                "provisioning",
                "blocked",
                "done",
                "archived",
                "rejected",
            ):
                (board / folder).mkdir(parents=True)
            record = board / "backlog/7-task-example"
            record.mkdir()
            (record / "meta.json").write_text(
                json.dumps({"Id": 7, "Ty": "task", "Br": "7-PROGRESSING"}),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/generate_task_code_audit.py"),
                    "--board",
                    str(board),
                    "--output-dir",
                    str(output),
                    "--source-revision",
                    "test-revision",
                    "--generated-at",
                    "2026-01-01T00:00:00Z",
                ],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(1, json.loads(result.stdout)["physical_records"])
            rows = [
                json.loads(line)
                for line in (output / "board-inventory.jsonl").read_text().splitlines()
            ]
            self.assertEqual("legacy_task_candidate", rows[0]["classification"])
            manifest = json.loads((output / "board-snapshot.json").read_text())
            self.assertEqual("test-revision", manifest["source_revision"])
            self.assertEqual(
                "2026-01-01T00:00:00Z",
                manifest["generated_at"],
            )
            self.assertFalse(manifest["contract"]["counts_are_migration_caps"])

    def test_task_692_d01_d06_are_resolved_with_exact_evidence(self):
        matrix = (AUDIT / "impact-matrix.md").read_text(encoding="utf-8")
        verification = json.loads((AUDIT / "verification.json").read_text())
        resolved = verification["checks"]["task_692_discrepancies"]["resolved"]

        self.assertEqual({"D01", "D02", "D03", "D04", "D05", "D06"}, set(resolved))
        self.assertIn("`tasks_ai/hooks.py:10-33`", matrix)
        self.assertNotIn("`tasks_ai/hooks.py:10-34`", matrix)
        self.assertTrue((AUDIT / "create-call-sites.txt").is_file())
        self.assertIn("`d31aa13f0b0ba27e2361ce2e2a0390f596575f42`", matrix)
        self.assertIn("`docs/TROUBLESHOOTING.md:38-110,157-213,304-338`", matrix)
        self.assertIn(
            "recompute the exact candidate set from each record's metadata",
            matrix,
        )

        omitted_references = {
            "tasks_ai/git_service.py:343-352",
            "tasks_ai/utils.py:600-688",
            "tasks_ai/task_id_allocator.py:11-29",
            "tasks_ai/guard_engine.py:266-310",
            "tasks_ai/audit.py:8-175",
            "tasks_ai/review_paths.py:7-31",
            "tasks_ai/cli_engine.py:91-99",
            "tasks_ai/__init__.py:1",
            "tasks_ai/cli.py:516-546",
            "tasks_ai/cli.py:563-613",
            "tasks_ai/cli.py:806-949",
            "tasks_ai/cli.py:1132-1170",
            "tasks_ai/cli.py:1222-1229",
            "tasks_ai/cli.py:1410-1417",
            "tasks_ai/cli.py:1459-1475",
        }
        for reference in omitted_references:
            with self.subTest(reference=reference):
                self.assertIn(f"`{reference}`", matrix)
        self.assertIn("`tasks_ai/watch.py:13-39,107-124`", matrix)
        self.assertIn("`tasks_ai/commands/move.py:368`", matrix)
        self.assertIn("`tasks_ai/commit_whitelist.py:10-139`", matrix)
        self.assertIn("`tasks_ai/git_service.py:430-444,507-523`", matrix)
        self.assertIn("`repo.py:465-560,732-737,810-811`", matrix)

    def test_matrix_has_no_missing_or_out_of_range_references(self):
        matrix = (AUDIT / "impact-matrix.md").read_text(encoding="utf-8")
        self.assertEqual([], matrix_reference_failures(matrix, ROOT))

    def test_create_call_site_artifact_is_exact_and_present(self):
        artifact = AUDIT / "create-call-sites.txt"
        self.assertTrue(artifact.is_file())
        python_calls, cli_calls = build_create_call_sites(ROOT)
        text = artifact.read_text(encoding="utf-8")
        self.assertIn(
            f"Python create/create_task calls: {len(python_calls)}",
            text,
        )
        self.assertIn(f"CLI create argument sites: {len(cli_calls)}", text)
        for call in python_calls + cli_calls:
            self.assertIn(call, text)

    def test_protected_hashes_are_scoped_separately(self):
        verification = json.loads((AUDIT / "verification.json").read_text())
        protected = verification["checks"]["protected_files"]
        self.assertEqual(
            "694199e8799982368964380749114f7ddb85f06e15b0d83c7f999387956d2f85",
            protected["tracked_main_content_sha256"],
        )
        self.assertEqual(
            "e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e",
            protected["protected_root_sha256"],
        )
        self.assertTrue(protected["protected_root_unchanged"])


if __name__ == "__main__":
    unittest.main()
