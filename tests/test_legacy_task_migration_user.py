"""User-level tests for the standalone legacy-task migration CLI."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1] / "scripts" / "migrate_legacy_task_records.py"
)
CONFIRMATION = "MIGRATE-LEGACY-TASKS"
BOARD_STATES = (
    "backlog",
    "ready",
    "progressing",
    "testing",
    "review",
    "staging",
    "pr",
    "provisioning",
    "done",
    "archived",
    "rejected",
    "blocked",
)


class LegacyTaskMigrationUserTests(unittest.TestCase):
    """Exercise the public script against isolated board fixtures."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="legacy-migration-user-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.board = self.root / ".tasks"
        for state in BOARD_STATES:
            (self.board / state).mkdir(parents=True)

    def run_cli(self, *args, env=None, cwd=None):
        command = [sys.executable, str(SCRIPT), *map(str, args)]
        return subprocess.run(
            command,
            cwd=cwd or self.root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def run_json(self, *args, env=None):
        result = self.run_cli(*args, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        try:
            return result, json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise AssertionError(
                f"migration did not emit JSON: {result.stdout}"
            ) from error

    def add_record(self, state, folder, metadata, artifacts=True):
        record = self.board / state / folder
        record.mkdir()
        metadata_path = record / "meta.json"
        metadata_path.write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if artifacts:
            (record / "story.md").write_text(f"story for {folder}\n", encoding="utf-8")
            (record / "progress.md").write_text(
                f"progress for {folder}\n", encoding="utf-8"
            )
            (record / "activity.log").write_text("activity\n", encoding="utf-8")
            (record / "notes.md").write_text("notes\n", encoding="utf-8")
            evidence = record / "evidence"
            evidence.mkdir()
            (evidence / "proof.txt").write_text("proof\n", encoding="utf-8")
        return record

    @staticmethod
    def metadata(record_id, record_type="task", workflow=None, version=None):
        value = {
            "Id": record_id,
            "Ti": f"Record {record_id}",
            "Ty": record_type,
            "Cr": "261214 17:38",
            "Pr": 1,
            "Br": f"{record_id}-PROGRESSING",
            "Pt": record_id + 100,
            "Rv": 2,
            "St": "BACKLOG",
            "Bl": [f"{record_id + 200}-task-blocked"],
            "Rr": True,
            "Unknown": {"keep": "exactly"},
        }
        if workflow is not None:
            value["Wf"] = workflow
        if version is not None:
            value["Wv"] = version
        return value

    @staticmethod
    def tree_snapshot(root):
        found = {}
        for path in sorted(root.rglob("*")):
            if path.is_dir() or path.name == ".hammer-lock":
                continue
            found[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
        return found

    def test_dry_run_is_the_default_and_reports_a_deterministic_plan(self):
        record = self.add_record("backlog", "1-task-example", self.metadata(1))
        original = (record / "meta.json").read_bytes()
        before_tree = self.tree_snapshot(self.board)

        first = self.run_cli("--board", self.board)
        second = self.run_cli("--board", self.board)

        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        report = json.loads(first.stdout)
        self.assertEqual(report["mode"], "dry-run")
        self.assertEqual(
            report["counts"], {"candidate": 1, "untouched": 0, "rejected": 0}
        )
        self.assertEqual(report["candidates"][0]["path"], "backlog/1-task-example")
        self.assertEqual(
            report["candidates"][0]["delta"]["Ty"], {"before": "task", "after": "code"}
        )
        self.assertIn("after_sha256", report["candidates"][0])
        self.assertFalse(report["preservation_verified"])
        self.assertFalse(report["git_command_invoked"])
        self.assertFalse(report["git_state_inspected"])
        self.assertFalse(report["git_paths_mutated"])
        self.assertEqual((record / "meta.json").read_bytes(), original)
        self.assertEqual(self.tree_snapshot(self.board), before_tree)
        self.assertFalse((self.board / ".hammer-lock").exists())

    def test_board_path_must_be_explicit(self):
        result = self.run_cli()

        self.assertEqual(result.returncode, 2)
        self.assertIn("--board", result.stderr)

    def test_apply_requires_explicit_authorization(self):
        record = self.add_record("backlog", "1-task-example", self.metadata(1))
        original = (record / "meta.json").read_bytes()

        missing = self.run_cli("--board", self.board, "--apply")
        wrong = self.run_cli(
            "--board", self.board, "--apply", "--confirm", "wrong-token"
        )
        confirm_only = self.run_cli("--board", self.board, "--confirm", CONFIRMATION)

        self.assertEqual(missing.returncode, 2)
        self.assertIn("--apply requires --confirm", missing.stderr)
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("--apply requires --confirm", wrong.stderr)
        self.assertEqual(confirm_only.returncode, 0, confirm_only.stderr)
        self.assertEqual(json.loads(confirm_only.stdout)["mode"], "dry-run")
        self.assertEqual((record / "meta.json").read_bytes(), original)

    def test_candidate_counts_are_dynamic_and_have_no_fixed_cap(self):
        for record_id in range(1, 4):
            self.add_record(
                "backlog", f"{record_id}-task-example", self.metadata(record_id)
            )
        _, initial = self.run_json("--board", self.board)
        self.assertEqual(initial["counts"]["candidate"], 3)

        for record_id in range(4, 338):
            self.add_record(
                "progressing", f"{record_id}-task-example", self.metadata(record_id)
            )
        _, expanded = self.run_json("--board", self.board)

        self.assertEqual(expanded["counts"]["candidate"], 337)
        self.assertEqual(len(expanded["candidates"]), 337)
        self.assertEqual(
            [row["path"] for row in expanded["candidates"]],
            sorted(row["path"] for row in expanded["candidates"]),
        )

    def test_apply_makes_only_the_exact_transformations_and_preserves_records(self):
        legacy = self.add_record("backlog", "1-task-historical", self.metadata(1))
        obsolete_task = self.add_record(
            "ready",
            "2-task-obsolete-workflow",
            self.metadata(2, workflow="generic-task-workflow", version=1),
        )
        obsolete_code = self.add_record(
            "progressing",
            "3-code-obsolete-workflow",
            self.metadata(
                3, record_type="code", workflow="code-delivery-workflow", version=1
            ),
        )
        final_task = self.add_record(
            "done",
            "4-task-final",
            self.metadata(4, workflow="task-workflow", version=1),
        )
        final_code = self.add_record(
            "done",
            "5-code-final",
            self.metadata(5, record_type="code", workflow="code-workflow", version=1),
        )
        issue = self.add_record(
            "done", "6-issue-unrelated", self.metadata(6, record_type="issue")
        )
        untouched_records = (final_task, final_code, issue)
        untouched_bytes = {
            record: (record / "meta.json").read_bytes() for record in untouched_records
        }
        original_content = {
            record: self.tree_snapshot(record)
            for record in (legacy, obsolete_task, obsolete_code)
        }

        _, plan = self.run_json("--board", self.board)
        candidates = {row["path"]: row for row in plan["candidates"]}
        self.assertEqual(
            set(candidates),
            {
                "backlog/1-task-historical",
                "ready/2-task-obsolete-workflow",
                "progressing/3-code-obsolete-workflow",
            },
        )
        self.assertEqual(
            set(candidates["backlog/1-task-historical"]["delta"]),
            {"Ty", "Wf", "Wv", "LegacyOrigin"},
        )
        self.assertEqual(
            set(candidates["ready/2-task-obsolete-workflow"]["delta"]),
            {"Ty", "Wf", "LegacyOrigin"},
        )
        self.assertEqual(
            set(candidates["progressing/3-code-obsolete-workflow"]["delta"]),
            {"Wf", "LegacyOrigin"},
        )

        result, applied = self.run_json(
            "--board",
            self.board,
            "--apply",
            "--confirm",
            CONFIRMATION,
            "--backup-root",
            self.root / "backups",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(applied["mode"], "apply")
        self.assertTrue(applied["preservation_verified"])

        expected = {
            legacy: {
                "Ty": "code",
                "Wf": "code-workflow",
                "Wv": 1,
                "LegacyOrigin": {
                    "Type": "task",
                    "Workflow": "generic-task-workflow",
                },
            },
            obsolete_task: {
                "Ty": "code",
                "Wf": "code-workflow",
                "Wv": 1,
                "LegacyOrigin": {
                    "Type": "task",
                    "Workflow": "generic-task-workflow",
                },
            },
            obsolete_code: {
                "Ty": "code",
                "Wf": "code-workflow",
                "Wv": 1,
                "LegacyOrigin": {
                    "Type": "code",
                    "Workflow": "code-delivery-workflow",
                },
            },
        }
        for record, fields in expected.items():
            metadata = json.loads((record / "meta.json").read_text(encoding="utf-8"))
            for key, value in fields.items():
                self.assertEqual(metadata[key], value)
            self.assertEqual(metadata["Br"], f"{metadata['Id']}-PROGRESSING")
            self.assertEqual(metadata["Pt"], metadata["Id"] + 100)
            self.assertEqual(metadata["Bl"], [f"{metadata['Id'] + 200}-task-blocked"])
            self.assertEqual(metadata["Unknown"], {"keep": "exactly"})
            self.assertTrue(
                record.name.endswith("historical") or "obsolete" in record.name
            )

        for record, original in untouched_bytes.items():
            self.assertEqual((record / "meta.json").read_bytes(), original)
        for record, original in original_content.items():
            current = self.tree_snapshot(record)
            current.pop("meta.json")
            original.pop("meta.json")
            self.assertEqual(current, original)

    def test_partial_unknown_mismatched_and_malformed_records_are_rejected(self):
        cases = {
            "1-partial": {"Id": 1, "Ty": "task", "Wf": "task-workflow"},
            "2-unknown": {
                "Id": 2,
                "Ty": "task",
                "Wf": "unknown-workflow",
                "Wv": 1,
            },
            "3-mismatched": {
                "Id": 3,
                "Ty": "task",
                "Wf": "code-workflow",
                "Wv": 1,
            },
            "4-unknown-version": {
                "Id": 4,
                "Ty": "task",
                "Wf": "generic-task-workflow",
                "Wv": 2,
            },
            "5-missing-type": {"Id": 5},
            "6-unsupported-type": {"Id": 6, "Ty": "unknown"},
            "7-invalid-marker": {
                "Id": 7,
                "Ty": "code",
                "Wf": "code-workflow",
                "Wv": 1,
                "LegacyOrigin": {"Type": "task"},
            },
        }
        records = {
            name: self.add_record("backlog", name, metadata)
            for name, metadata in cases.items()
        }
        malformed = self.board / "backlog" / "8-malformed"
        malformed.mkdir()
        (malformed / "meta.json").write_bytes(b"{not json")
        records["8-malformed"] = malformed
        originals = {
            record: (record / "meta.json").read_bytes() for record in records.values()
        }

        _, report = self.run_json("--board", self.board)

        self.assertEqual(
            report["counts"], {"candidate": 0, "untouched": 0, "rejected": 8}
        )
        self.assertEqual(
            {row["classification"] for row in report["rejected"]},
            {
                "partial",
                "unknown_identity",
                "type_workflow_mismatch",
                "mismatched_version",
                "missing_type",
                "unsupported_type",
                "invalid_legacy_origin",
                "malformed",
            },
        )
        self.assertTrue(all(row["reason"] for row in report["rejected"]))
        self.assertTrue(
            all(row["required_operator_action"] for row in report["rejected"])
        )
        for record, original in originals.items():
            self.assertEqual((record / "meta.json").read_bytes(), original)

    def test_second_dry_run_and_second_apply_are_idempotent(self):
        record = self.add_record("backlog", "1-task-example", self.metadata(1))
        self.run_json("--board", self.board, "--apply", "--confirm", CONFIRMATION)
        migrated = (record / "meta.json").read_bytes()

        _, dry_run = self.run_json("--board", self.board)
        self.assertEqual(dry_run["counts"]["candidate"], 0)
        self.assertEqual(
            dry_run["untouched"][0]["classification"], "migrated_task_origin"
        )

        _, second_apply = self.run_json(
            "--board",
            self.board,
            "--apply",
            "--confirm",
            CONFIRMATION,
            "--backup-root",
            self.root / "backups",
        )
        self.assertEqual(second_apply["counts"]["candidate"], 0)
        self.assertIsNone(second_apply["backup_path"])
        self.assertEqual((record / "meta.json").read_bytes(), migrated)

    def test_backup_and_cli_rollback_restore_exact_original_bytes_safely(self):
        first = self.add_record("backlog", "1-task-first", self.metadata(1))
        second = self.add_record("ready", "2-task-second", self.metadata(2))
        originals = {
            first: (first / "meta.json").read_bytes(),
            second: (second / "meta.json").read_bytes(),
        }

        _, applied = self.run_json(
            "--board",
            self.board,
            "--apply",
            "--confirm",
            CONFIRMATION,
            "--backup-root",
            self.root / "backups",
        )
        backup = Path(applied["backup_path"])
        manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
        self.assertFalse(backup.is_relative_to(self.board))
        self.assertEqual(len(manifest["files"]), 2)
        for entry in manifest["files"]:
            backed_up = backup / entry["backup_file"]
            self.assertEqual(
                hashlib.sha256(backed_up.read_bytes()).hexdigest(),
                entry["before_sha256"],
            )
        journal = [
            json.loads(line)
            for line in Path(applied["rollback_journal_path"])
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        self.assertEqual(journal[0]["step"], "planned")
        self.assertEqual(journal[-1]["step"], "complete")
        self.assertIn("backed_up", {event["step"] for event in journal})
        self.assertIn("verified", {event["step"] for event in journal})

        rolled_back = self.run_cli("--board", self.board, "--rollback", backup)
        self.assertEqual(rolled_back.returncode, 0, rolled_back.stderr)
        for record, original in originals.items():
            self.assertEqual((record / "meta.json").read_bytes(), original)

        self.run_json(
            "--board",
            self.board,
            "--apply",
            "--confirm",
            CONFIRMATION,
            "--backup-root",
            self.root / "backups",
        )
        externally_changed = b'{"external":"change"}\n'
        (first / "meta.json").write_bytes(externally_changed)
        refused = self.run_cli("--board", self.board, "--rollback", backup)
        self.assertEqual(refused.returncode, 1)
        self.assertIn(
            "refusing to overwrite externally changed metadata", refused.stderr
        )
        self.assertEqual((first / "meta.json").read_bytes(), externally_changed)

    def test_failed_atomic_write_rolls_back_all_candidates(self):
        first = self.add_record("backlog", "1-task-first", self.metadata(1))
        second = self.add_record("backlog", "2-task-second", self.metadata(2))
        originals = {
            first: (first / "meta.json").read_bytes(),
            second: (second / "meta.json").read_bytes(),
        }
        second.chmod(0o500)
        self.addCleanup(second.chmod, 0o700)

        result = self.run_cli(
            "--board",
            self.board,
            "--apply",
            "--confirm",
            CONFIRMATION,
            "--backup-root",
            self.root / "backups",
        )

        self.assertEqual(result.returncode, 1)
        self.assertIn("migration failed and was rolled back", result.stderr)
        for record, original in originals.items():
            self.assertEqual((record / "meta.json").read_bytes(), original)
        self.assertEqual(list(self.board.rglob("*.tmp")), [])

        journals = list((self.root / "backups").rglob("rollback-journal.jsonl"))
        self.assertEqual(len(journals), 1)
        events = [
            json.loads(line)
            for line in journals[0].read_text(encoding="utf-8").splitlines()
        ]
        self.assertIn("rolled_back", {event["step"] for event in events})
        self.assertEqual(events[-1]["result"], "complete")

    def test_script_never_invokes_git(self):
        record = self.add_record("backlog", "1-task-example", self.metadata(1))
        fake_bin = self.root / "fake-bin"
        fake_bin.mkdir()
        git_log = self.root / "git-calls.log"
        fake_git = fake_bin / "git"
        fake_git.write_text(
            '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$GIT_CALL_LOG"\nexit 99\n',
            encoding="utf-8",
        )
        fake_git.chmod(0o755)
        env = os.environ.copy()
        env["PATH"] = str(fake_bin)
        env["GIT_CALL_LOG"] = str(git_log)

        result, report = self.run_json(
            "--board",
            self.board,
            "--apply",
            "--confirm",
            CONFIRMATION,
            "--backup-root",
            self.root / "backups",
            env=env,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(git_log.exists())
        self.assertFalse(report["git_command_invoked"])
        self.assertFalse(report["git_state_inspected"])
        self.assertFalse(report["git_paths_mutated"])
        self.assertEqual(
            json.loads((record / "meta.json").read_text())["Wf"], "code-workflow"
        )

    def test_branches_refs_and_worktree_registrations_are_unchanged(self):
        repository = self.root / "sentinel"
        repository.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", repository], check=True)
        subprocess.run(
            ["git", "-C", repository, "config", "user.email", "test@example.com"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", repository, "config", "user.name", "Test User"], check=True
        )
        (repository / "tracked.txt").write_text("tracked\n", encoding="utf-8")
        subprocess.run(["git", "-C", repository, "add", "tracked.txt"], check=True)
        subprocess.run(
            ["git", "-C", repository, "commit", "-qm", "fixture"], check=True
        )
        subprocess.run(
            ["git", "-C", repository, "branch", "701-PROGRESSING"], check=True
        )
        worktree = self.root / "701-worktree"
        subprocess.run(
            [
                "git",
                "-C",
                repository,
                "worktree",
                "add",
                "-q",
                worktree,
                "701-PROGRESSING",
            ],
            check=True,
        )
        before_refs = subprocess.run(
            ["git", "-C", repository, "show-ref"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        before_worktrees = subprocess.run(
            ["git", "-C", repository, "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        before_status = subprocess.run(
            ["git", "-C", repository, "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

        record = self.add_record("progressing", "701-task-example", self.metadata(701))
        self.run_json("--board", self.board, "--apply", "--confirm", CONFIRMATION)

        after_refs = subprocess.run(
            ["git", "-C", repository, "show-ref"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        after_worktrees = subprocess.run(
            ["git", "-C", repository, "worktree", "list", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        after_status = subprocess.run(
            ["git", "-C", repository, "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout

        self.assertEqual(after_refs, before_refs)
        self.assertEqual(after_worktrees, before_worktrees)
        self.assertEqual(after_status, before_status)
        self.assertEqual(
            json.loads((record / "meta.json").read_text())["Br"], "701-PROGRESSING"
        )

    def test_candidates_are_discovered_in_every_board_state(self):
        for record_id, state in enumerate(BOARD_STATES, start=1):
            self.add_record(
                state, f"{record_id}-task-example", self.metadata(record_id)
            )

        _, report = self.run_json("--board", self.board)

        self.assertEqual(report["counts"]["candidate"], len(BOARD_STATES))
        self.assertEqual(
            {Path(row["path"]).parts[0] for row in report["candidates"]},
            set(BOARD_STATES),
        )


if __name__ == "__main__":
    unittest.main()
