"""User tests for task 509's ref-derived task ID allocator."""

import json
import os
import subprocess
import unittest

from tests.hammer_test_base import HammerTestBase, ensure_dev_repo

STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"


class TaskIdAllocatorUserTest(HammerTestBase):
    def create_args(self, title, task_type="task"):
        return [
            "create",
            title,
            "--type",
            task_type,
            "--story",
            STORY,
            "--tech",
            TECH,
            "--criteria",
            CRITERIA,
            "--plan",
            PLAN,
        ]

    def create(self, title, task_type="task"):
        result = self.run_tasks(self.create_args(title, task_type))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["success"], payload)
        return payload["data"]

    def run_tasks_in_store(self, store, args, cwd=None):
        env = {**os.environ, "HAMMER_DEV_TASKS_DIR": store}
        return subprocess.run(
            [self.script_path, "tasks", "-j", "--dev", *args],
            cwd=cwd or self.repo_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def records(self, store=None):
        store = store or self.dev_tasks_dir
        found = {}
        for root, dirs, files in os.walk(store):
            dirs[:] = [name for name in dirs if name != ".git"]
            if "meta.json" not in files:
                continue
            path = os.path.join(root, "meta.json")
            with open(path) as handle:
                metadata = json.load(handle)
            if "Id" in metadata:
                found[metadata["Id"]] = metadata
        return found

    def test_concurrent_dev_creates_allocate_unique_parent_and_child_ids(self):
        before = set(self.records())
        process_count = 6
        processes = [
            subprocess.Popen(
                [
                    self.script_path,
                    "tasks",
                    "-j",
                    "--dev",
                    *self.create_args(f"Concurrent allocator user task {index}"),
                ],
                cwd=self.repo_path,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for index in range(process_count)
        ]

        parent_ids = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=120)
            self.assertEqual(process.returncode, 0, stdout + stderr)
            payload = json.loads(stdout)
            self.assertTrue(payload["success"], payload)
            parent_ids.append(payload["data"]["id"])

        after = self.records()
        allocated = set(after) - before
        self.assertEqual(len(parent_ids), process_count)
        self.assertEqual(len(set(parent_ids)), process_count)
        self.assertEqual(len(allocated), process_count * 2)
        self.assertEqual(len(allocated), len(set(allocated)))
        self.assertEqual(
            sorted(allocated),
            list(range(min(allocated), min(allocated) + len(allocated))),
            "each create must allocate a consecutive parent/child pair",
        )
        for parent_id in parent_ids:
            children = [
                metadata
                for metadata in after.values()
                if metadata.get("Pt") == parent_id
            ]
            self.assertEqual(len(children), 1, parent_id)
            self.assertEqual(children[0]["Id"], parent_id + 1)

    def test_fresh_clone_agrees_with_original_store_high_water(self):
        original_seed = self.create("Fresh clone original allocator user task")
        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        clone_store = os.path.join(self.test_root, "fresh-tasks-store")
        clone_repo = os.path.join(self.test_root, "fresh-tasks-repo")
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--no-hardlinks",
                self.dev_tasks_dir,
                clone_store,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["git", "clone", "--quiet", "--no-hardlinks", dev_repo, clone_repo],
            check=True,
            capture_output=True,
            text=True,
        )

        original = self.create("Fresh clone next original allocator user task")
        cloned_result = self.run_tasks_in_store(
            clone_store,
            self.create_args("Fresh clone next cloned allocator user task"),
            cwd=clone_repo,
        )
        self.assertEqual(
            cloned_result.returncode, 0, cloned_result.stdout + cloned_result.stderr
        )
        cloned_payload = json.loads(cloned_result.stdout)
        self.assertTrue(cloned_payload["success"], cloned_payload)
        self.assertEqual(cloned_payload["data"]["id"], original["id"])
        self.assertGreater(original["id"], original_seed["id"])

    def test_rejected_record_survives_cleanup_and_never_loses_its_id(self):
        rejected = self.create("Rejected allocator cleanup user task", "epic")
        moved = self.run_tasks(["move", str(rejected["id"]), "REJECTED"])
        self.assertEqual(moved.returncode, 0, moved.stdout + moved.stderr)

        cleanup = self.run_tasks(["cleanup"])
        self.assertEqual(cleanup.returncode, 0, cleanup.stdout + cleanup.stderr)
        rejected_record = self.records().get(rejected["id"])
        self.assertIsNotNone(rejected_record, "cleanup deleted the rejected record")
        self.assertEqual(rejected_record.get("St"), "REJECTED")

        replacement = self.create(
            "Replacement after rejected cleanup user task", "epic"
        )
        self.assertGreater(replacement["id"], rejected["id"])

    def test_archived_record_survives_cleanup_and_continues_raising_high_water(self):
        archived = self.create("Archived allocator cleanup user task", "epic")
        mounted = self.run_tasks(["mount", str(archived["id"])])
        self.assertEqual(mounted.returncode, 0, mounted.stdout + mounted.stderr)
        moved = self.run_tasks(["move", str(archived["id"]), "ARCHIVED", "--force"])
        self.assertEqual(moved.returncode, 0, moved.stdout + moved.stderr)

        cleanup = self.run_tasks(["cleanup"])
        self.assertEqual(cleanup.returncode, 0, cleanup.stdout + cleanup.stderr)
        archived_record = self.records().get(archived["id"])
        self.assertIsNotNone(archived_record, "cleanup deleted the archived record")
        self.assertEqual(archived_record.get("St"), "ARCHIVED")

        replacement = self.create(
            "Replacement after archived cleanup user task", "epic"
        )
        self.assertGreater(replacement["id"], archived["id"])

    def test_lazy_backlog_and_ready_records_allocate_without_branches(self):
        backlog = self.create("Lazy backlog allocator user task", "epic")
        ready = self.create("Lazy ready allocator user task", "epic")
        moved = self.run_tasks(["move", str(ready["id"]), "READY"])
        self.assertEqual(moved.returncode, 0, moved.stdout + moved.stderr)

        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        for task in (backlog, ready):
            branch_ref = subprocess.run(
                [
                    "git",
                    "show-ref",
                    "--verify",
                    "--quiet",
                    f"refs/heads/{task['branch']}",
                ],
                cwd=dev_repo,
                check=False,
            )
            self.assertNotEqual(branch_ref.returncode, 0, task["branch"])

        replacement = self.create("Replacement after lazy allocator user tasks", "epic")
        self.assertGreater(replacement["id"], max(backlog["id"], ready["id"]))

    def test_local_and_remote_tracking_refs_share_the_record_high_water(self):
        dev_repo = ensure_dev_repo(self.dev_tasks_dir)
        subprocess.run(
            ["git", "update-ref", "refs/heads/80000-task-local-floor", "HEAD"],
            cwd=dev_repo,
            check=True,
        )

        local_created = self.create("Local ref allocator user task", "epic")
        self.assertEqual(local_created["id"], 80001)

        subprocess.run(
            [
                "git",
                "update-ref",
                "refs/remotes/origin/81000-task-remote-floor",
                "HEAD",
            ],
            cwd=dev_repo,
            check=True,
        )
        remote_created = self.create("Remote ref allocator user task", "epic")
        self.assertEqual(remote_created["id"], 81001)

    def test_allocator_records_remain_tracked_by_the_task_store_git(self):
        created = self.create("Git tracked allocator user task", "epic")
        metadata = self.records()[created["id"]]
        record_dir = created["path"]
        self.assertTrue(os.path.isfile(os.path.join(record_dir, "meta.json")))
        self.assertTrue(os.path.isfile(os.path.join(record_dir, "story.md")))

        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "meta.json", "story.md"],
            cwd=record_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(tracked.returncode, 0, tracked.stdout + tracked.stderr)
        self.assertEqual(set(tracked.stdout.splitlines()), {"meta.json", "story.md"})

        ignored = subprocess.run(
            ["git", "check-ignore", "--no-index", "story.md"],
            cwd=record_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(
            ignored.returncode,
            0,
            "task-store gitignore must not hide allocator records",
        )
        self.assertEqual(metadata["Id"], created["id"])

    def test_guard_scan_does_not_allocate_an_id(self):
        before = self.create("Guard scan allocator user task before", "epic")
        guard = os.path.join(os.path.dirname(os.path.dirname(__file__)), "guard.py")
        scanned = subprocess.run(
            [guard, "scan", "--dev", "--json"],
            cwd=self.repo_path,
            env={**os.environ, "HAMMER_DEV_TASKS_DIR": self.dev_tasks_dir},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(scanned.returncode, 0, scanned.stdout + scanned.stderr)
        after = self.create("Guard scan allocator user task after", "epic")
        self.assertEqual(after["id"], before["id"] + 1)


if __name__ == "__main__":
    unittest.main()
