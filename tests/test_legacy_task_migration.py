import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tasks_ai.commands.doctor import (
    is_historical_task_origin,
    is_valid_legacy_origin,
)

SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "migrate_legacy_task_records.py"
)
SPEC = importlib.util.spec_from_file_location("migrate_legacy_task_records", SCRIPT)
migration = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = migration
SPEC.loader.exec_module(migration)


def audit_inventory_plan(inventory_path):
    rows = [
        json.loads(line)
        for line in inventory_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with tempfile.TemporaryDirectory(prefix="migration-inventory-") as temporary:
        board = Path(temporary) / ".tasks"
        for state in migration.BOARD_STATE_DIRS:
            (board / state).mkdir(parents=True)
        for row in rows:
            record = board / row["state"] / Path(row["path"]).name
            record.mkdir()
            metadata = {"Id": row["id"]}
            if row["type"] is not None:
                metadata["Ty"] = row["type"]
            if row["workflow"] is not None:
                metadata["Wf"] = row["workflow"]
            if row["workflow_version"] is not None:
                metadata["Wv"] = row["workflow_version"]
            (record / "meta.json").write_text(json.dumps(metadata), encoding="utf-8")
        plan = migration.build_plan(board)
        actual = {
            "candidate": len(plan.candidates),
            "untouched": len(plan.untouched),
            "rejected": len(plan.rejected),
            "legacy_task_candidate": sum(
                record.classification == "legacy_task_candidate"
                for record in plan.candidates
            ),
            "code_workflow_candidate": sum(
                record.classification == "obsolete_code_workflow_candidate"
                for record in plan.candidates
            ),
        }
    expected = {
        "candidate": sum(
            row["classification"]
            in {"legacy_task_candidate", "code_workflow_candidate"}
            for row in rows
        ),
        "untouched": sum(
            row["classification"].startswith("other_type") for row in rows
        ),
        "rejected": sum(row["classification"] == "missing_type" for row in rows),
        "legacy_task_candidate": sum(
            row["classification"] == "legacy_task_candidate" for row in rows
        ),
        "code_workflow_candidate": sum(
            row["classification"] == "code_workflow_candidate" for row in rows
        ),
    }
    return actual, expected


class LegacyTaskMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.board = self.root / ".tasks"
        for state in migration.BOARD_STATE_DIRS:
            (self.board / state).mkdir(parents=True)

    def tearDown(self):
        self.temporary.cleanup()

    def add_record(self, state, name, metadata, raw=None, board=None):
        record = (board or self.board) / state / name
        record.mkdir()
        metadata_path = record / "meta.json"
        if raw is None:
            raw = json.dumps(metadata, indent=2).encode()
        metadata_path.write_bytes(raw)
        (record / "story.md").write_text(f"story for {name}\n", encoding="utf-8")
        (record / "activity.log").write_text("activity\n", encoding="utf-8")
        return record

    def legacy_metadata(self, record_id, workflow=None, version=None):
        metadata = {
            "Id": record_id,
            "Ti": f"Record {record_id}",
            "Ty": "task",
            "Cr": "261214 17:38",
            "Pr": 1,
            "Br": f"{record_id}-PROGRESSING",
            "Pt": 0,
            "Rv": 2,
            "St": "BACKLOG",
            "Bl": [],
            "Rr": True,
            "Unknown": {"keep": "exactly"},
        }
        if workflow is not None:
            metadata["Wf"] = workflow
        if version is not None:
            metadata["Wv"] = version
        return metadata

    def test_dry_run_is_default_and_does_not_lock_or_write(self):
        target = self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        before = (target / "meta.json").read_bytes()
        result = migration.main(["--board", str(self.board)])
        self.assertEqual(result, 0)
        self.assertFalse((self.board / ".hammer-lock").exists())
        self.assertEqual((target / "meta.json").read_bytes(), before)

    def test_dry_run_report_states_unverified_preservation_and_no_git(self):
        self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        report = migration.plan_document(migration.build_plan(self.board), "dry-run")
        self.assertFalse(report["preservation_verified"])
        self.assertFalse(any(report["preservation_checks"].values()))
        self.assertFalse(report["git_command_invoked"])
        self.assertFalse(report["git_state_inspected"])
        self.assertFalse(report["git_paths_mutated"])

    def test_canonical_independent_verification_passed(self):
        repo = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            ["git", "show", "4f2fe27a:audit/task-713/verification.json"],
            cwd=repo,
            capture_output=True,
            check=True,
        )
        verification = json.loads(result.stdout)
        self.assertEqual(verification["verdict"], "PASS")
        self.assertEqual(verification["discrepancies"], [])
        self.assertFalse(
            verification["inputs"]["other_task_branches_or_worktrees_read"]
        )
        self.assertTrue(
            verification["checks"]["current_physical_board"][
                "snapshot_counts_are_timestamps_not_caps"
            ]
        )

    def test_canonical_refreshed_inventory_matches_exact_predicates(self):
        repo = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            ["git", "show", "4f2fe27a:audit/task-691/board-inventory.jsonl"],
            cwd=repo,
            capture_output=True,
            check=True,
        )
        inventory = self.root / "canonical-board-inventory.jsonl"
        inventory.write_bytes(result.stdout)
        actual, expected = audit_inventory_plan(inventory)
        self.assertEqual(actual, expected)

        snapshot_result = subprocess.run(
            ["git", "show", "4f2fe27a:audit/task-691/board-snapshot.json"],
            cwd=repo,
            capture_output=True,
            check=True,
        )
        snapshot = json.loads(snapshot_result.stdout)
        classifications = snapshot["classifications"]
        self.assertEqual(
            actual["legacy_task_candidate"],
            classifications["legacy_task_candidate"],
        )
        self.assertEqual(
            actual["code_workflow_candidate"],
            classifications["code_workflow_candidate"],
        )
        self.assertFalse(snapshot["contract"]["counts_are_migration_caps"])
        self.assertFalse(snapshot["contract"]["counts_are_invariant_totals"])

    def test_candidate_counts_are_computed_from_metadata(self):
        for legacy_count, code_count in ((0, 0), (1, 1), (7, 3), (23, 11)):
            with self.subTest(legacy_count=legacy_count, code_count=code_count):
                board = self.root / f"board-{legacy_count}-{code_count}"
                for state in migration.BOARD_STATE_DIRS:
                    (board / state).mkdir(parents=True)
                record_id = 1
                for index in range(legacy_count):
                    metadata = self.legacy_metadata(record_id)
                    if index % 2:
                        metadata["Wf"] = "generic-task-workflow"
                        metadata["Wv"] = 1
                    self.add_record(
                        "backlog",
                        f"{record_id}-task-example",
                        metadata,
                        board=board,
                    )
                    record_id += 1
                for _ in range(code_count):
                    metadata = self.legacy_metadata(record_id)
                    metadata["Ty"] = "code"
                    metadata["Wf"] = "code-delivery-workflow"
                    metadata["Wv"] = 1
                    self.add_record(
                        "progressing",
                        f"{record_id}-code-example",
                        metadata,
                        board=board,
                    )
                    record_id += 1

                untouched = [
                    self.add_record(
                        "done",
                        f"{record_id}-issue-example",
                        {"Id": record_id, "Ty": "issue"},
                        board=board,
                    ),
                ]
                record_id += 1
                untouched.append(
                    self.add_record(
                        "done",
                        f"{record_id}-task-final",
                        {
                            "Id": record_id,
                            "Ty": "task",
                            "Wf": "task-workflow",
                            "Wv": 1,
                        },
                        board=board,
                    )
                )
                record_id += 1
                untouched.append(
                    self.add_record(
                        "done",
                        f"{record_id}-code-final",
                        {
                            "Id": record_id,
                            "Ty": "code",
                            "Wf": "code-workflow",
                            "Wv": 1,
                        },
                        board=board,
                    )
                )
                record_id += 1
                rejected = self.add_record(
                    "backlog",
                    f"{record_id}-task-partial",
                    {"Id": record_id, "Ty": "task", "Wf": "task-workflow"},
                    board=board,
                )
                untouched_bytes = {
                    record: (record / "meta.json").read_bytes() for record in untouched
                }
                rejected_bytes = (rejected / "meta.json").read_bytes()

                plan = migration.build_plan(board)
                expected_count = legacy_count + code_count
                self.assertEqual(len(plan.candidates), expected_count)
                self.assertEqual(
                    sum(
                        record.classification == "legacy_task_candidate"
                        for record in plan.candidates
                    ),
                    legacy_count,
                )
                self.assertEqual(
                    sum(
                        record.classification == "obsolete_code_workflow_candidate"
                        for record in plan.candidates
                    ),
                    code_count,
                )
                self.assertEqual(len(plan.untouched), 3)
                self.assertEqual(len(plan.rejected), 1)

                result = migration.apply_plan(
                    plan, self.root / f"backups-{legacy_count}"
                )
                self.assertEqual(result["counts"]["candidate"], expected_count)
                for row in result["candidates"]:
                    if row["classification"] == "obsolete_code_workflow_candidate":
                        expected_keys = {"Wf", "LegacyOrigin"}
                    elif row["delta"]["Wf"]["before"] == "generic-task-workflow":
                        expected_keys = {"Ty", "Wf", "LegacyOrigin"}
                    else:
                        expected_keys = {"Ty", "Wf", "Wv", "LegacyOrigin"}
                    self.assertEqual(set(row["delta"]), expected_keys)
                for record in plan.candidates:
                    metadata = json.loads(record.metadata_path.read_text())
                    self.assertEqual(metadata["Wf"], "code-workflow")
                    self.assertEqual(metadata["Wv"], 1)
                    self.assertEqual(metadata["Ty"], "code")
                    expected_origin = (
                        migration.LEGACY_ORIGIN_TASK
                        if record.classification == "legacy_task_candidate"
                        else migration.LEGACY_ORIGIN_CODE
                    )
                    self.assertEqual(metadata["LegacyOrigin"], expected_origin)
                    self.assertEqual(metadata["Unknown"], {"keep": "exactly"})
                for record, original in untouched_bytes.items():
                    self.assertEqual((record / "meta.json").read_bytes(), original)
                self.assertEqual((rejected / "meta.json").read_bytes(), rejected_bytes)

    def test_candidate_set_is_recomputed_without_a_fixed_cap(self):
        for record_id in range(1, 4):
            self.add_record(
                "backlog",
                f"{record_id}-task-example",
                self.legacy_metadata(record_id),
            )
        first = migration.build_plan(self.board)
        self.assertEqual(len(first.candidates), 3)

        for record_id in range(4, 9):
            self.add_record(
                "progressing",
                f"{record_id}-task-example",
                self.legacy_metadata(record_id),
            )
        second = migration.build_plan(self.board)
        self.assertEqual(len(second.candidates), 8)

        metadata = self.legacy_metadata(9)
        metadata["Ty"] = "code"
        metadata["Wf"] = "code-delivery-workflow"
        metadata["Wv"] = 1
        self.add_record("done", "9-code-example", metadata)
        third = migration.build_plan(self.board)
        self.assertEqual(len(third.candidates), 9)
        self.assertEqual(
            sum(
                record.classification == "obsolete_code_workflow_candidate"
                for record in third.candidates
            ),
            1,
        )

    def test_selection_ignores_misleading_folder_names(self):
        candidate = self.add_record(
            "backlog",
            "1-code-misleading-name",
            self.legacy_metadata(1),
        )
        final_code = self.add_record(
            "done",
            "2-task-misleading-name",
            {
                "Id": 2,
                "Ty": "code",
                "Wf": "code-workflow",
                "Wv": 1,
            },
        )
        final_bytes = (final_code / "meta.json").read_bytes()
        plan = migration.build_plan(self.board)
        self.assertEqual([record.path for record in plan.candidates], [candidate])
        self.assertEqual(
            [record.classification for record in plan.candidates],
            ["legacy_task_candidate"],
        )

        migration.apply_plan(plan, self.root / "backups")
        self.assertEqual((final_code / "meta.json").read_bytes(), final_bytes)
        self.assertEqual(candidate.name, "1-code-misleading-name")
        metadata = json.loads((candidate / "meta.json").read_text())
        self.assertEqual(metadata["Ty"], "code")
        self.assertEqual(metadata["Wf"], "code-workflow")

    def test_all_states_and_both_task_candidate_shapes(self):
        for index, state in enumerate(migration.BOARD_STATE_DIRS, start=1):
            metadata = self.legacy_metadata(index)
            if index % 2:
                metadata["Wf"] = "generic-task-workflow"
                metadata["Wv"] = 1
            self.add_record(state, f"{index}-task-example", metadata)
        plan = migration.build_plan(self.board)
        self.assertEqual(len(plan.candidates), len(migration.BOARD_STATE_DIRS))
        self.assertEqual(
            {record.state for record in plan.candidates},
            set(migration.BOARD_STATE_DIRS),
        )
        self.assertEqual(
            {record.classification for record in plan.candidates},
            {"legacy_task_candidate"},
        )

    def test_fail_closed_rejections(self):
        cases = [
            ("partial-task", {"Id": 1, "Ty": "task", "Wf": "task-workflow"}),
            (
                "unknown-version",
                {"Id": 2, "Ty": "task", "Wf": "task-workflow", "Wv": 2},
            ),
            ("unknown-identity", {"Id": 3, "Ty": "task", "Wf": "unknown", "Wv": 1}),
            (
                "mismatch",
                {"Id": 4, "Ty": "task", "Wf": "code-workflow", "Wv": 1},
            ),
            ("missing-type", {"Id": 5}),
            ("unsupported-type", {"Id": 6, "Ty": "unknown"}),
            ("partial-code", {"Id": 7, "Ty": "code", "Wf": "code-workflow"}),
            (
                "bad-marker",
                {
                    "Id": 8,
                    "Ty": "code",
                    "Wf": "code-workflow",
                    "Wv": 1,
                    "LegacyOrigin": {"Type": "task"},
                },
            ),
        ]
        for name, metadata in cases:
            self.add_record("backlog", f"{name}-example", metadata)
        self.add_record("backlog", "malformed-example", {}, raw=b"{not json")
        self.add_record("backlog", "duplicate-a-example", {"Id": 99, "Ty": "task"})
        self.add_record("backlog", "duplicate-b-example", {"Id": 99, "Ty": "task"})
        plan = migration.build_plan(self.board)
        self.assertEqual(len(plan.candidates), 0)
        self.assertEqual(len(plan.rejected), 11)
        self.assertEqual(
            {record.classification for record in plan.rejected},
            {
                "partial",
                "unknown_version",
                "unknown_identity",
                "type_workflow_mismatch",
                "missing_type",
                "unsupported_type",
                "invalid_legacy_origin",
                "malformed",
                "duplicate_id",
            },
        )
        self.assertTrue(all(record.reason for record in plan.rejected))
        self.assertTrue(all(record.action for record in plan.rejected))

    def test_apply_requires_explicit_authorization(self):
        with self.assertRaises(SystemExit) as raised:
            migration.parse_args(["--board", str(self.board), "--apply"])
        self.assertEqual(raised.exception.code, 2)
        args = migration.parse_args(
            [
                "--board",
                str(self.board),
                "--apply",
                "--confirm",
                migration.APPLY_CONFIRMATION,
            ]
        )
        self.assertTrue(args.apply)

    def test_manual_rollback_restores_exact_original_bytes(self):
        record = self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        original = (record / "meta.json").read_bytes()
        result = migration.apply_plan(
            migration.build_plan(self.board), self.root / "backups"
        )
        self.assertNotEqual((record / "meta.json").read_bytes(), original)
        migration.manual_rollback(self.board, Path(result["backup_path"]))
        self.assertEqual((record / "meta.json").read_bytes(), original)

    def test_failed_untouched_write_is_not_rewritten_during_rollback(self):
        self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        second = self.add_record("backlog", "2-task-example", self.legacy_metadata(2))
        original = (second / "meta.json").read_bytes()
        original_inode = (second / "meta.json").stat().st_ino
        original_atomic_write = migration.atomic_write
        calls = 0

        def fail_second(path, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated failure before second replacement")
            return original_atomic_write(path, data)

        migration.atomic_write = fail_second
        try:
            with self.assertRaises(migration.MigrationError):
                migration.apply_plan(
                    migration.build_plan(self.board), self.root / "backups"
                )
        finally:
            migration.atomic_write = original_atomic_write
        self.assertEqual((second / "meta.json").read_bytes(), original)
        self.assertEqual((second / "meta.json").stat().st_ino, original_inode)

    def test_apply_rejects_any_board_plan_drift(self):
        self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        plan = migration.build_plan(self.board)
        untouched = self.add_record("done", "2-issue-example", {"Id": 2, "Ty": "issue"})
        original = (untouched / "meta.json").read_bytes()
        (untouched / "meta.json").write_bytes(original + b" ")
        with self.assertRaises(migration.MigrationError):
            migration.apply_plan(plan, self.root / "backups")

    def test_apply_is_idempotent_and_preserves_content(self):
        record = self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        story_before = (record / "story.md").read_bytes()
        activity_before = (record / "activity.log").read_bytes()
        first = migration.apply_plan(
            migration.build_plan(self.board), self.root / "backups"
        )
        self.assertEqual(first["counts"]["candidate"], 1)
        second_plan = migration.build_plan(self.board)
        self.assertEqual(len(second_plan.candidates), 0)
        self.assertEqual(
            second_plan.untouched[0].classification, "migrated_task_origin"
        )
        second = migration.apply_plan(second_plan, self.root / "backups")
        self.assertEqual(second["counts"]["candidate"], 0)
        self.assertEqual((record / "story.md").read_bytes(), story_before)
        self.assertEqual((record / "activity.log").read_bytes(), activity_before)

    def test_interruption_rolls_back_exact_original_bytes(self):
        first = self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        second = self.add_record("backlog", "2-task-example", self.legacy_metadata(2))
        originals = {
            first: (first / "meta.json").read_bytes(),
            second: (second / "meta.json").read_bytes(),
        }
        original_atomic_write = migration.atomic_write
        calls = 0

        def fail_once(path, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated interruption")
            return original_atomic_write(path, data)

        migration.atomic_write = fail_once
        try:
            with self.assertRaises(migration.MigrationError):
                migration.apply_plan(
                    migration.build_plan(self.board), self.root / "backups"
                )
        finally:
            migration.atomic_write = original_atomic_write
        for record, original in originals.items():
            self.assertEqual((record / "meta.json").read_bytes(), original)

    def test_backup_journal_and_manifest_are_reviewable(self):
        self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        result = migration.apply_plan(
            migration.build_plan(self.board), self.root / "backups"
        )
        backup = Path(result["backup_path"])
        manifest = json.loads((backup / "manifest.json").read_text())
        self.assertEqual(len(manifest["files"]), 1)
        self.assertEqual(
            manifest["files"][0]["before_sha256"],
            migration.sha256_file(backup / manifest["files"][0]["backup_file"]),
        )
        self.assertEqual(
            manifest["files"][0]["after_sha256"],
            migration.sha256_file(
                self.board / "backlog" / "1-task-example" / "meta.json"
            ),
        )
        events = [
            json.loads(line)
            for line in (backup / "rollback-journal.jsonl").read_text().splitlines()
        ]
        self.assertEqual(
            [event["step"] for event in events],
            ["planned", "backed_up", "written", "verified", "complete"],
        )

    def test_git_state_and_paths_are_untouched(self):
        sentinel = self.root / "sentinel"
        sentinel.mkdir()
        subprocess.run(["git", "init", "-q", str(sentinel)], check=True)
        subprocess.run(
            ["git", "-C", str(sentinel), "config", "user.email", "a@b.c"], check=True
        )
        subprocess.run(
            ["git", "-C", str(sentinel), "config", "user.name", "Test"], check=True
        )
        (sentinel / "file.txt").write_text("content\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(sentinel), "add", "file.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(sentinel), "commit", "-qm", "initial"], check=True
        )
        before_refs = subprocess.run(
            ["git", "-C", str(sentinel), "show-ref"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        before_worktrees = subprocess.run(
            ["git", "-C", str(sentinel), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        before_status = subprocess.run(
            ["git", "-C", str(sentinel), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.add_record("backlog", "1-task-example", self.legacy_metadata(1))
        migration.apply_plan(migration.build_plan(self.board), self.root / "backups")
        after_refs = subprocess.run(
            ["git", "-C", str(sentinel), "show-ref"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        after_worktrees = subprocess.run(
            ["git", "-C", str(sentinel), "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        after_status = subprocess.run(
            ["git", "-C", str(sentinel), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertEqual(after_refs, before_refs)
        self.assertEqual(after_worktrees, before_worktrees)
        self.assertEqual(after_status, before_status)

    def test_symlinked_record_and_in_board_backup_are_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.board / "backlog" / "1-task-linked").symlink_to(
            outside, target_is_directory=True
        )
        plan = migration.build_plan(self.board)
        self.assertEqual(len(plan.rejected), 1)
        self.assertEqual(plan.rejected[0].classification, "symlink_record")
        self.add_record("progressing", "2-task-example", self.legacy_metadata(2))
        with self.assertRaises(migration.MigrationError):
            migration.apply_plan(
                migration.build_plan(self.board), self.board / "backups"
            )

    def test_current_tooling_recognizes_only_the_exact_task_origin_marker(self):
        self.assertTrue(
            is_valid_legacy_origin(
                {
                    "Ty": "code",
                    "Wf": "code-workflow",
                    "Wv": 1,
                    "LegacyOrigin": migration.LEGACY_ORIGIN_CODE,
                }
            )
        )
        self.assertFalse(
            is_valid_legacy_origin(
                {
                    "Ty": "code",
                    "Wf": "code-workflow",
                    "Wv": 1,
                    "LegacyOrigin": {"Type": "task"},
                }
            )
        )
        self.assertTrue(
            is_historical_task_origin(
                {
                    "Ty": "code",
                    "Wf": "code-workflow",
                    "Wv": 1,
                    "LegacyOrigin": migration.LEGACY_ORIGIN_TASK,
                }
            )
        )
        self.assertFalse(
            is_historical_task_origin(
                {
                    "Ty": "code",
                    "Wf": "code-workflow",
                    "Wv": 1,
                    "LegacyOrigin": migration.LEGACY_ORIGIN_CODE,
                }
            )
        )
        self.assertFalse(
            is_historical_task_origin(
                {
                    "Ty": "code",
                    "Wf": "code-workflow",
                    "Wv": 1,
                    "LegacyOrigin": {"Type": "task"},
                }
            )
        )

    def test_script_has_no_hammer_or_git_dependency(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("tasks_ai", source)
        self.assertNotIn("subprocess", source)
        self.assertNotIn("os.system", source)


if __name__ == "__main__":
    unittest.main()
