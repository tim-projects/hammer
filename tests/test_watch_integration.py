import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tasks_ai.commands.move import move_logic
from tasks_ai.watch import (
    WATCH_STATUS,
    hammer_agent_available,
    notify_task_transition,
    publish_task_status,
)


class FakeContext:
    def __init__(self, main_repo_root):
        self.main_repo_root = main_repo_root


class FakeCLI:
    def __init__(self, repo_root):
        self.context = FakeContext(repo_root)


class FakeTask:
    def __init__(self):
        self.metadata = {"Id": 42}


class TestWatchIntegration(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="hammer_watch_")
        self.runtime = tempfile.mkdtemp(prefix="hammer_watch_runtime_")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.runtime, ignore_errors=True)

    def test_hammer_agent_absence_is_supported(self):
        with patch("tasks_ai.watch.shutil.which", return_value=None):
            self.assertFalse(hammer_agent_available())
            cli = FakeCLI(self.repo)
            notify_task_transition(cli, FakeTask(), "READY", "PROGRESSING")
        self.assertEqual([], os.listdir(self.runtime))

    def test_each_lifecycle_state_has_a_distinct_watch_status(self):
        self.assertEqual(len(WATCH_STATUS), len(set(WATCH_STATUS.values())))

    def test_snapshot_matches_watch_contract_for_every_lifecycle_state(self):
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.runtime}):
            for state in WATCH_STATUS:
                path = publish_task_status(self.repo, 42, state, now=1234)
                self.assertIsNotNone(path)
                payload = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(1, payload["schema_version"])
                self.assertEqual(42, payload["task_id"])
                self.assertEqual(WATCH_STATUS[state], payload["status"])
                self.assertEqual(state, payload["details"])
                self.assertEqual(1234, payload["updated_at"])
                self.assertEqual(
                    {
                        "details",
                        "duration_ms",
                        "pid",
                        "schema_version",
                        "status",
                        "task_id",
                        "updated_at",
                    },
                    set(payload),
                )

    def test_task_id_zero_is_owned_by_the_pm_agent(self):
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.runtime}):
            self.assertIsNone(publish_task_status(self.repo, 0, "PROGRESSING"))

    def test_missing_runtime_directory_is_supported(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(publish_task_status(self.repo, 42, "PROGRESSING"))

    def test_canonical_root_is_used_for_worktree_publication(self):
        worktree = os.path.join(self.repo, ".task-worktrees", "42-PROGRESSING")
        cli = FakeCLI(self.repo)
        with (
            patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.runtime}),
            patch("tasks_ai.watch.hammer_agent_available", return_value=True),
            patch("tasks_ai.watch.publish_task_status") as publish,
        ):
            notify_task_transition(cli, FakeTask(), "READY", "PROGRESSING")
        publish.assert_called_once_with(self.repo, 42, "PROGRESSING")
        self.assertNotEqual(str(worktree), publish.call_args.args[0])

    def test_failed_publication_does_not_fail_transition_notification(self):
        with (
            patch("tasks_ai.watch.hammer_agent_available", return_value=True),
            patch(
                "tasks_ai.watch.publish_task_status", side_effect=OSError("disk full")
            ),
        ):
            notify_task_transition(
                FakeCLI(self.repo), FakeTask(), "READY", "PROGRESSING"
            )


class TestMoveWatchIntegration(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="hammer_watch_move_")
        self.repo = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "init"], cwd=self.repo, check=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.repo,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"], cwd=self.repo, check=True
        )
        self.old_cwd = os.getcwd()
        os.chdir(self.repo)

        from tasks_ai.cli import TasksCLI

        sys._called_from_test = True  # type: ignore[attr-defined]
        self.cli = TasksCLI()
        self.cli.init()
        self.cli.create(
            "Watch integration task",
            story="A user needs lifecycle changes visible to PM monitoring.",
            tech="The transition publishes an optional status snapshot.",
            criteria="The watcher receives every lifecycle transition promptly.",
            plan="1. Move the task\n2. Verify its snapshot",
        )
        self.cli.modify(
            "1",
            research="Read the lifecycle move and hammer-agent watch contract before testing.",
        )

    def tearDown(self):
        os.chdir(self.old_cwd)
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_successful_move_publishes_snapshot(self):
        with (
            patch.object(self.cli.hook_registry, "run_exit_hooks"),
            patch.object(self.cli, "_validate_pipeline_gate"),
            patch.object(self.cli, "_git_merge_transition"),
            patch("tasks_ai.commands.move.notify_task_transition") as notify,
        ):
            self.assertTrue(move_logic(self.cli, "1", "READY"))

        notify.assert_called_once()
        self.assertEqual("READY", notify.call_args.args[3])

    def test_failed_move_does_not_publish_snapshot(self):
        from tasks_ai.pipeline import PipelineError

        with (
            patch.object(self.cli.hook_registry, "run_exit_hooks"),
            patch.object(
                self.cli,
                "_validate_pipeline_gate",
                side_effect=PipelineError("TEST_FAILED"),
            ),
            patch.object(self.cli, "_git_merge_transition"),
            patch("tasks_ai.commands.move.notify_task_transition") as notify,
            self.assertRaises(PipelineError),
        ):
            move_logic(self.cli, "1", "READY")

        notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
