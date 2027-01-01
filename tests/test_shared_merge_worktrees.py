"""Regression coverage for task 653: shared pipeline merges.

Every provisioning and default-branch merge resolves to an explicitly owned
dedicated worktree under .task-worktrees/, never silently falling back to the
main checkout. Missing shared targets are created idempotently under the store
lock, tracked target dirt is reported before expensive validation, and
unrelated changes in any checkout are preserved byte-for-byte.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from tasks_ai.cli_errors import PipelineDirtyTarget  # noqa: E402,RUF100
from tasks_ai.context import ProjectContext  # noqa: E402,RUF100
from tasks_ai.git_service import GitService  # noqa: E402,RUF100
from tasks_ai.pipeline import PipelineError, PipelineService  # noqa: E402,RUF100
from tasks_ai.utils import store_lock  # noqa: E402,RUF100

REPO_SCRIPT = PROJECT_ROOT / "repo.py"


def git_env():
    env = dict(os.environ)
    env["GIT_CONFIG_COUNT"] = "1"
    env["GIT_CONFIG_KEY_0"] = "maintenance.auto"
    env["GIT_CONFIG_VALUE_0"] = "false"
    return env


def git(*args, cwd=None, check=True):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
        env=git_env(),
    )
    if check and result.returncode:
        raise AssertionError(
            f"git {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    return result


def write(path, content):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


class SharedWorktreeServiceTests(unittest.TestCase):
    """Direct tests of WorktreeManager shared-target ownership."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(self.repo)
        self.prev_cwd = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.prev_cwd)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "t@example.com", cwd=self.repo)
        git("config", "user.name", "T", cwd=self.repo)
        write(os.path.join(self.repo, "README.md"), "base\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)
        os.makedirs(os.path.join(self.repo, ".tasks"), exist_ok=True)
        self.context = ProjectContext()
        self.assertEqual(self.context.main_repo_root, self.repo)
        self.service = GitService(self.context)
        self.manager = self.service.worktrees

    def test_main_checkout_is_never_the_shared_target(self):
        """get_shared_worktree must not resolve main to the arbitrary shared checkout."""
        self.assertIsNone(self.manager.get_shared_worktree("main"))

    def test_shared_worktree_creation_is_idempotent(self):
        first = self.manager.create_shared_worktree("provisioning")
        second = self.manager.create_shared_worktree("provisioning")
        self.assertIsNotNone(first)
        self.assertEqual(first, second)
        self.assertEqual(
            os.path.join(self.repo, ".task-worktrees", "provisioning"), first
        )
        branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=first).stdout.strip()
        self.assertEqual("provisioning", branch)
        # A second creation is a pure no-op: the worktree stays untouched.
        before = git("rev-parse", "HEAD", cwd=first).stdout.strip()
        self.manager.create_shared_worktree("provisioning")
        self.assertEqual(before, git("rev-parse", "HEAD", cwd=first).stdout.strip())

    def test_missing_shared_target_bootstraps_its_branch(self):
        self.assertIsNone(self.manager.get_shared_worktree("provisioning"))
        wt = self.manager.create_shared_worktree("provisioning", base_ref="main")
        self.assertTrue(
            git(
                "merge-base", "--is-ancestor", "main", "provisioning", cwd=self.repo
            ).returncode
            == 0
        )
        self.assertEqual(
            "provisioning",
            git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip(),
        )

    def test_shared_worktree_dirty_paths_are_tracked_only(self):
        wt = self.manager.create_shared_worktree("provisioning")
        write(os.path.join(wt, "README.md"), "base\ndirty work\n")
        write(os.path.join(wt, "scratch.txt"), "never committed\n")
        dirty = self.manager.shared_worktree_dirty_paths("provisioning")
        self.assertEqual(["README.md"], dirty)
        # Untracked files never block and are left untouched.
        with open(os.path.join(wt, "scratch.txt"), encoding="utf-8") as handle:
            self.assertEqual("never committed\n", handle.read())

    def test_failed_creation_leaves_no_partial_checkout_or_stale_lock(self):
        git("branch", "provisioning", cwd=self.repo)
        original = self.service.run

        def failing_run(args, cwd=None, **kwargs):
            if isinstance(args, list) and args[:2] == ["worktree", "add"]:
                return subprocess.CompletedProcess(
                    list(args), 1, "", "worktree add failed"
                )
            return original(args, cwd=cwd, **kwargs)

        self.service.run = failing_run
        try:
            result = self.manager.create_shared_worktree("provisioning")
        finally:
            self.service.run = original
        self.assertIsNone(result)
        self.assertFalse(
            os.path.exists(os.path.join(self.repo, ".task-worktrees", "provisioning"))
        )
        # The store lock is released: re-acquiring it in this thread works.
        with store_lock(self.context):
            pass

    def test_concurrent_creation_claims_the_target_once(self):
        git("branch", "provisioning", cwd=self.repo)
        results = []

        def create(_):
            results.append(self.manager.create_shared_worktree("provisioning"))

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(create, range(16)))
        paths = [path for path in results if path]
        self.assertTrue(paths, "no creation succeeded")
        self.assertTrue(all(path == paths[0] for path in paths))
        self.assertTrue(os.path.isdir(paths[0]))

    def test_dirty_provisioning_blocks_merge_pr_into_provisioning(self):
        git("branch", "provisioning", cwd=self.repo)
        git("branch", "9001-PR", cwd=self.repo)
        git("checkout", "9001-PR", cwd=self.repo)
        write(os.path.join(self.repo, "pr.txt"), "pr\n")
        git("add", "pr.txt", cwd=self.repo)
        git("commit", "-m", "pr", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)

        wt = self.manager.ensure_shared_worktree("provisioning")
        self.assertIsNotNone(wt)

        write(os.path.join(wt, "README.md"), "base\ndirty work\n")
        provisioning_before = git(
            "rev-parse", "provisioning", cwd=self.repo
        ).stdout.strip()
        main_branch_before = git(
            "rev-parse", "--abbrev-ref", "HEAD", cwd=self.repo
        ).stdout.strip()

        with self.assertRaises(PipelineDirtyTarget) as caught:
            self.service.merge_pr_into_provisioning("9001-PR")
        self.assertEqual("provisioning", caught.exception.branch)
        self.assertIn("README.md", caught.exception.paths)

        # No merge commit, no checkout swaps, dirty work preserved byte-for-byte.
        self.assertEqual(
            provisioning_before,
            git("rev-parse", "provisioning", cwd=self.repo).stdout.strip(),
        )
        self.assertEqual(
            main_branch_before,
            git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.repo).stdout.strip(),
        )
        with open(os.path.join(wt, "README.md"), encoding="utf-8") as handle:
            self.assertEqual("base\ndirty work\n", handle.read())

    def test_clean_provisioning_merge_completes(self):
        git("branch", "provisioning", cwd=self.repo)
        git("branch", "9001-PR", cwd=self.repo)
        git("checkout", "9001-PR", cwd=self.repo)
        write(os.path.join(self.repo, "pr.txt"), "pr\n")
        git("add", "pr.txt", cwd=self.repo)
        git("commit", "-m", "pr", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)

        result = self.service.merge_pr_into_provisioning("9001-PR")
        self.assertTrue(result["created_commit"])
        self.assertEqual(
            0,
            git(
                "merge-base", "--is-ancestor", "9001-PR", "provisioning", cwd=self.repo
            ).returncode,
        )


class RepoSharedMergeTests(unittest.TestCase):
    """End-to-end tests of `hammer repo merge`/`sync` against shared targets."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.remote = os.path.join(self.tmp.name, "remote.git")
        self.repo = os.path.join(self.tmp.name, "repo")
        git("init", "--bare", self.remote)
        seed = os.path.join(self.tmp.name, "seed")
        os.makedirs(seed)
        git("init", "-b", "main", cwd=seed)
        git("config", "user.email", "t@example.com", cwd=seed)
        git("config", "user.name", "T", cwd=seed)
        write(os.path.join(seed, "README.md"), "base\n")
        git("add", "README.md", cwd=seed)
        git("commit", "-m", "base", cwd=seed)
        git("remote", "add", "origin", self.remote, cwd=seed)
        git("push", "-u", "origin", "main", cwd=seed)
        git("clone", self.remote, self.repo, cwd=self.tmp.name)
        git("config", "user.email", "t@example.com", cwd=self.repo)
        git("config", "user.name", "T", cwd=self.repo)
        os.makedirs(os.path.join(self.repo, ".tasks"), exist_ok=True)
        write(os.path.join(self.repo, ".tasks", "config.yaml"), "{}")

    def run_repo(self, *args):
        return subprocess.run(
            [sys.executable, str(REPO_SCRIPT), *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_sync_creates_dedicated_worktrees_and_advances_default_branch(self):
        git("checkout", "-b", "provisioning", cwd=self.repo)
        write(os.path.join(self.repo, "feature.txt"), "feature\n")
        git("add", "feature.txt", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        main_before = git("rev-parse", "main", cwd=self.repo).stdout.strip()

        synced = self.run_repo("sync", "-y")
        self.assertEqual(0, synced.returncode, synced.stdout + synced.stderr)

        # main was advanced through its own checkout (a dedicated
        # .task-worktrees/main cannot coexist with a main checkout sitting on
        # main, so the default branch's canonical checkout is used explicitly).
        self.assertEqual(
            "main",
            git("rev-parse", "--abbrev-ref", "HEAD", cwd=self.repo).stdout.strip(),
        )
        self.assertNotEqual(
            main_before, git("rev-parse", "main", cwd=self.repo).stdout.strip()
        )
        self.assertEqual(
            0,
            git(
                "merge-base", "--is-ancestor", "provisioning", "main", cwd=self.repo
            ).returncode,
        )

    def test_dirty_shared_target_fails_before_merge_and_preserves_changes(self):
        git("branch", "feature-branch", cwd=self.repo)
        git("checkout", "feature-branch", cwd=self.repo)
        write(os.path.join(self.repo, "feature.txt"), "feature\n")
        git("add", "feature.txt", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("branch", "provisioning", "main", cwd=self.repo)

        merged = self.run_repo("merge", "feature-branch", "provisioning", "-y")
        self.assertEqual(0, merged.returncode, merged.stdout + merged.stderr)

        # Dirty the shared target with a tracked change.
        provisioning_wt = os.path.join(self.repo, ".task-worktrees", "provisioning")
        write(os.path.join(provisioning_wt, "README.md"), "base\ndirty work\n")

        before = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()

        merged = self.run_repo("merge", "feature-branch", "provisioning", "-y")
        self.assertNotEqual(0, merged.returncode)
        combined = merged.stdout + merged.stderr
        self.assertIn("tracked local changes", combined)
        self.assertIn("README.md", combined)
        self.assertEqual(
            before, git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()
        )
        with open(
            os.path.join(provisioning_wt, "README.md"), encoding="utf-8"
        ) as handle:
            self.assertEqual("base\ndirty work\n", handle.read())

    def test_unrelated_main_checkout_changes_are_never_committed(self):
        git("branch", "feature-branch", cwd=self.repo)
        git("checkout", "feature-branch", cwd=self.repo)
        write(os.path.join(self.repo, "feature.txt"), "feature\n")
        git("add", "feature.txt", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git("branch", "provisioning", "main", cwd=self.repo)

        # Unrelated tracked work sitting in the shared main checkout.
        write(os.path.join(self.repo, "unrelated.txt"), "unrelated work\n")
        main_status_before = git("status", "--porcelain", cwd=self.repo).stdout

        merged = self.run_repo("merge", "feature-branch", "provisioning", "-y")
        self.assertEqual(0, merged.returncode, merged.stdout + merged.stderr)

        # The unrelated change is still there, uncommitted, byte-for-byte.
        # (The new .task-worktrees/ entry is the untracked provisioning
        # worktree directory itself, not a change to the checkout.)
        def without_worktrees(status):
            return "\n".join(
                line for line in status.splitlines() if ".task-worktrees" not in line
            )

        self.assertEqual(
            without_worktrees(main_status_before),
            without_worktrees(git("status", "--porcelain", cwd=self.repo).stdout),
        )
        with open(os.path.join(self.repo, "unrelated.txt"), encoding="utf-8") as handle:
            self.assertEqual("unrelated work\n", handle.read())


class FakeCLI:
    """Minimal stand-in for TasksCLI used by validate_pr_exit unit tests."""

    def __init__(self, git_service, context):
        self.git = git_service
        self.context = context
        self.dev = False
        self.run_tool_called = False
        self.tasks_path = os.path.join(context.main_repo_root, ".tasks")

    def run_tool(self, *args, **kwargs):
        self.run_tool_called = True
        return SimpleNamespace(returncode=0)

    def _atomic_write(self, path, task):
        pass


class ValidatePrExitPreflightTests(unittest.TestCase):
    """Dirty shared target must fail before the expensive validation suite."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.remote = os.path.join(self.tmp.name, "remote.git")
        self.repo = os.path.join(self.tmp.name, "repo")
        git("init", "--bare", self.remote)
        seed = os.path.join(self.tmp.name, "seed")
        os.makedirs(seed)
        git("init", "-b", "main", cwd=seed)
        git("config", "user.email", "t@example.com", cwd=seed)
        git("config", "user.name", "T", cwd=seed)
        write(os.path.join(seed, "README.md"), "base\n")
        git("add", "README.md", cwd=seed)
        git("commit", "-m", "base", cwd=seed)
        git("remote", "add", "origin", self.remote, cwd=seed)
        git("push", "-u", "origin", "main", cwd=seed)
        git("clone", self.remote, self.repo, cwd=self.tmp.name)
        git("config", "user.email", "t@example.com", cwd=self.repo)
        git("config", "user.name", "T", cwd=self.repo)
        os.makedirs(os.path.join(self.repo, ".tasks"), exist_ok=True)
        write(os.path.join(self.repo, ".tasks", "config.yaml"), "{}")
        self.prev_cwd = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.prev_cwd)
        self.context = ProjectContext()
        self.service = GitService(self.context)

    def _task_record(self, task_id):
        task_dir = os.path.join(self.repo, ".tasks", "pr", f"{task_id}-task-example")
        os.makedirs(task_dir)
        write(
            os.path.join(task_dir, "meta.json"),
            json.dumps(
                {
                    "Id": task_id,
                    "Ti": "Example",
                    "Ty": "task",
                    "St": "PR",
                    "Br": f"{task_id}-PR",
                    "Bl": [],
                    "Pr": 1,
                    "Rv": 2,
                    "Tp": False,
                }
            ),
        )
        # A promoted task always has a mounted worktree; validation runs in it.
        self.service.worktrees.create_task_worktree(
            task_id, f"{task_id}-PR", base_ref="main"
        )
        return task_dir

    def test_dirty_provisioning_fails_before_expensive_validation(self):
        task_id = 9003
        task_path = self._task_record(task_id)
        git("branch", "provisioning", "main", cwd=self.repo)

        cli = FakeCLI(self.service, self.context)
        provisioning_wt = self.service.worktrees.ensure_shared_worktree("provisioning")
        self.assertIsNotNone(provisioning_wt)
        write(os.path.join(provisioning_wt, "README.md"), "base\ndirty work\n")

        task = SimpleNamespace(
            metadata={
                "Id": task_id,
                "Br": f"{task_id}-PR",
                "Tp": False,
                "TpBase": "",
            },
            parts={},
        )

        with self.assertRaises(PipelineError) as caught:
            PipelineService(self.service).validate_pr_exit(cli, task, task_path)
        self.assertEqual("DIRTY_MERGE_TARGET", caught.exception.code)
        self.assertFalse(cli.run_tool_called, "expensive validation must not start")

    def test_clean_provisioning_reaches_expensive_validation(self):
        task_id = 9004
        task_path = self._task_record(task_id)
        git("branch", "provisioning", "main", cwd=self.repo)

        cli = FakeCLI(self.service, self.context)
        self.service.worktrees.ensure_shared_worktree("provisioning")

        task = SimpleNamespace(
            metadata={
                "Id": task_id,
                "Br": f"{task_id}-PR",
                "Tp": False,
                "TpBase": "",
            },
            parts={},
        )

        # Approval is not set, so the gate stops after validation -- the point
        # of the test is that the preflight passed and validation started.
        try:
            PipelineService(self.service).validate_pr_exit(cli, task, task_path)
        except PipelineError as caught:
            self.assertEqual("PR_APPROVAL_REQUIRED", caught.code)
        self.assertTrue(cli.run_tool_called, "clean target must reach validation")


class DoctorSharedWorktreeTests(unittest.TestCase):
    """doctor output stays synchronized with shared worktree dir/branch/path."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "t@example.com", cwd=self.repo)
        git("config", "user.name", "T", cwd=self.repo)
        write(os.path.join(self.repo, "README.md"), "base\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)
        os.makedirs(os.path.join(self.repo, ".tasks"), exist_ok=True)
        self.prev_cwd = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.prev_cwd)
        self.context = ProjectContext()
        self.service = GitService(self.context)

    def test_doctor_reports_no_inconsistency_for_consistent_shared_worktrees(self):
        self.service.worktrees.create_shared_worktree("provisioning")
        self.service.worktrees.create_shared_worktree("main")

        from tasks_ai.messages import MessageRegistry

        cli = SimpleNamespace(
            context=self.context,
            dev=False,
            tasks_path=os.path.join(self.repo, ".tasks"),
            git=self.service,
            messages=MessageRegistry(),
        )

        def log(message):
            pass

        def error(*args, **kwargs):
            raise AssertionError(f"doctor errored: {args} {kwargs}")

        cli.log = log
        cli.error = error
        from tasks_ai.commands import doctor

        # doctor.run calls cli.finish; capture instead.
        finished = {}

        def finish(data=None):
            finished["data"] = data

        cli.finish = finish
        doctor.run(cli, fix=False)
        shared_bugs = [
            b
            for b in finished["data"]["bugs"]
            if b["id"].startswith("shared-worktree-")
        ]
        self.assertEqual([], shared_bugs)


if __name__ == "__main__":
    unittest.main()
