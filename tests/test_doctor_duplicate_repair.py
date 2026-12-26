"""Regression tests for task 731: safe duplicate state-record repair.

Covers deterministic repair (canonical preserved, stale quarantined),
ambiguity refusal (fail closed, nothing rewritten), and preservation
(stale record retained in quarantine and git history).
"""

import json
import os
import re
import shutil
import subprocess

from tests.hammer_test_base import HammerTestBase, dev_repo_path

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
TITLE = "Duplicate State Record Probe"
BASE_ID = 9100


class DoctorDuplicateRepairTest(HammerTestBase):
    def _write_record(self, state, task_id, title, declared_state):
        """Write a fully consistent task record into a state folder.

        Consistent records are left alone by the per-task inconsistency repair
        so only the duplicate-state phase acts on them.
        """
        folder = f"{task_id}-task-{self._slug(title)}"
        path = os.path.join(self.dev_tasks_dir, state, folder)
        os.makedirs(path, exist_ok=True)
        metadata = {
            "Id": task_id,
            "Ti": title,
            "Ty": "task",
            "Wf": "generic-task-workflow",
            "Wv": 1,
            "Rv": 2,
            "St": declared_state,
            "Br": f"{task_id}-PROGRESSING",
        }
        with open(os.path.join(path, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(metadata, f)
        return path

    @staticmethod
    def _slug(title):
        return re.sub(r"[^a-zA-Z0-9]+", "-", title.lower()).strip("-")[:30] or "task"

    def _state_listing(self, state):
        state_dir = os.path.join(self.dev_tasks_dir, state)
        if not os.path.isdir(state_dir):
            return []
        return sorted(os.listdir(state_dir))

    def _create_branch(self, branch):
        subprocess.run(
            ["git", "branch", branch],
            cwd=dev_repo_path(self.dev_tasks_dir),
            capture_output=True,
            check=True,
        )

    def _doctor(self, fix=False, task_id=None):
        args = ["doctor"]
        if fix is not False:
            args.append("--fix")
            if task_id is not None:
                args.append(str(task_id))
        return self.run_tasks(args)

    def _guard_scan(self):
        return subprocess.run(
            [
                "python3",
                os.path.join(self.repo_path, "hammer"),
                "guard",
                "scan",
                "--dev",
            ],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
            check=False,
        )

    def _duplicate_found(self, result, task_id):
        return str(task_id) in (result.stdout + result.stderr)

    def test_deterministic_repair_quarantines_stale_copy(self):
        progressing = self._write_record("progressing", BASE_ID, TITLE, "PROGRESSING")
        archived = self._write_record("archived", BASE_ID, TITLE, "ARCHIVED")
        progressing_name = os.path.basename(progressing)
        archived_name = os.path.basename(archived)
        with open(os.path.join(progressing, "meta.json"), encoding="utf-8") as f:
            original_meta = f.read()

        # Doctor without --fix reports the duplicate but changes nothing.
        before = self._state_listing("progressing") + self._state_listing("archived")
        result = self._doctor(fix=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self._duplicate_found(result, BASE_ID))
        self.assertEqual(
            before,
            self._state_listing("progressing") + self._state_listing("archived"),
        )

        # Doctor --fix quarantines the stale progressing copy, keeps archived.
        result = self._doctor(fix=True, task_id=BASE_ID)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(progressing_name, self._state_listing("progressing"))
        self.assertIn(archived_name, self._state_listing("archived"))
        quarantine = os.path.join(
            self.dev_tasks_dir, "quarantine", "progressing", progressing_name
        )
        self.assertTrue(
            os.path.isdir(quarantine), "stale record preserved in quarantine"
        )
        self.assertTrue(os.path.isfile(os.path.join(quarantine, "meta.json")))

        # Guard cache invalidated: the duplicate finding is gone without a
        # manual `hammer guard rebuild`.
        result = self._guard_scan()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self._duplicate_found(result, BASE_ID), result.stdout)

        # Preservation: the stale record content survives in quarantine and is
        # committed to the store's git history.
        quarantine_meta = os.path.join(quarantine, "meta.json")
        self.assertTrue(os.path.isfile(quarantine_meta))
        with open(quarantine_meta, encoding="utf-8") as f:
            self.assertEqual(f.read(), original_meta)
        quarantine_rel = os.path.relpath(quarantine, self.dev_tasks_dir)
        log = subprocess.run(
            ["git", "log", "--all", "--oneline", "--", quarantine_rel],
            cwd=self.dev_tasks_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(log.returncode, 0, log.stderr)
        self.assertIn(
            f"Doctor: quarantined duplicate state record for task {BASE_ID}",
            log.stdout,
        )

    def test_ambiguous_duplicate_fails_closed(self):
        # Two state-consistent TESTING copies with tied stage/history evidence
        # and git support: no provable canonical, so fail closed.
        self._create_branch(f"{BASE_ID + 1}-PROGRESSING")
        first = self._write_record("testing", BASE_ID + 1, TITLE, "TESTING")
        second_dir = os.path.join(
            self.dev_tasks_dir,
            "testing",
            f"{BASE_ID + 1}-task-{self._slug(TITLE)}-extra",
        )
        shutil.copytree(first, second_dir)
        stamp = os.path.getmtime(first)
        os.utime(second_dir, (stamp, stamp))

        first_name = os.path.basename(first)
        second_name = os.path.basename(second_dir)

        result = self._doctor(fix=True, task_id=BASE_ID + 1)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(first_name, self._state_listing("testing"))
        self.assertIn(second_name, self._state_listing("testing"))
        self.assertFalse(os.path.isdir(os.path.join(self.dev_tasks_dir, "quarantine")))

    def test_guard_reports_duplicate_before_repair(self):
        self._write_record("testing", BASE_ID + 2, TITLE, "TESTING")
        self._write_record("archived", BASE_ID + 2, TITLE, "ARCHIVED")

        result = self._guard_scan()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self._duplicate_found(result, BASE_ID + 2), result.stdout)
