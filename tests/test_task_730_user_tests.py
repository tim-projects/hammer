"""User-level regression tests for issue 729: invalidate guard cache on task-store changes.

Issue 729 added a task-store filesystem fingerprint (_store_fingerprint) to guard
cache freshness alongside Git-ref signatures. Git refs do not change when a
task-state folder is added to or removed from a state directory, so a warm guard
cache must go stale on the next scan without `hammer guard rebuild`.

These tests drive `tasks_ai.guard_engine.GuardEngine` directly against an
isolated temp repo and task store (never the live board).
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from tasks_ai.constants import STATE_FOLDERS
from tasks_ai.guard_engine import GuardEngine

BASE_ID = 9001


def _make_repo():
    """Isolated git repo with an empty task store."""
    root = tempfile.mkdtemp(prefix="hammer_730_")
    repo = os.path.join(root, "repo")
    os.makedirs(repo)
    for args in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.email", "t@t"],
        ["git", "config", "user.name", "Test"],
    ):
        subprocess.run(args, cwd=repo, check=True, capture_output=True)
    with open(os.path.join(repo, "README.md"), "w") as handle:
        handle.write("x")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True
    )
    tasks_path = os.path.join(repo, ".tasks")
    for folder in STATE_FOLDERS.values():
        os.makedirs(os.path.join(tasks_path, folder), exist_ok=True)
    return repo, tasks_path


def _write_task(tasks_path, state, task_id, folder, st):
    task_dir = os.path.join(tasks_path, state, folder)
    os.makedirs(task_dir, exist_ok=True)
    with open(os.path.join(task_dir, "meta.json"), "w") as handle:
        json.dump({"Id": task_id, "Ti": "x", "St": st, "Br": folder}, handle)
    return task_dir


def _refs(repo):
    return subprocess.run(
        ["git", "for-each-ref", "--format=%(refname)"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


class TestGuardStoreFreshnessUserPaths(unittest.TestCase):
    """The store fingerprint must invalidate the cache on filesystem-only
    task-store changes, while Git-ref invalidation stays compatible."""

    def setUp(self):
        self.repo, self.tasks_path = _make_repo()
        self.folder = f"{BASE_ID}-task-guard-freshness"
        _write_task(self.tasks_path, "backlog", BASE_ID, self.folder, "BACKLOG")
        self.engine = GuardEngine(
            repo_root=self.repo, tasks_path=self.tasks_path, dev=True, cwd=self.repo
        )

    def codes(self, task_id):
        return {
            (a["code"], a["task_id"])
            for a in self.engine.scan()
            if a["task_id"] == task_id
        }

    def test_added_duplicate_appears_without_rebuild(self):
        """Adding a conflicting task-state folder (no Git-ref change) is
        reflected on the next scan, no `hammer guard rebuild` required."""
        self.assertNotIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes(BASE_ID))
        before = _refs(self.repo)
        # Inconsistent declared state across the two folders makes a duplicate.
        _write_task(self.tasks_path, "progressing", BASE_ID, self.folder, "PROGRESSING")
        self.assertEqual(before, _refs(self.repo))  # no Git-ref change
        self.assertIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes(BASE_ID))

    def test_removed_duplicate_disappears_without_rebuild(self):
        """Removing the conflicting state folder clears the finding on the
        next scan, no `hammer guard rebuild` required."""
        _write_task(self.tasks_path, "progressing", BASE_ID, self.folder, "PROGRESSING")
        self.assertIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes(BASE_ID))
        before = _refs(self.repo)
        shutil.rmtree(os.path.join(self.tasks_path, "progressing", self.folder))
        self.assertEqual(before, _refs(self.repo))  # no Git-ref change
        self.assertNotIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes(BASE_ID))

    def test_ref_change_still_invalidates_cache(self):
        """Git-ref invalidation remains compatible with the store fingerprint,
        and a rebuild still reproduces the finding."""
        base = self.codes(BASE_ID)
        subprocess.run(
            ["git", "branch", f"{BASE_ID}-issue-collision"],
            cwd=self.repo,
            check=True,
            capture_output=True,
        )
        after = self.codes(BASE_ID)
        self.assertEqual(after - base, {("GUARD_DUPLICATE_ID", BASE_ID)})
        self.assertEqual(base - after, set())
        # The disposable cache still rebuilds from scratch.
        rebuilt = self.engine.rebuild()
        self.assertIn(
            "GUARD_DUPLICATE_ID",
            {finding["code"] for finding in rebuilt},
        )


if __name__ == "__main__":
    unittest.main()
