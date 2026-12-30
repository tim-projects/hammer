#!/usr/bin/env python3
"""User tests for `hammer guard` (task 247/248).

Guard is the prevention counterpart of `doctor`: duplicate task IDs must never
pass a pipeline gate. These tests use the standard hammer fixture repo
(HammerTestBase) and drive the tool the way a user does: through the hammer
CLI and the guard CLI.

Fixture notes: the harness clones the repo then checks out `main`, so files
that exist only on the task branch are absent from the fixture working tree.
`_install_guard_into_fixture` copies them in after setUp. The fixture also
inherits the real `tasks` branch content, so created tasks use a high, unused
counter value to avoid colliding with real task ids.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from typing import ClassVar

from tests.hammer_test_base import HammerTestBase, ensure_dev_repo


def load_guard_engine():
    """Import the guard engine without replacing the shared package modules."""
    import importlib

    return importlib.import_module("tasks_ai.guard_engine")


STORY = "Sufficiently long story content here to pass validation"
TECH = "Sufficiently long technical description here to pass validation"
CRITERIA = "Sufficiently long acceptance criteria here to pass validation"
PLAN = "Sufficiently long planning details here to pass validation"
TITLE = "Comprehensive Guard Verification Task"

# IDs above the real repo's highest task id -> no collision with fixture data.
BASE_ID = 9001
RESEARCH = "Read pipeline_hooks.py ResearchGateHook and guard_engine.py before driving the task."


class GuardTestBase(HammerTestBase):
    def setUp(self):
        super().setUp()
        self._install_guard_into_fixture()

    def _install_guard_into_fixture(self):
        """The harness checks out `main`; install the branch's code as a whole.

        The harness overlays latest main with copied branch files: copying
        individual modules mixes main's commands with the branch's utils (the
        ImportError that appeared once main moved past the branch). The whole
        package and its data move together or not at all.
        """
        for rel in ("guard.py", "hammer", "repo.py", "tasks.py"):
            shutil.copy2(
                os.path.join(os.getcwd(), rel), os.path.join(self.repo_path, rel)
            )
        for rel in ("tasks_ai", "data"):
            src = os.path.join(os.getcwd(), rel)
            dst = os.path.join(self.repo_path, rel)
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
        self.script_path = os.path.join(self.repo_path, "hammer")

    # --- helpers ---
    def run_guard(self, args, cwd=None):
        return subprocess.run(
            ["python3", os.path.join(self.repo_path, "guard.py")] + args,
            cwd=cwd or self.repo_path,
            capture_output=True,
            text=True,
            check=False,
        )

    @property
    def dev_repo_dir(self):
        """Repo the --dev guard and tasks CLI read: a throwaway clone."""
        return ensure_dev_repo(self.dev_tasks_dir)

    def git(self, args, cwd=None):
        return subprocess.run(
            ["git"] + args,
            cwd=cwd or self.dev_repo_dir,
            capture_output=True,
            text=True,
            check=False,
        )

    def create_task(self, counter_value=None, title=TITLE):
        """Create a task with a predictable Id (ref floor -> floor + 1)."""
        if counter_value is not None:
            self.seed_task_id_floor(counter_value)
        result = self.run_tasks(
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
        self.assertEqual(
            result.returncode, 0, f"create failed: {result.stdout} {result.stderr}"
        )
        return self._find_folder(counter_value + 1, "backlog")

    def _find_folder(self, task_id, state):
        state_dir = os.path.join(self.dev_tasks_dir, state)
        for name in sorted(os.listdir(state_dir)):
            if name.startswith(f"{task_id}-"):
                return name
        return None

    def task_path(self, task_id, state, folder=None):
        folder = folder or self._find_folder(task_id, state)
        return os.path.join(self.dev_tasks_dir, state, folder)

    @property
    def guard_db(self):
        return os.path.join(self.dev_repo_dir, ".git", "hammer-guard", "guard.db")

    def scan_json(self):
        result = self.run_guard(["scan", "--json", "--dev"])
        self.assertEqual(result.returncode, 0, f"scan failed: {result.stderr}")
        return json.loads(result.stdout)

    def codes_for(self, task_id):
        return {
            (a["code"], a["task_id"])
            for a in self.scan_json()["anomalies"]
            if a["task_id"] == task_id
        }


class TestGuardScan(GuardTestBase):
    """Read-only reporting: the triage list, not a wall."""

    def test_stage_refs_for_multiple_tasks_are_clean(self):
        for task_id in (BASE_ID, BASE_ID + 1):
            for stage in ("PROGRESSING", "TESTING", "STAGING", "PR"):
                self.git(["branch", f"{task_id}-{stage}"])

        data = self.scan_json()
        self.assertEqual(
            [
                anomaly
                for anomaly in data["anomalies"]
                if anomaly["task_id"] in (BASE_ID, BASE_ID + 1)
            ],
            [],
        )

    def test_scan_reports_duplicate_id(self):
        self.git(["branch", f"{BASE_ID}-task-alpha"])
        self.git(["branch", f"{BASE_ID}-issue-beta"])
        data = self.scan_json()
        duplicates = [
            a
            for a in data["anomalies"]
            if a["code"] == "GUARD_DUPLICATE_ID" and a["task_id"] == BASE_ID
        ]
        self.assertEqual(len(duplicates), 1, f"expected one duplicate, got {data}")
        self.assertIn(f"{BASE_ID}-task-alpha", duplicates[0]["detail"])
        self.assertIn(f"{BASE_ID}-issue-beta", duplicates[0]["detail"])

    def test_scan_never_mutates_tasks(self):
        backlog = os.path.join(self.dev_tasks_dir, "backlog")
        before = sorted(os.listdir(backlog))
        self.git(["branch", f"{BASE_ID}-task-alpha"])
        self.git(["branch", f"{BASE_ID}-issue-beta"])
        self.scan_json()
        self.assertEqual(before, sorted(os.listdir(backlog)))

    def test_rebuild_is_deterministic(self):
        self.git(["branch", f"{BASE_ID}-task-alpha"])
        self.git(["branch", f"{BASE_ID}-issue-beta"])
        first = self.run_guard(["rebuild", "--json", "--dev"])
        second = self.run_guard(["rebuild", "--json", "--dev"])
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(
            json.loads(first.stdout)["anomalies"],
            json.loads(second.stdout)["anomalies"],
        )

    def test_adding_a_branch_changes_exactly_one_verdict(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        self.assertTrue(folder.startswith(f"{BASE_ID}-"), folder)
        base = self.codes_for(BASE_ID)
        self.git(["branch", f"{BASE_ID}-issue-collision"])
        after = self.codes_for(BASE_ID)
        self.assertEqual(after - base, {("GUARD_DUPLICATE_ID", BASE_ID)})
        self.assertEqual(base - after, set())


class TestGuardGate(GuardTestBase):
    """The gate: a duplicate ID must never progress."""

    def test_duplicate_id_cannot_pass_gate(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        self.git(["branch", f"{BASE_ID}-issue-collision"])
        result = self.run_tasks(["move", str(BASE_ID), "READY"])
        self.assertEqual(result.returncode, 1, f"expected rejection: {result.stdout}")
        payload = json.loads(result.stdout)
        self.assertIn("GUARD", payload["error"])
        self.assertIn("duplicate", payload["error"].lower())
        # the task folder did not move
        self.assertTrue(os.path.isdir(self.task_path(BASE_ID, "backlog", folder)))
        self.assertFalse(
            os.path.isdir(os.path.join(self.dev_tasks_dir, "ready", folder))
        )

    def test_state_duplicate_is_rejected(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        src = self.task_path(BASE_ID, "backlog", folder)
        dst = os.path.join(self.dev_tasks_dir, "progressing", folder)
        subprocess.run(["cp", "-r", src, dst], check=True)
        result = self.run_tasks(["move", str(BASE_ID), "READY"])
        self.assertEqual(result.returncode, 1, f"expected rejection: {result.stdout}")
        self.assertIn("GUARD", json.loads(result.stdout)["error"])
        self.assertIn("GUARD_STATE_DUPLICATE", {c for c, _ in self.codes_for(BASE_ID)})
        self.assertTrue(os.path.isdir(src))
        self.assertTrue(os.path.isdir(dst))

    def test_force_overrides_and_is_recorded(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        self.git(["branch", f"{BASE_ID}-issue-collision"])
        forced = self.run_tasks(["move", str(BASE_ID), "READY", "--force"])
        self.assertEqual(forced.returncode, 0, f"force move failed: {forced.stdout}")
        data = self.scan_json()
        bypasses = [
            e
            for e in data["events"]
            if e["code"] == "GUARD_DUPLICATE_ID" and e["task_id"] == BASE_ID
        ]
        self.assertTrue(bypasses, f"forced bypass not recorded: {data['events']}")
        self.assertIn("forced", bypasses[0]["detail"].lower())
        self.assertTrue(os.path.isdir(self.task_path(BASE_ID, "ready", folder)))

    def test_clean_task_passes_gates(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        research = self.run_tasks(["modify", str(BASE_ID), "--research", RESEARCH])
        self.assertEqual(
            research.returncode,
            0,
            f"research record failed: {research.stdout} {research.stderr}",
        )
        for target in ("READY", "PROGRESSING"):
            result = self.run_tasks(["move", str(BASE_ID), target])
            self.assertEqual(
                result.returncode,
                0,
                f"clean task blocked at {target}: {result.stdout} {result.stderr}",
            )
        self.assertTrue(os.path.isdir(self.task_path(BASE_ID, "progressing", folder)))

    def test_branchless_backlog_and_ready_have_no_remote_divergence(self):
        """Early task states do not require Git state that is not created yet."""
        self.create_task(counter_value=BASE_ID - 1)
        research = self.run_tasks(["modify", str(BASE_ID), "--research", RESEARCH])
        self.assertEqual(research.returncode, 0, research.stdout)

        self.assertNotIn(
            ("GUARD_REMOTE_DIVERGENCE", BASE_ID),
            self.codes_for(BASE_ID),
        )
        result = self.run_tasks(["move", str(BASE_ID), "READY"])
        self.assertEqual(
            result.returncode,
            0,
            f"branchless task blocked at READY: {result.stdout} {result.stderr}",
        )
        self.assertNotIn(
            ("GUARD_REMOTE_DIVERGENCE", BASE_ID),
            self.codes_for(BASE_ID),
        )

    def test_branchless_ready_creates_branch_when_progressing(self):
        """The PROGRESSING sync hook supplies branch state after the READY gate."""
        self.create_task(counter_value=BASE_ID - 1)
        branch = f"{BASE_ID}-PROGRESSING"
        research = self.run_tasks(["modify", str(BASE_ID), "--research", RESEARCH])
        self.assertEqual(research.returncode, 0, research.stdout)
        ready = self.run_tasks(["move", str(BASE_ID), "READY"])
        self.assertEqual(ready.returncode, 0, ready.stdout)

        result = self.run_tasks(["move", str(BASE_ID), "PROGRESSING"])
        self.assertEqual(
            result.returncode,
            0,
            f"branchless task blocked at PROGRESSING: {result.stdout} {result.stderr}",
        )
        self.assertEqual(
            self.git(["rev-parse", "--verify", branch]).returncode,
            0,
            "PROGRESSING transition did not create the task branch",
        )

    def test_genuine_remote_branch_without_local_branch_is_divergence(self):
        """A live remote task branch is the evidence the finding requires."""
        self.create_task(counter_value=BASE_ID - 1)
        head = self.git(["rev-parse", "HEAD"]).stdout.strip()
        self.git(
            [
                "update-ref",
                f"refs/remotes/origin/{BASE_ID}-task-remote",
                head,
            ]
        )

        engine = load_guard_engine().GuardEngine(
            repo_root=self.dev_repo_dir,
            tasks_path=self.dev_tasks_dir,
            dev=True,
            cwd=self.dev_repo_dir,
        )
        findings = engine.scan()
        self.assertIn(
            "GUARD_REMOTE_DIVERGENCE",
            {finding["code"] for finding in findings},
        )

    def test_promoted_state_still_requires_local_branch(self):
        """Remote divergence is not a substitute for the promoted-state gate."""
        self.create_task(counter_value=BASE_ID - 1)
        branch = self._find_folder(BASE_ID, "backlog")
        engine = load_guard_engine().GuardEngine(
            repo_root=self.dev_repo_dir,
            tasks_path=self.dev_tasks_dir,
            dev=True,
            cwd=self.dev_repo_dir,
        )
        findings = engine.verdict(
            BASE_ID,
            "PROGRESSING",
            "TESTING",
            branch,
        )
        codes = {finding["code"] for finding in findings}
        self.assertIn("GUARD_BRANCH_MISSING", codes)

    def test_remote_duplicate_blocks(self):
        """A remote duplicate is an integrity violation, not a note."""
        self.create_task(counter_value=BASE_ID - 1)
        head = self.git(["rev-parse", "HEAD"]).stdout.strip()
        self.git(["update-ref", f"refs/remotes/origin/{BASE_ID}-remote-a", head])
        self.git(["update-ref", f"refs/remotes/origin/{BASE_ID}-remote-b", head])
        folder = self._find_folder(BASE_ID, "backlog")
        result = self.run_tasks(["move", str(BASE_ID), "READY"])
        self.assertNotEqual(
            result.returncode, 0, f"remote duplicate was waved through: {result.stdout}"
        )
        self.assertIn(
            "GUARD REJECT",
            result.stdout + result.stderr,
            f"no rejection reported: {result.stdout}",
        )
        self.assertTrue(
            os.path.isdir(self.task_path(BASE_ID, "backlog", folder)),
            "task moved despite the guard rejection",
        )
        codes = {c for c, _ in self.codes_for(BASE_ID)}
        self.assertIn("GUARD_DUPLICATE_REMOTE_ID", codes)


class TestGuardCache(GuardTestBase):
    """The cache is disposable: corruption self-heals, loss is loud."""

    def test_corrupt_cache_self_heals(self):
        self.create_task(counter_value=BASE_ID - 1)
        result = self.run_tasks(["mount", str(BASE_ID)])
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.run_guard(["scan", "--dev"]).returncode, 0)
        self.assertTrue(os.path.exists(self.guard_db))
        with open(self.guard_db, "wb") as handle:
            handle.write(b"this is not a sqlite database at all")
        result = self.run_guard(["check", str(BASE_ID), "--to", "TESTING", "--dev"])
        self.assertEqual(result.returncode, 0, f"self-heal failed: {result.stderr}")
        with open(self.guard_db, "rb") as handle:
            self.assertNotIn(b"this is not", handle.read())

    def test_unwritable_cache_rejects_with_actionable_message(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        cache_dir = os.path.dirname(self.guard_db)
        os.makedirs(cache_dir, exist_ok=True)
        if os.path.isfile(self.guard_db):
            os.remove(self.guard_db)
        os.makedirs(self.guard_db, exist_ok=True)  # dir where the db belongs
        result = self.run_guard(["check", str(BASE_ID), "--to", "TESTING", "--dev"])
        self.assertEqual(result.returncode, 1, "guard must fail closed")
        self.assertIn("GUARD_UNAVAILABLE", result.stderr)
        self.assertIn("guard rebuild", result.stderr)
        self.assertIn("--force", result.stderr)
        # the pipeline gate rejects the same way and leaves the task in place
        moved = self.run_tasks(["move", str(BASE_ID), "READY"])
        self.assertEqual(moved.returncode, 1, f"gate must reject: {moved.stdout}")
        self.assertIn("GUARD", json.loads(moved.stdout)["error"])
        self.assertTrue(os.path.isdir(self.task_path(BASE_ID, "backlog", folder)))

    def test_total_ref_loss_is_not_an_empty_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            for args in (
                ["init", "-b", "main"],
                ["config", "user.email", "test@example.com"],
                ["config", "user.name", "Test"],
            ):
                self.git(args, cwd=tmp)
            with open(os.path.join(tmp, "README.md"), "w") as handle:
                handle.write("x")
            self.git(["add", "."], cwd=tmp)
            self.git(["commit", "-m", "init"], cwd=tmp)

            engine_mod = load_guard_engine()
            GuardEngine, GuardUnavailable = (
                engine_mod.GuardEngine,
                engine_mod.GuardUnavailable,
            )

            GuardEngine(repo_root=tmp, tasks_path=None).scan()
            self.git(["checkout", "--detach"], cwd=tmp)
            self.git(["branch", "-D", "main"], cwd=tmp)

            with self.assertRaises(GuardUnavailable) as caught:
                GuardEngine(repo_root=tmp, tasks_path=None).scan()
            self.assertIn("total ref loss", str(caught.exception))

    def test_cache_survives_in_common_dir_from_worktree(self):
        self.create_task(counter_value=BASE_ID - 1)
        branch = f"{BASE_ID}-PROGRESSING"
        result = self.run_tasks(["mount", str(BASE_ID)])
        self.assertEqual(result.returncode, 0, result.stdout)
        worktree_path = os.path.join(self.dev_repo_dir, ".task-worktrees", branch)
        self.assertTrue(os.path.isdir(worktree_path), f"no worktree for {branch}")
        self.git(["branch", f"{BASE_ID}-issue-collision"])
        root = self.run_guard(["check", str(BASE_ID), "--dev"])
        inner = self.run_guard(["check", str(BASE_ID), "--dev"], cwd=worktree_path)
        self.assertEqual(root.returncode, inner.returncode)
        self.assertEqual(root.stdout, inner.stdout)
        self.assertNotEqual(root.returncode, 0)  # duplicate detected inside wt too

    def test_duplicate_worktree_for_one_task_is_reported(self):
        self.create_task(counter_value=BASE_ID - 1)
        result = self.run_tasks(["mount", str(BASE_ID)])
        self.assertEqual(result.returncode, 0, result.stdout)
        second = os.path.join(
            self.dev_repo_dir, ".task-worktrees", f"{BASE_ID}-issue-second"
        )
        self.git(["worktree", "add", second, "-b", f"{BASE_ID}-issue-second"])
        codes = {c for c, _ in self.codes_for(BASE_ID)}
        self.assertIn("GUARD_WORKTREE_ORPHAN", codes)

    def test_verdict_is_fast_enough_for_a_gate(self):
        GuardEngine = load_guard_engine().GuardEngine

        self.create_task(counter_value=BASE_ID - 1)
        branch = self._find_folder(BASE_ID, "backlog")
        engine = GuardEngine(
            repo_root=self.dev_repo_dir,
            tasks_path=self.dev_tasks_dir,
            dev=True,
            cwd=self.dev_repo_dir,
        )
        # warm the cache once, then measure the steady-state gate cost
        engine.verdict(BASE_ID, "BACKLOG", "READY", branch)
        start = time.monotonic()
        engine.verdict(BASE_ID, "BACKLOG", "READY", branch)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 1.0, f"guard verdict took {elapsed:.2f}s")


class TestGuardStoreFreshness(GuardTestBase):
    """Filesystem-only task-store changes must invalidate the guard cache.

    Git refs do not change when a task-state folder is added or removed, so a
    warm cache must go stale on the next scan without `hammer guard rebuild`.
    """

    def _add_duplicate(self, task_id, folder):
        """Copy a task folder into another state folder (no git ref change)."""
        src = self.task_path(task_id, "backlog", folder)
        dst = os.path.join(self.dev_tasks_dir, "progressing", folder)
        shutil.copytree(src, dst)
        return dst

    def _refs(self):
        return self.git(["for-each-ref", "--format=%(refname)"]).stdout

    def test_added_duplicate_appears_without_rebuild(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        before_refs = self._refs()
        # Warm the cache with a single state folder present.
        self.assertNotIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes_for(BASE_ID))
        # Filesystem-only addition: no git ref changes.
        self._add_duplicate(BASE_ID, folder)
        self.assertEqual(before_refs, self._refs())
        # A plain scan (no rebuild) must now report the duplicate.
        self.assertIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes_for(BASE_ID))

    def test_removed_duplicate_disappears_without_rebuild(self):
        folder = self.create_task(counter_value=BASE_ID - 1)
        dst = self._add_duplicate(BASE_ID, folder)
        self.assertIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes_for(BASE_ID))
        # Filesystem-only removal: no git ref changes.
        before_refs = self._refs()
        shutil.rmtree(dst)
        self.assertEqual(before_refs, self._refs())
        # A plain scan (no rebuild) must no longer report the duplicate.
        self.assertNotIn(("GUARD_STATE_DUPLICATE", BASE_ID), self.codes_for(BASE_ID))

    def test_ref_change_still_invalidates_cache(self):
        """Git-ref invalidation remains compatible with the new fingerprint."""
        self.create_task(counter_value=BASE_ID - 1)
        base = self.codes_for(BASE_ID)
        self.git(["branch", f"{BASE_ID}-issue-collision"])
        after = self.codes_for(BASE_ID)
        # Re-scanning after the ref change adds the duplicate-id finding.
        self.assertEqual(after - base, {("GUARD_DUPLICATE_ID", BASE_ID)})
        self.assertEqual(base - after, set())


class TestGuardIntegration(GuardTestBase):
    """Git hooks and the hammer dispatcher."""

    def test_hooks_install_into_common_dir_from_worktree(self):
        self.create_task(counter_value=BASE_ID - 1)
        branch = f"{BASE_ID}-PROGRESSING"
        result = self.run_tasks(["mount", str(BASE_ID)])
        self.assertEqual(result.returncode, 0, result.stdout)
        worktree_path = os.path.join(self.dev_repo_dir, ".task-worktrees", branch)
        result = subprocess.run(
            [
                "python3",
                os.path.join(self.repo_path, "hammer"),
                "tasks",
                "--dev",
                "init-hooks",
            ],
            cwd=worktree_path,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        # .git is a file inside a worktree: hooks must land in the COMMON dir
        self.assertTrue(os.path.isfile(os.path.join(worktree_path, ".git")))
        self.assertTrue(
            os.path.isfile(
                os.path.join(self.dev_repo_dir, ".git", "hooks", "pre-commit")
            )
        )

    def test_guard_cli_is_reachable_via_hammer(self):
        result = subprocess.run(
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
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_guard_hooks_install_writes_wrappers(self):
        result = self.run_guard(["hooks", "--install"])
        self.assertEqual(result.returncode, 0, result.stderr)
        hook = os.path.join(self.repo_path, ".git", "hooks", "pre-commit")
        self.assertTrue(os.path.isfile(hook))
        with open(hook) as handle:
            self.assertIn("guard check --branch", handle.read())


class TestGuardRefs(GuardTestBase):
    """Local vs remote ref identity (task 249).

    `_live_refs` used to key its dict by short ref name, so `refs/heads/X` and
    `refs/remotes/origin/X` collided and the remote entry overwrote the local
    branch. Every promoted task whose branch had been pushed was then rejected
    with `GUARD_BRANCH_MISSING` — the guard was reading its own wrong cache,
    not git. These tests pin both the root cause and the symptom.
    """

    def _engine(self):
        return load_guard_engine().GuardEngine(
            repo_root=self.dev_repo_dir,
            tasks_path=self.dev_tasks_dir,
            dev=True,
            cwd=self.dev_repo_dir,
        )

    def _push_twin(self, branch):
        """Record a remote twin of `branch` without a network remote."""
        sha = self.git(["rev-parse", branch]).stdout.strip()
        self.git(["update-ref", f"refs/remotes/origin/{branch}", sha])
        return sha

    def test_remote_twin_does_not_hide_local_branch(self):
        branch = f"{BASE_ID}-task-pushed"
        self.git(["branch", branch])
        sha = self._push_twin(branch)

        refs = self._engine()._live_refs()

        self.assertEqual(refs[branch], (sha, "branch"), "local branch row vanished")
        self.assertEqual(refs.get(f"origin/{branch}"), (sha, "remote"))

    def test_current_branch_keeps_local_kind(self):
        # `main` exists locally AND on origin: it must not be clobbered.
        refs = self._engine()._live_refs()
        self.assertEqual(refs["main"][1], "branch", "main lost its local identity")

    def test_refs_table_holds_local_and_remote_rows(self):
        branch = f"{BASE_ID}-task-pushed"
        self.git(["branch", branch])
        self._push_twin(branch)

        engine = self._engine()
        engine.rebuild()  # refresh from scratch: no stale rows survive

        conn = engine.connect()
        try:
            local = conn.execute(
                "SELECT kind FROM refs WHERE refname=?", (branch,)
            ).fetchall()
            remote = conn.execute(
                "SELECT kind FROM refs WHERE refname=?", (f"origin/{branch}",)
            ).fetchall()
        finally:
            conn.close()

        self.assertEqual([row[0] for row in local], ["branch"])
        self.assertEqual([row[0] for row in remote], ["remote"])

    def test_promoted_task_with_pushed_branch_is_not_rejected(self):
        """The symptom: DONE must not fail just because the branch was pushed."""
        self.create_task(counter_value=BASE_ID - 1)
        branch = self._find_folder(BASE_ID, "backlog")
        self.git(["branch", branch])
        self._push_twin(branch)

        findings = self._engine().verdict(BASE_ID, "STAGING", "DONE", branch)
        codes = {f["code"] for f in findings}
        self.assertNotIn("GUARD_BRANCH_MISSING", codes)


class TestGuardStrictness(GuardTestBase):
    """The guard assesses only: no warning tier, no escape hatches.

    Every finding blocks. Nothing downgrades a verdict — not config, not dev
    mode, not a per-code exemption. The guard never repairs, renames, or
    deletes anything; repair belongs to `hammer doctor`.
    """

    GUARD_CODES: ClassVar[list[str]] = [
        "GUARD_DUPLICATE_ID",
        "GUARD_DUPLICATE_REMOTE_ID",
        "GUARD_STATE_DUPLICATE",
        "GUARD_BRANCH_NONCONFORMANT",
        "GUARD_BRANCH_MISSING",
        "GUARD_REMOTE_DIVERGENCE",
        "GUARD_WORKTREE_ORPHAN",
        "GUARD_WORKTREE_MISSING",
        "GUARD_UNAVAILABLE",
    ]

    def _engine(self):
        return load_guard_engine().GuardEngine(
            repo_root=self.dev_repo_dir,
            tasks_path=self.dev_tasks_dir,
            dev=True,
            cwd=self.dev_repo_dir,
        )

    def test_no_warning_tier_exists(self):
        """The WARN severity and per-code exemption must be gone."""
        module = load_guard_engine()
        self.assertFalse(hasattr(module, "SEVERITY_WARN"), "WARN severity still exists")
        self.assertFalse(
            hasattr(module, "WARN_CODES"), "per-code exemption still exists"
        )

    def test_severity_for_is_always_reject(self):
        module = load_guard_engine()
        engine = self._engine()
        for code in self.GUARD_CODES:
            self.assertEqual(
                engine._severity_for(code),
                module.SEVERITY_REJECT,
                f"{code} can be downgraded",
            )

    def test_no_enforce_or_fail_open_switches(self):
        """The two kill switches must not exist on the engine."""
        engine = self._engine()
        self.assertFalse(hasattr(engine, "enforce"), "guard.enforce still present")
        self.assertFalse(hasattr(engine, "fail_open"), "guard.fail_open still present")

    def test_all_guard_codes_have_error_messages(self):
        """A rejecting code must never surface as 'Unknown error'."""
        with open(os.path.join(os.getcwd(), "data", "errors.json")) as handle:
            errors = json.load(handle)
        with open(os.path.join(os.getcwd(), "data", "hints.json")) as handle:
            hints = json.load(handle)
        for code in self.GUARD_CODES:
            self.assertIn(code, errors, f"{code} missing from errors.json")
            self.assertIn(code, hints, f"{code} missing from hints.json")

    def test_guard_never_mutates_the_repo(self):
        """Assessment only: no ref, worktree, or folder changes."""
        self.create_task(counter_value=BASE_ID - 1)
        before_refs = self.git(["for-each-ref", "--format=%(refname)"]).stdout
        before_worktrees = self.git(["worktree", "list", "--porcelain"]).stdout

        self.run_guard(["scan", "--dev"])
        self.run_guard(["check", str(BASE_ID), "--to", "TESTING", "--dev"])

        # The disposable cache DB is the only thing guard may write.
        self.assertEqual(
            before_refs,
            self.git(["for-each-ref", "--format=%(refname)"]).stdout,
            "guard changed refs",
        )
        self.assertEqual(
            before_worktrees,
            self.git(["worktree", "list", "--porcelain"]).stdout,
            "guard changed worktrees",
        )


if __name__ == "__main__":
    unittest.main()
