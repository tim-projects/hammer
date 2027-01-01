"""User tests for task 524: the vNext store and record version contract.

These drive the public CLI the way a user does, against the documented
contract: a fresh store records the current version and works; a missing or
older store version or record version is refused with one actionable error and
changes nothing on disk; the documented manual migration restores service; and
the CLI reports the release version from the shared source of truth.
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
BASE_ID = 9700

CREATE_ARGS = [
    "create",
    "Version contract user acceptance title",
    "--story",
    STORY,
    "--tech",
    TECH,
    "--criteria",
    CRITERIA,
    "--plan",
    PLAN,
]


class VersionContractUserTest(HammerTestBase):
    """The operator-visible face of the version contract."""

    def setUp(self):
        super().setUp()
        self.dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        self.seed_task_id_floor(BASE_ID - 1)

    # --- harness ---

    @property
    def store_config_path(self):
        return os.path.join(self.dev_tasks_dir, "config.yaml")

    def store_config(self):
        with open(self.store_config_path) as handle:
            return yaml.safe_load(handle)

    def set_store_version(self, value):
        config = self.store_config()
        if value is None:
            config.pop("store_version", None)
        else:
            config["store_version"] = value
        with open(self.store_config_path, "w") as handle:
            yaml.safe_dump(config, handle)

    def create_task(self):
        payload = self.run_json(CREATE_ARGS)
        self.assertTrue(
            payload["success"], f"a current store must accept create: {payload}"
        )
        return payload["data"]["file"]

    def run_json(self, args):
        result = self.run_tasks(args)
        payload = self._parse(result)
        self.assertIsNotNone(
            payload, f"no JSON report for {' '.join(args)}: {result.stdout}"
        )
        return payload

    @staticmethod
    def _parse(result):
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            return None

    def record(self, state, folder):
        with open(
            os.path.join(self.dev_tasks_dir, state, folder, "meta.json")
        ) as handle:
            return json.load(handle)

    def set_record_version(self, state, folder, value):
        path = os.path.join(self.dev_tasks_dir, state, folder, "meta.json")
        with open(path) as handle:
            meta = json.load(handle)
        if value is None:
            meta.pop("Rv", None)
        else:
            meta["Rv"] = value
        with open(path, "w") as handle:
            json.dump(meta, handle, indent=2)

    def store_git(self, *args):
        return subprocess.run(
            ["git", *args],
            cwd=self.dev_tasks_dir,
            capture_output=True,
            text=True,
            check=False,
        )

    def snapshot(self):
        """Everything a refused command must leave untouched."""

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

    @staticmethod
    def git_refs(cwd):
        return subprocess.run(
            ["git", "for-each-ref", "--format=%(refname) %(objectname)"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        ).stdout

    def assert_refused(self, payload, code, found_word):
        self.assertFalse(payload["success"], payload)
        self.assertEqual(payload["error_code"], code)
        self.assertIn(found_word, payload["error"])
        hint = payload.get("hint", "")
        for part in ("WHAT:", "WHY:", "HOW:", "CONSEQUENCE:"):
            self.assertIn(part, hint, f"the hint must stay actionable: {hint}")

    # --- the documented contract ---

    def test_fresh_store_records_the_current_version_and_works(self):
        self.assertEqual(self.store_config().get("store_version"), STORE_VERSION)
        folder = self.create_task()
        self.assertEqual(self.record("backlog", folder).get("Rv"), RECORD_VERSION)
        payload = self.run_json(["move", folder, "READY"])
        self.assertTrue(payload["success"], f"a current store must work: {payload}")

    def test_missing_store_version_is_refused_without_mutating(self):
        self.set_store_version(None)
        before = self.snapshot()
        payload = self.run_json(CREATE_ARGS)
        after = self.snapshot()
        self.assert_refused(payload, "STORE_VERSION_UNSUPPORTED", "missing")
        self.assertEqual(before, after, "a refused command mutates nothing")
        self.assertNotIn(
            "store_version", self.store_config(), "nothing re-stamped the store"
        )

    def test_older_store_version_is_refused_without_mutating(self):
        self.set_store_version(STORE_VERSION - 1)
        before = self.snapshot()
        payload = self.run_json(CREATE_ARGS)
        after = self.snapshot()
        self.assert_refused(
            payload, "STORE_VERSION_UNSUPPORTED", str(STORE_VERSION - 1)
        )
        self.assertEqual(before, after, "a refused command mutates nothing")

    def test_missing_record_version_is_refused_without_mutating(self):
        folder = self.create_task()
        self.set_record_version("backlog", folder, None)
        before = self.snapshot()
        payload = self.run_json(["move", folder, "PROGRESSING"])
        after = self.snapshot()
        self.assert_refused(payload, "RECORD_VERSION_UNSUPPORTED", "missing")
        self.assertEqual(before, after, "a refused command mutates nothing")
        self.assertIsNone(
            self.record("backlog", folder).get("Rv"),
            "no automatic migration may stamp the record",
        )

    def test_older_record_version_is_refused_without_mutating(self):
        folder = self.create_task()
        self.set_record_version("backlog", folder, RECORD_VERSION - 1)
        before = self.snapshot()
        payload = self.run_json(["move", folder, "PROGRESSING"])
        after = self.snapshot()
        self.assert_refused(
            payload, "RECORD_VERSION_UNSUPPORTED", str(RECORD_VERSION - 1)
        )
        self.assertEqual(before, after, "a refused command mutates nothing")

    def test_legacy_md5_only_record_is_refused_without_mutating(self):
        folder = self.create_task()
        path = os.path.join(self.dev_tasks_dir, "backlog", folder, "meta.json")
        with open(path) as handle:
            metadata = json.load(handle)
        metadata["Rv"] = RECORD_VERSION - 1
        metadata["ApMd5"] = {"example.patch": "0" * 32}
        metadata.pop("ApSha256", None)
        with open(path, "w") as handle:
            json.dump(metadata, handle, indent=2)

        before = self.snapshot()
        payload = self.run_json(["move", folder, "PROGRESSING"])
        after = self.snapshot()
        self.assert_refused(
            payload, "RECORD_VERSION_UNSUPPORTED", str(RECORD_VERSION - 1)
        )
        self.assertEqual(before, after, "a refused legacy record mutates nothing")

    def test_the_documented_manual_migration_restores_service(self):
        folder = self.create_task()
        self.set_store_version(None)
        self.set_record_version("backlog", folder, None)

        refused_store = self.run_json(["move", folder, "READY"])
        self.assert_refused(refused_store, "STORE_VERSION_UNSUPPORTED", "missing")

        # The store path the hint documents.
        stamped = self.run_json(["config", "set", "store_version", str(STORE_VERSION)])
        self.assertTrue(stamped["success"], stamped)

        # Still refused: the record itself is the remaining old-format part.
        refused_record = self.run_json(["move", folder, "READY"])
        self.assert_refused(refused_record, "RECORD_VERSION_UNSUPPORTED", "missing")

        # The record path the hint documents.
        self.set_record_version("backlog", folder, RECORD_VERSION)
        payload = self.run_json(["move", folder, "READY"])
        self.assertTrue(payload["success"], f"manual migration must work: {payload}")

    def test_every_mutating_command_is_refused_on_an_old_record(self):
        folder = self.create_task()
        self.set_record_version("backlog", folder, None)
        commands = [
            ["move", folder, "PROGRESSING"],
            ["modify", folder, "--priority", "3"],
            ["checkpoint", folder],
            ["link", folder, folder],
        ]
        for command in commands:
            self.assert_refused(
                self.run_json(command), "RECORD_VERSION_UNSUPPORTED", "missing"
            )
        self.assertIsNone(self.record("backlog", folder).get("Rv"))

    def test_version_reports_the_release_from_the_shared_source(self):
        result = subprocess.run(
            [sys.executable, os.path.join(self.repo_path, "tasks.py"), "--version"],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), f"tasks version {APP_VERSION}")


if __name__ == "__main__":
    unittest.main()
