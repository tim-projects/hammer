import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from tasks_ai.cli import TasksCLI
from tasks_ai.constants import STATE_FOLDERS
from tasks_ai.file_manager import FM


class TestMoveStateConsistency(unittest.TestCase):
    def setUp(self):
        sys._called_from_test = True  # type: ignore[attr-defined]
        self.test_dir = tempfile.mkdtemp(prefix="hammer_move_state_")
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        subprocess.run(["git", "init"], cwd=self.repo_dir, check=True)
        subprocess.run(  # noqa: PLW1510
            ["git", "config", "user.email", "test@example.com"], cwd=self.repo_dir
        )
        subprocess.run(  # noqa: PLW1510
            ["git", "config", "user.name", "Test User"], cwd=self.repo_dir
        )
        self.old_cwd = os.getcwd()
        os.chdir(self.repo_dir)
        self.cli = TasksCLI()
        self.cli.init()
        self.cli.create(
            "Move state consistency task",
            story="A user needs one visible copy of a task during a move.",
            tech="The destination state is recorded in task metadata.",
            criteria="Readers see one task while the move is in progress.",
            plan="1. Move the task\n2. Verify its state",
        )
        self.task_id = "1"
        self.cli.modify(
            self.task_id,
            research="Read the move implementation and state-folder readers before testing.",
        )
        self.task_path, self.state = self.cli.find_task(self.task_id)
        self.task = FM.load(self.task_path)

    def tearDown(self):
        os.chdir(self.old_cwd)
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def _write_state(self, path, state):
        task = FM.load(path)
        task.metadata["St"] = state
        FM.dump(task, path)

    def test_duplicate_readers_prefer_matching_metadata_state(self):
        source = self.task_path
        destination = os.path.join(
            self.cli.tasks_path, STATE_FOLDERS["READY"], os.path.basename(source)
        )
        shutil.copytree(source, destination)
        self._write_state(destination, "READY")
        self._write_state(source, "READY")

        path, state = self.cli.find_task(self.task_id)
        self.assertEqual(path, destination)
        self.assertEqual(state, "READY")

        self.cli.as_json = True
        self.cli.finish = lambda data=None: setattr(self.cli, "listed", data)
        from tasks_ai.commands import list as list_command

        list_command.run(self.cli)
        rows = [row for state_rows in self.cli.listed.values() for row in state_rows]
        matching = [row for row in rows if row["id"] == 1]
        self.assertEqual(len(matching), 1)

    def test_guard_ignores_consistent_duplicate_state(self):
        source = self.task_path
        destination = os.path.join(
            self.cli.tasks_path, STATE_FOLDERS["READY"], os.path.basename(source)
        )
        shutil.copytree(source, destination)
        self._write_state(destination, "READY")
        self._write_state(source, "READY")

        from tasks_ai.guard_engine import GuardEngine

        engine = GuardEngine(
            repo_root=self.repo_dir,
            tasks_path=self.cli.tasks_path,
            cwd=self.repo_dir,
        )
        findings = engine.scan()
        self.assertNotIn(
            "GUARD_STATE_DUPLICATE", {finding["code"] for finding in findings}
        )

    def _relocate_task(self, state):
        destination = os.path.join(
            self.cli.tasks_path, STATE_FOLDERS[state], os.path.basename(self.task_path)
        )
        shutil.move(self.task_path, destination)
        task = FM.load(destination)
        task.metadata["St"] = state
        FM.dump(task, destination)
        self.task_path = destination

    def test_move_to_blocked_is_discoverable(self):
        from tasks_ai.commands.move import move_logic

        self._relocate_task("TESTING")
        with (
            patch.object(self.cli.hook_registry, "run_exit_hooks"),
            patch.object(self.cli, "_validate_pipeline_gate"),
            patch.object(self.cli, "_git_merge_transition"),
        ):
            self.assertTrue(move_logic(self.cli, self.task_id, "BLOCKED"))

        path, state = self.cli.find_task(self.task_id)
        self.assertEqual(state, "BLOCKED")
        self.assertEqual(
            os.path.basename(os.path.dirname(path)), STATE_FOLDERS["BLOCKED"]
        )

    def test_failed_move_to_blocked_restores_source_record(self):
        from tasks_ai.commands.move import move_logic

        self._relocate_task("TESTING")
        with (
            patch.object(self.cli.hook_registry, "run_exit_hooks"),
            patch.object(self.cli, "_validate_pipeline_gate"),
            patch.object(self.cli, "_git_merge_transition"),
            patch.object(
                self.cli.hook_registry,
                "run_enter_hooks",
                side_effect=RuntimeError("enter hook failed"),
            ),
            self.assertRaises(RuntimeError),
        ):
            move_logic(self.cli, self.task_id, "BLOCKED")

        self.assertTrue(os.path.isdir(self.task_path))
        task = FM.load(self.task_path)
        self.assertEqual(task.metadata["St"], "TESTING")
        self.assertFalse(
            os.path.exists(
                os.path.join(
                    self.cli.tasks_path,
                    STATE_FOLDERS["BLOCKED"],
                    os.path.basename(self.task_path),
                )
            )
        )

    def _state_copies(self, task_name):
        return [
            os.path.join(self.cli.tasks_path, folder, task_name)
            for folder in STATE_FOLDERS.values()
            if os.path.isdir(os.path.join(self.cli.tasks_path, folder, task_name))
        ]

    def _run_move_in_crashing_child(self, target_state, crash_point):
        from tasks_ai.commands.move import move_logic

        child_pid = os.fork()
        if child_pid == 0:
            try:
                with (
                    patch.object(self.cli.hook_registry, "run_exit_hooks"),
                    patch.object(self.cli, "_validate_pipeline_gate"),
                    patch.object(self.cli, "_git_merge_transition"),
                ):
                    if crash_point == "before_publish":
                        real_rename = os.rename
                        destination = os.path.join(
                            self.cli.tasks_path,
                            STATE_FOLDERS[target_state],
                            os.path.basename(self.task_path),
                        )

                        def crash_before_publish(source, target):
                            if target == destination:
                                os._exit(91)
                            return real_rename(source, target)

                        with patch(
                            "tasks_ai.commands.move.os.rename",
                            side_effect=crash_before_publish,
                        ):
                            move_logic(self.cli, self.task_id, target_state)
                    else:
                        source = self.task_path
                        real_rmtree = shutil.rmtree

                        def crash_after_publish(path, *args, **kwargs):
                            if path == source:
                                os._exit(92)
                            return real_rmtree(path, *args, **kwargs)

                        with patch(
                            "tasks_ai.commands.move.shutil.rmtree",
                            side_effect=crash_after_publish,
                        ):
                            move_logic(self.cli, self.task_id, target_state)
            except Exception:  # noqa: BLE001
                os._exit(93)
            os._exit(94)

        _, status = os.waitpid(child_pid, 0)
        expected_code = 91 if crash_point == "before_publish" else 92
        self.assertEqual(os.waitstatus_to_exitcode(status), expected_code)

    def test_interrupted_move_after_publication_recovers_to_one_canonical_folder(self):
        self._run_move_in_crashing_child("READY", "after_publish")
        source = self.task_path
        destination = os.path.join(
            self.cli.tasks_path, STATE_FOLDERS["READY"], os.path.basename(source)
        )
        marker = os.path.join(
            self.cli.tasks_path,
            ".ops",
            "transactions",
            f"{os.path.basename(source)}.json",
        )
        self.assertTrue(os.path.isdir(source))
        self.assertTrue(os.path.isdir(destination))
        self.assertTrue(os.path.isfile(marker))

        from tasks_ai.cli import TasksCLI

        TasksCLI(command="list")

        self.assertFalse(os.path.exists(source))
        self.assertTrue(os.path.isdir(destination))
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(
            self._state_copies(os.path.basename(source)),
            [destination],
        )
        task = FM.load(destination)
        self.assertEqual(task.metadata["St"], "READY")
        self.assertEqual(task.parts["story"], self.task.parts["story"])

    def test_interrupted_move_before_publication_rolls_back_to_source(self):
        self._run_move_in_crashing_child("READY", "before_publish")
        source = self.task_path
        destination = os.path.join(
            self.cli.tasks_path, STATE_FOLDERS["READY"], os.path.basename(source)
        )
        marker = os.path.join(
            self.cli.tasks_path,
            ".ops",
            "transactions",
            f"{os.path.basename(source)}.json",
        )
        self.assertTrue(os.path.isdir(source))
        self.assertFalse(os.path.exists(destination))
        self.assertTrue(os.path.isfile(marker))

        from tasks_ai.cli import TasksCLI

        TasksCLI(command="list")

        self.assertTrue(os.path.isdir(source))
        self.assertFalse(os.path.exists(destination))
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(
            self._state_copies(os.path.basename(source)),
            [source],
        )
        task = FM.load(source)
        self.assertEqual(task.metadata.get("St"), self.task.metadata.get("St"))
        self.assertEqual(task.parts["story"], self.task.parts["story"])

    def test_locked_move_blocks_list_until_destination_is_complete(self):
        source = self.task_path
        destination = os.path.join(
            self.cli.tasks_path, STATE_FOLDERS["READY"], os.path.basename(source)
        )
        move_started = threading.Event()
        release_move = threading.Event()
        original_rmtree = shutil.rmtree

        def slow_rmtree(path, *args, **kwargs):
            if path == source:
                move_started.set()
                release_move.wait(5)
            return original_rmtree(path, *args, **kwargs)

        def move_task():
            self.cli.move(self.task_id, "READY")

        with patch("tasks_ai.commands.move.shutil.rmtree", side_effect=slow_rmtree):
            mover = threading.Thread(target=move_task)
            mover.start()
            self.assertTrue(move_started.wait(5))

            self.cli.as_json = True
            self.cli.finish = lambda data=None: setattr(self.cli, "listed", data)
            from tasks_ai.commands import list as list_command

            list_command.run(self.cli)
            rows = [
                row for state_rows in self.cli.listed.values() for row in state_rows
            ]
            matching = [row for row in rows if row["id"] == 1]
            self.assertEqual(len(matching), 1)
            self.assertEqual(matching[0]["state"], "READY")

            release_move.set()
            mover.join(5)
            self.assertFalse(mover.is_alive())
            self.assertTrue(os.path.isdir(destination))
            self.assertFalse(os.path.exists(source))


if __name__ == "__main__":
    unittest.main()
