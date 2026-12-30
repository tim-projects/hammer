import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tasks_ai.watch import publish_task_status

PROJECT_ROOT = Path(__file__).resolve().parents[1]

WATCHER_STATUS = {
    "BACKLOG": "starting",
    "READY": "connecting",
    "PROGRESSING": "working",
    "TESTING": "running",
    "REVIEW": "thinking",
    "STAGING": "processing",
    "PR": "waiting",
    "PROVISIONING": "composing",
    "DONE": "stopped",
}


class WatchLifecycleUserTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="hammer_watch_user_"))
        self.repo = self.temp_dir / "repo"
        self.runtime = self.temp_dir / "runtime"
        self.fake_bin = self.temp_dir / "bin"
        self.repo.mkdir()
        self.runtime.mkdir()
        self.fake_bin.mkdir()

        self.env = os.environ.copy()
        self.env["PATH"] = f"{self.fake_bin}:/usr/bin:/bin"
        self.env["XDG_RUNTIME_DIR"] = str(self.runtime)
        self.env["WATCH_TEST_SECRET"] = "must-not-appear-in-snapshots"

        self.git("init", "-q")
        self.git("config", "user.email", "watcher@example.com")
        self.git("config", "user.name", "Watch User")
        self.git("branch", "-m", "main")
        (self.repo / "README.md").write_text("watch fixture\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-qm", "initial")

        fake_agent = self.fake_bin / "hammer-agent"
        fake_agent.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_agent.chmod(0o755)

        result = self.run_cli(["init"])
        self.assertTrue(result["success"], result)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def git(self, *args, cwd=None):
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )

    def run_cli(self, args, *, cwd=None, env=None, success=True):
        result = subprocess.run(
            [str(PROJECT_ROOT / "hammer"), "tasks", "--json", *args],
            cwd=cwd or self.repo,
            env=env or self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            self.fail(
                f"tasks {' '.join(args)} returned invalid JSON: {exc}\n"
                f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
            )
        if success:
            self.assertTrue(payload.get("success"), payload)
        else:
            self.assertFalse(payload.get("success"), payload)
        return payload

    def create_task(self, title="Watch lifecycle task"):
        result = self.run_cli(
            [
                "create",
                title,
                "--story",
                "As a user I need lifecycle status published for PM monitoring.",
                "--tech",
                "Exercise the public task move command against an isolated store.",
                "--criteria",
                "A successful move creates a complete watcher-compatible snapshot.",
                "--plan",
                "1. Move the task and inspect the published snapshot.",
            ]
        )
        task_id = result["data"]["id"]
        self.run_cli(
            [
                "modify",
                str(task_id),
                "--research",
                "Inspected the public move command and the watcher file contract.",
            ]
        )
        return task_id

    def watcher_snapshot_dir(self, repo=None):
        repo = repo or self.repo
        common_dir = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        common_path = Path(common_dir)
        repo_name = (
            common_path.parent.name if common_path.name == ".git" else common_path.name
        )
        repo_hash = hashlib.sha256(common_dir.encode()).hexdigest()[:16]
        return self.runtime / f"{repo_name}-{repo_hash}" / "status"

    def assert_snapshot(self, task_id, state, snapshot_dir=None):
        snapshot_dir = snapshot_dir or self.watcher_snapshot_dir()
        path = snapshot_dir / f"task-{task_id}.json"
        self.assertTrue(path.exists(), f"missing watcher snapshot: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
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
        self.assertEqual(1, payload["schema_version"])
        self.assertEqual(task_id, payload["task_id"])
        self.assertGreater(payload["pid"], 0)
        self.assertEqual(WATCHER_STATUS[state], payload["status"])
        self.assertEqual(state, payload["details"])
        self.assertEqual(0, payload["duration_ms"])
        self.assertGreater(payload["updated_at"], 0)
        self.assertNotIn("must-not-appear-in-snapshots", path.read_text())
        self.assertLess(time.time() - path.stat().st_mtime, 1.0)
        return payload

    def test_successful_public_moves_publish_watcher_compatible_snapshots(self):
        task_id = self.create_task("Watch complete lifecycle task")
        for target in [
            "READY",
            "BACKLOG",
            "READY",
            "PROGRESSING",
            "TESTING",
            "REVIEW",
            "STAGING",
            "PR",
        ]:
            with self.subTest(state=target):
                self.run_cli(["move", str(task_id), target, "--force"])
                self.assert_snapshot(task_id, target)

        for state in ["PROVISIONING", "DONE"]:
            with self.subTest(state=state):
                direct_task_id = self.create_task(f"Watch {state} lifecycle task")
                self.run_cli(["move", str(direct_task_id), state, "--force"])
                self.assert_snapshot(direct_task_id, state)

    def test_absent_hammer_agent_is_a_successful_no_op(self):
        task_id = self.create_task("Watch without hammer agent task")
        env = self.env.copy()
        env["PATH"] = "/usr/bin:/bin"

        result = self.run_cli(["move", str(task_id), "READY", "--force"], env=env)

        self.assertTrue(result["success"])
        self.assertEqual([], list(self.runtime.rglob("*.json")))

    def test_absent_xdg_runtime_dir_is_a_successful_no_op(self):
        task_id = self.create_task("Watch without runtime directory task")
        env = self.env.copy()
        env.pop("XDG_RUNTIME_DIR", None)

        result = self.run_cli(["move", str(task_id), "READY", "--force"], env=env)

        self.assertTrue(result["success"])
        self.assertEqual([], list(self.runtime.rglob("*.json")))

    def test_failed_transition_publishes_no_snapshot(self):
        task_id = self.create_task("Watch failed transition task")

        self.run_cli(["move", str(task_id), "INVALID_STATE", "--force"], success=False)

        self.assertEqual([], list(self.runtime.rglob("*.json")))

    def test_pm_task_id_zero_is_not_published_by_tasks_ai(self):
        snapshot_dir = self.watcher_snapshot_dir()

        path = publish_task_status(str(self.repo), 0, "PROGRESSING", now=1234)

        self.assertIsNone(path)
        self.assertFalse((snapshot_dir / "task-0.json").exists())

    def test_public_move_from_task_worktree_uses_canonical_repository(self):
        task_id = self.create_task("Watch canonical repository task")
        worktree = self.temp_dir / "task-worktree"
        self.git(
            "worktree",
            "add",
            "-q",
            "-b",
            f"{task_id}-WATCH-TEST",
            str(worktree),
            "main",
        )

        self.run_cli(
            ["move", str(task_id), "READY", "--force"],
            cwd=worktree,
        )

        self.assert_snapshot(task_id, "READY", self.watcher_snapshot_dir(self.repo))
        worktree_root_hash = hashlib.sha256(str(worktree).encode()).hexdigest()[:16]
        worktree_snapshot = (
            self.runtime / f"{worktree.name}-{worktree_root_hash}" / "status"
        )
        self.assertFalse(worktree_snapshot.exists())

    def test_publication_is_atomic_when_replace_fails(self):
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.runtime)}):
            path = publish_task_status(str(self.repo), 42, "READY", now=1234)
            self.assertIsNotNone(path)
            original = path.read_text(encoding="utf-8")

            with (
                patch(
                    "tasks_ai.watch.os.replace",
                    side_effect=OSError("replace failed"),
                ),
                self.assertRaises(OSError),
            ):
                publish_task_status(str(self.repo), 42, "PROGRESSING", now=5678)

            self.assertEqual(original, path.read_text(encoding="utf-8"))
            self.assertEqual([], list(path.parent.glob(".task-42.*.tmp")))

    def test_publication_failure_does_not_block_public_transition(self):
        task_id = self.create_task("Watch best effort publication task")
        runtime_file = self.temp_dir / "runtime-is-a-file"
        runtime_file.write_text("not a directory\n", encoding="utf-8")
        env = self.env.copy()
        env["XDG_RUNTIME_DIR"] = str(runtime_file)

        result = self.run_cli(["move", str(task_id), "READY", "--force"], env=env)

        self.assertTrue(result["success"])
        self.assertTrue(runtime_file.exists())


if __name__ == "__main__":
    unittest.main()
