"""User-level regression tests for task 731: safe duplicate state-record repair.

Exercises the supported ``hammer tasks doctor --fix <id>`` path through the
real CLI against an isolated fixture store (never the live board):

1. a proven stale duplicate is reconciled to one canonical record, the stale
   copy is quarantined (byte-identical, committed to git) and unrelated
   records are untouched;
2. ambiguous duplicate state is refused without data loss (fail closed);
3. the guard no longer reports the duplicate after repair, without a manual
   ``hammer guard rebuild``.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from tasks_ai.constants import STATE_FOLDERS
from tasks_ai.utils import derive_task_folder

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
TITLE = "Duplicate State Record Probe"

# Fabricated ids: no supported command creates ambiguous duplicates, so the
# test seeds the records on disk and exercises the CLI repair path.
DUPLICATE_ID = 9701
AMBIGUOUS_ID = 9702
UNRELATED_TITLE = "Unrelated task that must survive repair"


def run_git(args, cwd=None, check=False):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    return result


class DuplicateRepairUserTest(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="hammer_732_")
        self.addCleanup(shutil.rmtree, self.test_dir, ignore_errors=True)
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        run_git(["init"], cwd=self.repo_dir, check=True)
        run_git(
            ["config", "user.email", "test@example.com"], cwd=self.repo_dir, check=True
        )
        run_git(["config", "user.name", "Test User"], cwd=self.repo_dir, check=True)
        with open(os.path.join(self.repo_dir, "README.md"), "w") as handle:
            handle.write("# Test Repo\n")
        run_git(["add", "README.md"], cwd=self.repo_dir, check=True)
        run_git(["commit", "-m", "Initial commit"], cwd=self.repo_dir, check=True)
        self.script_path = os.path.join(self.repo_dir, "hammer")
        os.symlink(os.path.join(PROJECT_ROOT, "hammer"), self.script_path)
        run_git(["add", "hammer"], cwd=self.repo_dir, check=True)
        run_git(["commit", "-m", "Add hammer"], cwd=self.repo_dir, check=True)
        self._seed_tasks_branch()
        res = self.run_cmd(["init"])
        self.assertTrue(res["success"], f"init must build a store repo: {res}")

    @property
    def store(self):
        return os.path.join(self.repo_dir, ".tasks")

    def run_cmd(self, args):
        result = subprocess.run(  # noqa: PLW1510
            [self.script_path, "tasks", "-j"] + args,
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            return {
                "success": False,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode,
            }
        payload["returncode"] = result.returncode
        return payload

    def _seed_tasks_branch(self):
        index = os.path.join(self.test_dir, "seed_index")
        config_path = os.path.join(self.test_dir, "seed_config.yaml")
        with open(config_path, "w") as handle:
            json.dump(
                {
                    "repo": {
                        "lint": "noop",
                        "test": "noop",
                        "type_check": "noop",
                        "format": "noop",
                        "skip_push": True,
                    }
                },
                handle,
            )
        env = dict(os.environ, GIT_INDEX_FILE=index)

        def git(*args):
            return subprocess.run(  # noqa: PLW1510
                ["git"] + list(args),
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                env=env,
            ).stdout.strip()

        blob = git("hash-object", "-w", config_path)
        tree = git(
            "update-index", "--add", "--cacheinfo", f"100644,{blob},config.yaml"
        ) or git("write-tree")
        commit = subprocess.run(  # noqa: PLW1510
            ["git", "commit-tree", tree, "-m", "Store default config"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        ).stdout.strip()
        run_git(["branch", "tasks", commit], cwd=self.repo_dir)

    def create_branch(self, branch):
        run_git(["branch", branch], cwd=self.repo_dir, check=True)

    def write_record(self, state, task_id, title, declared_state):
        """Write a fully consistent task record into a state folder.

        Consistent records are left alone by the per-task inconsistency repair
        so only the duplicate-state phase acts on them.
        """
        folder = derive_task_folder(task_id, "task", title)
        path = os.path.join(self.store, STATE_FOLDERS[state], folder)
        os.makedirs(path, exist_ok=True)
        metadata = {
            "Id": task_id,
            "Ti": title,
            "Ty": "task",
            "Wf": "task-workflow",
            "Wv": 1,
            "Rv": 2,
            "St": declared_state,
            "Br": f"{task_id}-PROGRESSING",
        }
        with open(os.path.join(path, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(metadata, f)
        return path

    def state_listing(self, state):
        state_dir = os.path.join(self.store, STATE_FOLDERS[state])
        if not os.path.isdir(state_dir):
            return []
        return sorted(os.listdir(state_dir))

    def doctor(self, fix=False, task_id=None):
        args = ["doctor"]
        if fix:
            args.append("--fix")
            if task_id is not None:
                args.append(str(task_id))
        return self.run_cmd(args)

    def guard_scan(self):
        result = subprocess.run(  # noqa: PLW1510
            [self.script_path, "guard", "scan", "--json"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            return {
                "success": False,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode,
            }
        payload["returncode"] = result.returncode
        return payload

    def state_duplicate_anomalies(self, anomalies, task_id):
        return [
            finding
            for finding in anomalies
            if finding.get("code") == "GUARD_STATE_DUPLICATE"
            and str(finding.get("task_id")) == str(task_id)
        ]

    def test_deterministic_repair_quarantines_stale_copy(self):
        # Terminal (archived) copy is the reconciled canonical; the progressing
        # residue is crash residue and must be quarantined, not deleted.
        self.create_branch(f"{DUPLICATE_ID}-PROGRESSING")
        progressing = self.write_record(
            "PROGRESSING", DUPLICATE_ID, TITLE, "PROGRESSING"
        )
        archived = self.write_record("ARCHIVED", DUPLICATE_ID, TITLE, "ARCHIVED")
        progressing_name = os.path.basename(progressing)
        archived_name = os.path.basename(archived)
        with open(os.path.join(progressing, "meta.json"), "rb") as f:
            progressing_meta_before = f.read()

        # An unrelated, user-created task must survive the repair untouched.
        create = self.run_cmd(
            [
                "create",
                UNRELATED_TITLE,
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
        self.assertTrue(create["success"], create)
        unrelated_file = create["data"]["file"]
        unrelated_path = os.path.join(
            self.store, STATE_FOLDERS["BACKLOG"], unrelated_file
        )
        with open(os.path.join(unrelated_path, "meta.json"), "rb") as f:
            unrelated_meta_before = f.read()

        # Doctor without --fix reports the duplicate but changes nothing.
        before = self.state_listing("PROGRESSING") + self.state_listing("ARCHIVED")
        result = self.doctor(fix=False)
        self.assertEqual(result["returncode"], 0, result)
        self.assertEqual(
            before,
            self.state_listing("PROGRESSING") + self.state_listing("ARCHIVED"),
        )

        # Doctor --fix quarantines the stale progressing copy, keeps archived.
        result = self.doctor(fix=True, task_id=DUPLICATE_ID)
        self.assertEqual(result["returncode"], 0, result)
        self.assertNotIn(progressing_name, self.state_listing("PROGRESSING"))
        self.assertIn(archived_name, self.state_listing("ARCHIVED"))

        quarantine = os.path.join(
            self.store, "quarantine", "progressing", progressing_name
        )
        self.assertTrue(
            os.path.isdir(quarantine), "stale record preserved in quarantine"
        )
        self.assertTrue(os.path.isfile(os.path.join(quarantine, "meta.json")))
        with open(os.path.join(quarantine, "meta.json"), "rb") as f:
            self.assertEqual(f.read(), progressing_meta_before)

        # Preservation: the quarantined copy is committed to the store's git
        # history under the doctor commit message.
        quarantine_rel = os.path.relpath(quarantine, self.store)
        log = run_git(
            ["log", "--all", "--oneline", "--", quarantine_rel],
            cwd=self.store,
        )
        self.assertEqual(log.returncode, 0, log.stderr)
        self.assertIn(
            f"Doctor: quarantined duplicate state record for task {DUPLICATE_ID}",
            log.stdout,
        )

        # Unrelated record is byte-identical and still in BACKLOG.
        with open(os.path.join(unrelated_path, "meta.json"), "rb") as f:
            self.assertEqual(f.read(), unrelated_meta_before)

        # Guard cache invalidated: the duplicate finding is gone without a
        # manual `hammer guard rebuild`.
        scan = self.guard_scan()
        self.assertEqual(scan["returncode"], 0, scan)
        self.assertEqual(
            [],
            self.state_duplicate_anomalies(scan.get("anomalies", []), DUPLICATE_ID),
            scan,
        )

    def test_ambiguous_duplicate_fails_closed(self):
        # Two state-consistent TESTING copies with tied stage and history
        # evidence and git support: no provable canonical, fail closed.
        self.create_branch(f"{AMBIGUOUS_ID}-PROGRESSING")
        first = self.write_record("TESTING", AMBIGUOUS_ID, TITLE, "TESTING")
        second_dir = os.path.join(
            self.store,
            STATE_FOLDERS["TESTING"],
            f"{derive_task_folder(AMBIGUOUS_ID, 'task', TITLE)}-extra",
        )
        shutil.copytree(first, second_dir)
        stamp = os.path.getmtime(first)
        os.utime(second_dir, (stamp, stamp))

        first_name = os.path.basename(first)
        second_name = os.path.basename(second_dir)

        result = self.doctor(fix=True, task_id=AMBIGUOUS_ID)
        self.assertEqual(result["returncode"], 0, result)
        self.assertIn(first_name, self.state_listing("TESTING"))
        self.assertIn(second_name, self.state_listing("TESTING"))
        self.assertFalse(os.path.isdir(os.path.join(self.store, "quarantine")))

    def test_guard_reports_duplicate_before_repair_and_not_after(self):
        self.create_branch(f"{DUPLICATE_ID + 1}-PROGRESSING")
        self.write_record("PROGRESSING", DUPLICATE_ID + 1, TITLE, "PROGRESSING")
        self.write_record("ARCHIVED", DUPLICATE_ID + 1, TITLE, "ARCHIVED")
        tid = DUPLICATE_ID + 1

        before = self.guard_scan()
        self.assertEqual(before["returncode"], 0, before)
        self.assertTrue(
            self.state_duplicate_anomalies(before.get("anomalies", []), tid), before
        )

        result = self.doctor(fix=True, task_id=tid)
        self.assertEqual(result["returncode"], 0, result)

        # A fresh guard scan process, with no manual rebuild/refresh, must no
        # longer report the duplicate.
        after = self.guard_scan()
        self.assertEqual(after["returncode"], 0, after)
        self.assertEqual(
            [],
            self.state_duplicate_anomalies(after.get("anomalies", []), tid),
            after,
        )


if __name__ == "__main__":
    unittest.main()
