import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tasks_ai.cli import TasksCLI
from tasks_ai.guard_engine import GuardEngine
from tasks_ai.task_id_allocator import allocate_task_id
from tasks_ai.utils import store_lock
from tests.hammer_test_base import HammerTestBase, cleanup_path

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"


class FakeCLI:
    def __init__(self, tasks_path, repo_root):
        self.tasks_path = tasks_path
        self.context = SimpleNamespace(main_repo_root=repo_root)

    @staticmethod
    def _run_git(args, cwd=None):
        return subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )


class TaskIdAllocatorTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="hammer_allocator_")
        self.addCleanup(cleanup_path, self.root)
        self.store = os.path.join(self.root, "store")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.store)
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo, check=True)
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.repo,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"], cwd=self.repo, check=True
        )
        with open(os.path.join(self.repo, "README.md"), "w") as handle:
            handle.write("# test\n")
        subprocess.run(["git", "add", "README.md"], cwd=self.repo, check=True)
        subprocess.run(["git", "commit", "-m", "initial"], cwd=self.repo, check=True)

    def write_record(self, state, task_id):
        task_dir = os.path.join(self.store, state, f"{task_id}-task-example")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "meta.json"), "w") as handle:
            json.dump({"Id": task_id}, handle)

    def test_allocation_uses_the_store_lock_and_is_reentrant(self):
        cli = FakeCLI(self.store, self.repo)
        locked = Mock(wraps=store_lock)
        with patch.dict(allocate_task_id.__globals__, {"store_lock": locked}):
            self.assertEqual(allocate_task_id(cli), [1])
        locked.assert_called_once_with(cli)

        with store_lock(cli):
            self.assertEqual(allocate_task_id(cli), [1])

    def test_guard_never_calls_the_id_allocator(self):
        engine = GuardEngine(repo_root=self.repo, tasks_path=self.store, cwd=self.repo)
        with (
            patch(
                "tasks_ai.task_id_allocator.allocate_task_id",
                side_effect=AssertionError("guard must not allocate IDs"),
            ) as allocator,
            patch(
                "tasks_ai.guard_engine.allocate_task_id",
                side_effect=AssertionError("guard must not allocate IDs"),
                create=True,
            ) as imported_allocator,
        ):
            engine.scan()
        allocator.assert_not_called()
        imported_allocator.assert_not_called()

    def test_records_and_refs_form_one_high_water(self):
        self.write_record("backlog", 41)
        self.write_record("rejected", 52)
        subprocess.run(["git", "branch", "73-PROGRESSING"], cwd=self.repo, check=True)
        subprocess.run(
            ["git", "update-ref", "refs/remotes/origin/84-PROGRESSING", "HEAD"],
            cwd=self.repo,
            check=True,
        )

        cli = FakeCLI(self.store, self.repo)
        self.assertEqual(allocate_task_id(cli), [85])

    def test_lazy_record_without_a_branch_still_raises_the_high_water(self):
        self.write_record("ready", 120)
        cli = FakeCLI(self.store, self.repo)
        self.assertEqual(allocate_task_id(cli, 3), [121, 122, 123])

    def test_rejected_and_archived_records_are_never_forgotten(self):
        self.write_record("rejected", 130)
        self.write_record("archived", 140)
        cli = FakeCLI(self.store, self.repo)
        self.assertEqual(allocate_task_id(cli), [141])


class ConcurrentTaskIdAllocatorTest(HammerTestBase):
    def create_args(self, title):
        return [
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

    def test_concurrent_dev_creates_allocate_unique_ids(self):
        procs = [
            subprocess.Popen(
                [self.script_path, "tasks", "-j", "--dev", *self.create_args(title)],
                cwd=self.repo_path,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for title in (
                "Concurrent allocator task alpha",
                "Concurrent allocator task beta",
                "Concurrent allocator task gamma",
                "Concurrent allocator task delta",
            )
        ]
        returned_ids = []
        for proc in procs:
            stdout, stderr = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, stdout + stderr)
            returned_ids.append(json.loads(stdout)["data"]["id"])

        record_ids = []
        for state in ("backlog", "ready", "progressing", "testing", "review"):
            state_dir = os.path.join(self.dev_tasks_dir, state)
            if not os.path.isdir(state_dir):
                continue
            for name in os.listdir(state_dir):
                meta_path = os.path.join(state_dir, name, "meta.json")
                if os.path.exists(meta_path):
                    with open(meta_path) as handle:
                        metadata = json.load(handle)
                    if "Id" in metadata:
                        record_ids.append(metadata["Id"])

        self.assertEqual(len(set(record_ids)), len(record_ids))
        self.assertEqual(len(set(returned_ids)), len(returned_ids))

    def test_two_creates_use_sequential_ref_derived_ids_without_rewriting_legacy_files(
        self,
    ):
        self.seed_task_id_floor(9200)

        first = self.run_tasks(self.create_args("First ref derived allocator task"))
        second = self.run_tasks(self.create_args("Second ref derived allocator task"))
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)

        first_id = json.loads(first.stdout)["data"]["id"]
        second_id = json.loads(second.stdout)["data"]["id"]
        self.assertEqual(first_id, 9201)
        self.assertEqual(second_id, 9203)

        mounted = self.run_tasks(["mount", str(first_id)])
        self.assertEqual(mounted.returncode, 0, mounted.stdout + mounted.stderr)
        self.assertTrue(
            os.path.exists(os.path.join(self.dev_tasks_dir, ".task_counter")),
            "legacy identity files must remain for explicit operator migration",
        )
        self.assertTrue(
            os.path.exists(os.path.join(self.dev_tasks_dir, "worktrees.json")),
            "legacy identity files must remain for explicit operator migration",
        )

    def test_fresh_clone_agrees_with_the_original_store_high_water(self):
        created = self.run_tasks(self.create_args("Fresh clone allocator task"))
        self.assertEqual(created.returncode, 0, created.stdout + created.stderr)

        clone = os.path.join(self.repo_path, "fresh-tasks-clone")
        subprocess.run(
            ["git", "clone", "--quiet", "--no-hardlinks", self.dev_tasks_dir, clone],
            check=True,
            capture_output=True,
            text=True,
        )
        original = FakeCLI(self.dev_tasks_dir, self.repo_path)
        cloned = FakeCLI(clone, self.repo_path)
        self.assertEqual(allocate_task_id(original), allocate_task_id(cloned))

    def test_reject_then_create_never_reuses_the_rejected_id(self):
        created = self.run_tasks(self.create_args("Rejected allocator identity task"))
        self.assertEqual(created.returncode, 0, created.stdout + created.stderr)
        rejected_id = json.loads(created.stdout)["data"]["id"]
        rejected = self.run_tasks(["delete", str(rejected_id)])
        self.assertEqual(rejected.returncode, 0, rejected.stdout + rejected.stderr)

        next_created = self.run_tasks(
            self.create_args("Replacement allocator identity task")
        )
        self.assertEqual(
            next_created.returncode, 0, next_created.stdout + next_created.stderr
        )
        next_id = json.loads(next_created.stdout)["data"]["id"]
        self.assertGreater(next_id, rejected_id)


class CustomTaskIdRejectedTest(unittest.TestCase):
    """Creation must always use allocator-assigned IDs and reject custom IDs."""

    STORY = "Sufficiently long story content here to pass validation"
    TECH = "Sufficiently long technical description here to pass validation"
    CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
    PLAN = "Sufficiently long planning details here to pass validation"

    def setUp(self):
        if not hasattr(sys, "_called_from_test"):
            sys._called_from_test = True  # type: ignore[attr-defined]
        self.test_dir = tempfile.mkdtemp(prefix="hammer_custom_id_")
        self.repo_dir = os.path.join(self.test_dir, "repo")
        os.makedirs(self.repo_dir)
        subprocess.run(
            ["git", "init"], cwd=self.repo_dir, capture_output=True, check=True
        )
        subprocess.run(
            ["git", "config", "user.email", "test@example.com"],
            cwd=self.repo_dir,
            capture_output=True,
            check=True,
        )
        subprocess.run(
            ["git", "config", "user.name", "Test User"],
            cwd=self.repo_dir,
            capture_output=True,
            check=True,
        )
        self.old_cwd = os.getcwd()
        os.chdir(self.repo_dir)
        self.cli = TasksCLI()
        self.cli.init()

    def tearDown(self):
        os.chdir(self.old_cwd)
        shutil.rmtree(self.test_dir, ignore_errors=True)
        if hasattr(sys, "_called_from_test"):
            del sys._called_from_test  # type: ignore[attr-defined]

    def _create(self, title, **kwargs):
        self.cli.create(
            title,
            story=self.STORY,
            tech=self.TECH,
            criteria=self.CRITERIA,
            plan=self.PLAN,
            **kwargs,
        )

    def test_creation_always_receives_allocator_assigned_ids(self):
        # Fresh store: the allocator starts at high_water_mark + 1 == 1 and no
        # caller-supplied ID is accepted anywhere in the creation path.
        self._create("First allocator-assigned task")
        path, state = self.cli.find_task("1")
        self.assertIsNotNone(path)
        self.assertEqual(state, "BACKLOG")

        self._create("Second allocator-assigned task")
        path, state = self.cli.find_task("2")
        self.assertIsNotNone(path)
        self.assertEqual(state, "BACKLOG")

    def test_creation_rejects_a_custom_task_id(self):
        self._create("A normally created task")
        with self.assertRaises(SystemExit):
            self.cli.create(
                "Custom ID attempt",
                story=self.STORY,
                tech=self.TECH,
                criteria=self.CRITERIA,
                plan=self.PLAN,
                id=42,
            )

        # The allocator still advances normally: rejected custom input never
        # leaks into an assigned ID.
        self._create("Task after rejected custom ID")
        path, state = self.cli.find_task("2")
        self.assertIsNotNone(path)
        self.assertEqual(state, "BACKLOG")


if __name__ == "__main__":
    unittest.main()
