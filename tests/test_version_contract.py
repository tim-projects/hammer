"""User tests for task 524: the vNext store and record version contract.

Black-box: the public CLI against a fresh store, a store with a missing or
older version, and task records with a missing or older record version.
Files, refs and task state are snapshotted before every rejected command so a
rejection is proven fail-closed and mutation-free.
"""

import hashlib
import json
import os
import subprocess
import sys
import unittest

import yaml

from tasks_ai.version import APP_VERSION, RECORD_VERSION, STORE_VERSION
from tests.hammer_test_base import HammerTestBase, ensure_dev_repo

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria content to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
BASE_ID = 9600


class VersionContractTest(HammerTestBase):
    def setUp(self):
        super().setUp()
        # Pin the dev repo once: ensure_dev_repo re-clones a missing directory,
        # and a sweep by an unrelated file would change refs mid-snapshot.
        self.dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        self.seed_task_id_floor(BASE_ID - 1)

    # --- harness ---

    @property
    def store_config_path(self):
        return os.path.join(self.dev_tasks_dir, "config.yaml")

    def store_config(self):
        with open(self.store_config_path) as handle:
            return yaml.safe_load(handle)

    def write_store_config(self, config):
        with open(self.store_config_path, "w") as handle:
            yaml.safe_dump(config, handle)

    def run_json(self, args):
        """Run a command through the public CLI and parse its JSON report."""
        res = self.run_tasks(args)
        try:
            return json.loads(res.stdout)
        except json.JSONDecodeError:
            self.fail(f"no JSON report for {' '.join(args)}:\n{res.stdout}{res.stderr}")

    def create_task(self, title="Version contract smoke task title"):
        res = self.run_json(
            [
                "create",
                title,
                "--story",
                STORY,
                "--tech",
                TECH,
                "--criteria",
                CRITERIA,
                "--plan",
                PLAN,
            ]
        )
        self.assertTrue(
            res["success"], f"create must succeed on a current store: {res}"
        )
        return res["data"]["file"]

    def record_metadata(self, state, record):
        with open(
            os.path.join(self.dev_tasks_dir, state, record, "meta.json")
        ) as handle:
            return json.load(handle)

    def write_record_metadata(self, state, record, metadata):
        with open(
            os.path.join(self.dev_tasks_dir, state, record, "meta.json"), "w"
        ) as handle:
            json.dump(metadata, handle, indent=2)

    def snapshot(self):
        """Everything a rejected command must leave untouched."""

        def digests(root):
            found = {}
            for base, dirs, names in os.walk(root):
                dirs[:] = [d for d in dirs if d != ".git"]
                for name in names:
                    path = os.path.join(base, name)
                    with open(path, "rb") as handle:
                        found[os.path.relpath(path, root)] = hashlib.sha256(
                            handle.read()
                        ).hexdigest()
            return found

        return {
            "store_files": digests(self.dev_tasks_dir),
            "store_head": self.store_git("rev-parse", "HEAD").stdout.strip(),
            "store_status": self.store_git("status", "--porcelain").stdout,
            "repo_refs": self.git_refs(self.repo_path),
            "dev_repo_refs": self.git_refs(self.dev_repo),
        }

    def store_git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.dev_tasks_dir,
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def git_refs(cwd):
        return subprocess.run(
            ["git", "for-each-ref", "--format=%(refname) %(objectname)"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        ).stdout

    # --- fresh store ---

    def test_fresh_store_records_the_current_version_and_operates(self):
        config = self.store_config()
        self.assertEqual(
            config.get("store_version"),
            STORE_VERSION,
            f"a freshly initialized store must speak version {STORE_VERSION}",
        )

        record = self.create_task()
        metadata = self.record_metadata("backlog", record)
        self.assertEqual(
            metadata.get("Rv"),
            RECORD_VERSION,
            f"a fresh task record must carry record version {RECORD_VERSION}",
        )

        moved = self.run_json(["move", record, "READY"])
        self.assertTrue(
            moved["success"], f"current-version store must operate: {moved}"
        )

    # --- store version rejection ---

    def test_missing_store_version_is_rejected_without_mutating(self):
        config = self.store_config()
        config.pop("store_version")
        self.write_store_config(config)

        before = self.snapshot()
        payload = self.run_json(["create", "Rejected store version missing title"])
        after = self.snapshot()

        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "STORE_VERSION_UNSUPPORTED")
        self.assertIn("store_version", payload.get("hint", ""), "actionable hint")
        self.assertIn("missing", payload["error"], "a missing version names itself")
        self.assertEqual(before, after, "a rejected command mutates nothing")

    def test_older_store_version_is_rejected_without_mutating(self):
        config = self.store_config()
        config["store_version"] = 0
        self.write_store_config(config)

        before = self.snapshot()
        payload = self.run_json(["create", "Rejected store version older title"])
        after = self.snapshot()

        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "STORE_VERSION_UNSUPPORTED")
        self.assertIn("0", payload["error"], "the offending version is reported")
        self.assertEqual(before, after, "a rejected command mutates nothing")

    def test_store_rejection_leaves_the_manual_migration_to_the_operator(self):
        config = self.store_config()
        config["store_version"] = 0
        self.write_store_config(config)

        rejected = self.run_json(["create", "Rejected no migration path title"])
        self.assertFalse(rejected["success"], rejected)

        # Nothing rewrote the store: the version is still the operator's old one.
        self.assertEqual(self.store_config()["store_version"], 0)

        self.assertTrue(
            self.run_json(["config", "set", "store_version", str(STORE_VERSION)])[
                "success"
            ],
            "the documented manual repair must work",
        )
        created = self.run_json(
            [
                "create",
                "Manual migration accepted task title",
                "--story",
                STORY,
                "--tech",
                TECH,
                "--criteria",
                CRITERIA,
                "--plan",
                PLAN,
            ]
        )
        self.assertTrue(
            created["success"], f"store operates after migration: {created}"
        )

    # --- record version rejection ---

    def test_missing_record_version_is_rejected_without_mutating(self):
        record = self.create_task()
        metadata = self.record_metadata("backlog", record)
        metadata.pop("Rv")
        self.write_record_metadata("backlog", record, metadata)

        before = self.snapshot()
        payload = self.run_json(["move", record, "PROGRESSING"])
        after = self.snapshot()

        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "RECORD_VERSION_UNSUPPORTED")
        self.assertIn("Rv", payload.get("hint", ""), "actionable hint")
        self.assertIn("missing", payload["error"], "a missing version names itself")
        self.assertEqual(before, after, "a rejected command mutates nothing")
        self.assertEqual(
            self.record_metadata("backlog", record).get("Rv"),
            None,
            "no automatic migration may stamp the record",
        )

    def test_legacy_md5_record_is_rejected_without_mutating(self):
        record = self.create_task()
        metadata = self.record_metadata("backlog", record)
        metadata["Rv"] = RECORD_VERSION - 1
        metadata["ApMd5"] = {"example.patch": "0" * 32}
        self.write_record_metadata("backlog", record, metadata)

        before = self.snapshot()
        payload = self.run_json(["move", record, "PROGRESSING"])
        after = self.snapshot()

        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "RECORD_VERSION_UNSUPPORTED")
        self.assertEqual(before, after, "a rejected legacy record mutates nothing")

    def test_older_record_version_is_rejected_without_mutating(self):
        record = self.create_task()
        metadata = self.record_metadata("backlog", record)
        metadata["Rv"] = 0
        self.write_record_metadata("backlog", record, metadata)

        before = self.snapshot()
        payload = self.run_json(["move", record, "PROGRESSING"])
        after = self.snapshot()

        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], "RECORD_VERSION_UNSUPPORTED")
        self.assertIn("0", payload["error"], "the offending version is reported")
        self.assertEqual(before, after, "a rejected command mutates nothing")

    def test_current_record_version_operates_after_manual_repair(self):
        record = self.create_task()
        metadata = self.record_metadata("backlog", record)
        metadata.pop("Rv")
        self.write_record_metadata("backlog", record, metadata)

        rejected = self.run_json(["move", record, "PROGRESSING"])
        self.assertFalse(rejected["success"], rejected)

        metadata["Rv"] = RECORD_VERSION
        self.write_record_metadata("backlog", record, metadata)
        readied = self.run_json(["move", record, "READY"])
        self.assertTrue(
            readied["success"], f"a current-version record must operate: {readied}"
        )
        moved = self.run_json(["move", record, "PROGRESSING"])
        self.assertTrue(
            moved["success"], f"a current-version record must operate: {moved}"
        )

    # --- CLI version reporting ---

    def test_tasks_version_reports_the_shared_release_version(self):
        res = subprocess.run(
            [sys.executable, os.path.join(self.repo_path, "tasks.py"), "--version"],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), f"tasks version {APP_VERSION}")


if __name__ == "__main__":
    unittest.main()
