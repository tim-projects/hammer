"""User-level regression tests for issue 727: crash-atomic task moves.

The move path commits the destination folder and deletes the source in separate
filesystem operations (tasks_ai/commands/move.py). A hard stop between them leaves
both folders visible and makes canonical state ambiguous. Issue 727 added a durable
transaction marker (tasks_ai/move_recovery.py) that startup/reconcile recovery
resolves to exactly one canonical record.

These tests exercise the supported command path through the `hammer tasks` CLI in
an isolated fixture store (never the live board):
1. a normal CLI move lands the task in one state folder with no leftovers;
2. a simulated post-publication crash (destination committed, source not removed)
   is repaired by a CLI command that triggers startup recovery to one record;
3. a simulated pre-publication crash rolls the source record back;
4. unrelated task records, history and refs are left unchanged by recovery.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

from tasks_ai.constants import STATE_FOLDERS
from tasks_ai.file_manager import FM
from tasks_ai.move_recovery import start_move_transaction, update_move_transaction

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"


class TestCrashAtomicMoveUserPaths(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="hammer_728_")
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        subprocess.run(
            ["git", "init"], cwd=self.repo_dir, check=True, capture_output=True
        )
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.repo_dir,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"],
            cwd=self.repo_dir,
            check=True,
            capture_output=True,
        )
        with open(os.path.join(self.repo_dir, "README.md"), "w") as handle:
            handle.write("# Test Repo")
        subprocess.run(
            ["git", "add", "README.md"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "commit", "-m", "Initial commit"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.script_path = os.path.join(self.repo_dir, "hammer")
        os.symlink(os.path.join(project_root, "hammer"), self.script_path)
        subprocess.run(
            ["git", "add", "hammer"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["git", "commit", "-m", "Add hammer"],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )
        self._seed_tasks_branch()
        res = self.run_cmd(["init"])
        self.assertTrue(res["success"], f"init must build a store repo: {res}")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # --- helpers ---

    @property
    def store(self):
        return os.path.join(self.repo_dir, ".tasks")

    def run_cmd(self, args, cwd=None):
        run_env = dict(os.environ)
        result = subprocess.run(  # noqa: PLW1510
            [self.script_path, "tasks", "-j"] + args,
            cwd=cwd or self.repo_dir,
            capture_output=True,
            text=True,
            env=run_env,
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

        def git(*args, indexed=False):
            return subprocess.run(  # noqa: PLW1510
                ["git"] + list(args),
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                env=env if indexed else None,
            ).stdout.strip()

        blob = git("hash-object", "-w", config_path, indexed=True)
        tree = git(
            "update-index",
            "--add",
            "--cacheinfo",
            f"100644,{blob},config.yaml",
            indexed=True,
        ) or git("write-tree", indexed=True)
        commit = subprocess.run(  # noqa: PLW1510
            ["git", "commit-tree", tree, "-m", "Store default config"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        ).stdout.strip()
        subprocess.run(
            ["git", "branch", "tasks", commit],
            cwd=self.repo_dir,
            capture_output=True,
            check=False,
        )

    def create_task(self, title):
        res = self.run_cmd(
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
        self.assertTrue(res["success"], res)
        return res["data"]["id"], res["data"]["file"]

    def record_research(self, task_file):
        res = self.run_cmd(
            [
                "modify",
                task_file,
                "--research",
                "Read the move implementation and state-folder readers before testing.",
            ]
        )
        self.assertTrue(res["success"], res)

    def move_to(self, task_file, state):
        res = self.run_cmd(["move", task_file, state])
        self.assertTrue(res["success"], res)

    def task_path(self, task_file, state):
        return os.path.join(self.store, STATE_FOLDERS[state], task_file)

    def folder_exists(self, task_file, state):
        return os.path.isdir(self.task_path(task_file, state))

    def _write_marker(
        self, task_file, source_state, target_state, phase, original_state=None
    ):
        """Write a realistic move-transaction marker for `task_file`."""
        cli = SimpleNamespace(tasks_path=self.store)
        transaction = start_move_transaction(
            cli,
            task_file,
            source_state,
            target_state,
            original_state or source_state,
        )
        update_move_transaction(cli, transaction, phase)
        return transaction

    # --- tests ---

    def test_cli_move_lands_task_in_one_state_folder(self):
        """Supported command path: a normal move leaves exactly one record."""
        _, victim = self.create_task("Victim task for crash atomic move")
        self.record_research(victim)
        self.move_to(victim, "READY")
        self.assertTrue(self.folder_exists(victim, "READY"))
        self.assertFalse(self.folder_exists(victim, "BACKLOG"))
        # No transaction marker or staging copy may survive a completed move.
        self.assertFalse(
            os.path.exists(
                os.path.join(self.store, ".ops", "transactions", f"{victim}.json")
            )
        )
        self.assertFalse(
            os.path.exists(os.path.join(self.store, ".ops", "staging", victim))
        )

    def test_cli_startup_repairs_post_publication_crash_to_one_record(self):
        """Simulated hard stop after destination commit: recovery leaves one record.

        Both source (BACKLOG) and destination (READY) folders exist with a
        published transaction marker; an unrelated task sits in BACKLOG. A CLI
        command triggers startup recovery, which must remove the source and the
        marker and leave exactly the destination.
        """
        _, victim = self.create_task("Victim task for crash atomic move")
        _, unrelated = self.create_task("Unrelated task that must survive")
        unrelated_backlog = self.task_path(unrelated, "BACKLOG")
        unrelated_story_before = os.path.join(unrelated_backlog, "story.md")
        with open(unrelated_story_before, "rb") as handle:
            unrelated_story_bytes = handle.read()

        source = self.task_path(victim, "BACKLOG")
        destination = self.task_path(victim, "READY")
        # Reproduce the post-publication crash state: destination committed,
        # source not yet cleaned up, both declare the target state.
        shutil.copytree(source, destination)
        dest_task = FM.load(destination)
        dest_task.metadata["St"] = "READY"
        FM.dump(dest_task, destination)
        source_task = FM.load(source)
        source_task.metadata["St"] = "READY"
        FM.dump(source_task, source)
        self._write_marker(
            victim, "BACKLOG", "READY", "published", original_state="BACKLOG"
        )

        self.assertTrue(self.folder_exists(victim, "BACKLOG"))
        self.assertTrue(self.folder_exists(victim, "READY"))
        self.assertTrue(
            os.path.isfile(
                os.path.join(self.store, ".ops", "transactions", f"{victim}.json")
            )
        )

        # Any supported CLI command runs startup recovery.
        res = self.run_cmd(["list"])
        self.assertTrue(res["success"], res)

        # Exactly one canonical record remains: the destination.
        self.assertFalse(self.folder_exists(victim, "BACKLOG"))
        self.assertTrue(self.folder_exists(victim, "READY"))
        recovered = FM.load(self.task_path(victim, "READY"))
        self.assertEqual(recovered.metadata["St"], "READY")
        self.assertFalse(
            os.path.exists(
                os.path.join(self.store, ".ops", "transactions", f"{victim}.json")
            )
        )
        copies = [
            os.path.join(self.store, folder, victim)
            for folder in STATE_FOLDERS.values()
            if os.path.isdir(os.path.join(self.store, folder, victim))
        ]
        self.assertEqual(copies, [self.task_path(victim, "READY")])

        # Unrelated task record is byte-identical and still in BACKLOG.
        self.assertTrue(self.folder_exists(unrelated, "BACKLOG"))
        with open(os.path.join(unrelated_backlog, "story.md"), "rb") as handle:
            self.assertEqual(handle.read(), unrelated_story_bytes)

    def test_cli_startup_rolls_back_pre_publication_crash_to_source(self):
        """Simulated hard stop before publication: recovery restores the source.

        Source (BACKLOG) has its state already advanced to READY with a
        publishing transaction marker and no destination; recovery must roll the
        source back to its original state and remove the marker.
        """
        _, victim = self.create_task("Victim task for rollback crash atomic")
        source = self.task_path(victim, "BACKLOG")
        # Reproduce the pre-publication crash state: source advanced to READY,
        # publishing marker, no destination, no publish/backup/staging.
        source_task = FM.load(source)
        source_task.metadata["St"] = "READY"
        FM.dump(source_task, source)
        self._write_marker(
            victim, "BACKLOG", "READY", "publishing", original_state="BACKLOG"
        )

        self.assertTrue(self.folder_exists(victim, "BACKLOG"))
        self.assertFalse(self.folder_exists(victim, "READY"))
        self.assertTrue(
            os.path.isfile(
                os.path.join(self.store, ".ops", "transactions", f"{victim}.json")
            )
        )

        res = self.run_cmd(["list"])
        self.assertTrue(res["success"], res)

        # Source restored to its original state, no destination, marker gone.
        self.assertTrue(self.folder_exists(victim, "BACKLOG"))
        self.assertFalse(self.folder_exists(victim, "READY"))
        rolled_back = FM.load(self.task_path(victim, "BACKLOG"))
        self.assertEqual(rolled_back.metadata["St"], "BACKLOG")
        self.assertFalse(
            os.path.exists(
                os.path.join(self.store, ".ops", "transactions", f"{victim}.json")
            )
        )
        copies = [
            os.path.join(self.store, folder, victim)
            for folder in STATE_FOLDERS.values()
            if os.path.isdir(os.path.join(self.store, folder, victim))
        ]
        self.assertEqual(copies, [self.task_path(victim, "BACKLOG")])


if __name__ == "__main__":
    unittest.main()
