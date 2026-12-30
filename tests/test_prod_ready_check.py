import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from tasks_ai.cli_errors import PipelineMergeConflict, PipelinePushError
from tasks_ai.commands.move import move_logic
from tasks_ai.file_manager import FM
from tasks_ai.git_service import GitService
from tasks_ai.hooks import HookRegistry, PipelineHook
from tasks_ai.pipeline_hooks import ProdReadyCheckHook
from tasks_ai.validation import Validation


def git(*args, cwd, check=True):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result


class FakeCLI:
    def __init__(self, git_service, fail_checks=False, during_validation=None):
        self.dev = False
        self.as_json = False
        self.git = git_service
        self.context = git_service.context
        self.tasks_path = git_service.context.tasks_path
        self.fail_checks = fail_checks
        self.during_validation = during_validation
        self.validations = []
        self.next_steps = []
        self.logs = []

    def run_tool(self, tool_name=None, fix=False, cwd=None, script_path=None):
        self.validations.append(
            (
                tool_name,
                cwd,
                os.path.exists(cwd),
                script_path,
                os.path.exists(script_path) if script_path else False,
            )
        )
        if self.during_validation:
            self.during_validation()
        return subprocess.CompletedProcess(
            args=["check.py", tool_name or "all"],
            returncode=1 if self.fail_checks else 0,
            stdout="",
            stderr="injected failure" if self.fail_checks else "",
        )

    def next_step(self, code, **kwargs):
        self.next_steps.append((code, kwargs))
        raise RuntimeError(code)

    def error(self, code, **kwargs):
        raise RuntimeError(code)

    def log(self, message):
        self.logs.append(message)


class ProdReadyCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="prod_ready_check_")
        self.remote = os.path.join(self.root, "remote.git")
        self.seed = os.path.join(self.root, "seed")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.seed)
        git("init", "-b", "main", cwd=self.seed)
        git("config", "user.email", "test@example.com", cwd=self.seed)
        git("config", "user.name", "Test User", cwd=self.seed)
        with open(os.path.join(self.seed, "README.md"), "w", encoding="utf-8") as f:
            f.write("base\n")
        with open(os.path.join(self.seed, "check.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        with open(os.path.join(self.seed, "AGENTS.md"), "w", encoding="utf-8") as f:
            f.write("base agents\n")
        with open(
            os.path.join(self.seed, "pyproject.toml"), "w", encoding="utf-8"
        ) as f:
            f.write(
                '[tool.tasks_ai.repo]\ndefault_branch_commit_paths = ["AGENTS.md"]\n'
            )
        git(
            "add", "README.md", "check.py", "AGENTS.md", "pyproject.toml", cwd=self.seed
        )
        git("commit", "-m", "base", cwd=self.seed)
        git("init", "--bare", self.remote, cwd=self.seed)
        git("remote", "add", "origin", self.remote, cwd=self.seed)
        git("push", "-u", "origin", "main", cwd=self.seed)
        git("clone", self.remote, self.repo, cwd=self.root)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        context = SimpleNamespace(
            repo_root=self.repo,
            main_repo_root=self.repo,
            tasks_path=os.path.join(self.repo, ".tasks"),
            dev=False,
        )
        self.git = GitService(context)
        self.task = SimpleNamespace(metadata={"Id": 499}, parts={})

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def add_provisioning_change(self):
        git("checkout", "-b", "provisioning", cwd=self.repo)
        with open(os.path.join(self.repo, "feature.txt"), "w", encoding="utf-8") as f:
            f.write("feature\n")
        git("add", "feature.txt", cwd=self.repo)
        git("commit", "-m", "feature", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)

    def temp_worktrees(self):
        result = git("worktree", "list", "--porcelain", cwd=self.repo)
        return {
            line.removeprefix("worktree ")
            for line in result.stdout.splitlines()
            if line.startswith("worktree ")
        }

    def test_check_worktree_uses_source_repo_node_modules(self):
        self.add_provisioning_change()
        source_modules = os.path.join(self.repo, "node_modules")
        os.makedirs(source_modules)
        with open(os.path.join(source_modules, "marker"), "w", encoding="utf-8") as f:
            f.write("source dependencies\n")
        observed = {}

        def during_validation():
            worktree = cli.validations[-1][1]
            link = os.path.join(worktree, "node_modules")
            observed["is_symlink"] = os.path.islink(link)
            observed["target"] = os.path.realpath(link)
            observed["ignored"] = (
                git(
                    "check-ignore",
                    "--quiet",
                    "node_modules",
                    cwd=worktree,
                    check=False,
                ).returncode
                == 0
            )

        cli = FakeCLI(self.git, during_validation=during_validation)
        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        self.assertTrue(observed["is_symlink"])
        self.assertEqual(os.path.realpath(source_modules), observed["target"])
        self.assertTrue(observed["ignored"])
        self.assertTrue(
            any("Prod check dependencies:" in message for message in cli.logs),
            cli.logs,
        )

    def test_tasks_gitlink_conflict_is_resolved_from_target_side(self):
        pointer_base = "1" * 40
        pointer_target = "2" * 40
        tasks_path = os.path.join(self.repo, ".tasks")
        os.makedirs(tasks_path)
        git("init", "-b", "tasks", cwd=tasks_path)
        git("config", "user.email", "test@example.com", cwd=tasks_path)
        git("config", "user.name", "Test User", cwd=tasks_path)
        with open(os.path.join(tasks_path, "store.txt"), "w", encoding="utf-8") as f:
            f.write("store\n")
        git("add", "store.txt", cwd=tasks_path)
        git("commit", "-m", "store", cwd=tasks_path)
        tasks_head = git("rev-parse", "HEAD", cwd=tasks_path).stdout.strip()
        git(
            "update-index",
            "--add",
            "--cacheinfo",
            f"160000,{pointer_base},.tasks",
            cwd=self.repo,
        )
        git("commit", "-m", "track task store", cwd=self.repo)
        git("push", "origin", "main", cwd=self.repo)
        git("checkout", "-b", "provisioning", cwd=self.repo)
        git("rm", "--cached", ".tasks", cwd=self.repo)
        git("commit", "-m", "delete task store pointer", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        git(
            "update-index",
            "--add",
            "--cacheinfo",
            f"160000,{pointer_target},.tasks",
            cwd=self.repo,
        )
        git("commit", "-m", "move target task store pointer", cwd=self.repo)
        git("push", "origin", "main", cwd=self.repo)
        cli = FakeCLI(self.git)

        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        self.assertEqual(1, len(cli.validations))
        self.assertEqual(
            pointer_target,
            git(
                "rev-parse",
                "main:.tasks",
                cwd=self.repo,
            ).stdout.strip(),
        )
        self.assertEqual(
            tasks_head,
            git("rev-parse", "HEAD", cwd=tasks_path).stdout.strip(),
        )
        self.assertEqual(
            " M .tasks\n",
            git("status", "--porcelain", cwd=self.repo).stdout,
        )
        self.assertTrue(
            any("resolved .tasks gitlink conflict" in message for message in cli.logs),
            cli.logs,
        )

    def test_source_conflict_still_fails_closed(self):
        self.add_provisioning_change()
        git("checkout", "provisioning", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("provisioning version\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "conflicting source", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("main version\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "conflicting target", cwd=self.repo)
        git("push", "origin", "main", cwd=self.repo)

        with self.assertRaises(RuntimeError) as caught:
            ProdReadyCheckHook().execute(
                FakeCLI(self.git), self.task, "PROVISIONING", "DONE", "/tmp/task"
            )

        self.assertEqual("PROD_CHECK_FAILED", caught.exception.args[0])

    def test_red_check_leaves_main_and_worktrees_unchanged(self):
        self.add_provisioning_change()
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        cli = FakeCLI(self.git, fail_checks=True)

        with self.assertRaises(RuntimeError):
            ProdReadyCheckHook().execute(
                cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
            )

        self.assertEqual(before, git("rev-parse", "main", cwd=self.repo).stdout.strip())
        self.assertEqual(
            before,
            git("rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )
        self.assertEqual(1, len(cli.validations))
        self.assertTrue(cli.validations[0][2])
        self.assertTrue(cli.validations[0][4])
        self.assertFalse(
            any("hammer-prod-check-" in path for path in self.temp_worktrees())
        )

    def test_remote_main_change_during_check_fails_closed(self):
        self.add_provisioning_change()
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        other = os.path.join(self.root, "other")

        def advance_remote():
            git("clone", self.remote, other, cwd=self.root)
            git("config", "user.email", "other@example.com", cwd=other)
            git("config", "user.name", "Other User", cwd=other)
            with open(
                os.path.join(other, "concurrent.txt"), "w", encoding="utf-8"
            ) as f:
                f.write("concurrent\n")
            git("add", "concurrent.txt", cwd=other)
            git("commit", "-m", "concurrent main", cwd=other)
            git("push", "origin", "main", cwd=other)

        cli = FakeCLI(self.git, during_validation=advance_remote)

        with self.assertRaises(RuntimeError):
            ProdReadyCheckHook().execute(
                cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
            )

        self.assertEqual(before, git("rev-parse", "main", cwd=self.repo).stdout.strip())
        self.assertNotEqual(
            before,
            git("rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )
        self.assertFalse(
            any("hammer-prod-check-" in path for path in self.temp_worktrees())
        )

    def test_green_check_advances_main_by_one_merge_and_pushes(self):
        self.add_provisioning_change()
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        cli = FakeCLI(self.git)

        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        after = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        self.assertNotEqual(before, after)
        self.assertEqual(
            "1",
            git(
                "rev-list",
                "--first-parent",
                "--count",
                f"{before}..{after}",
                cwd=self.repo,
            ).stdout.strip(),
        )
        self.assertEqual(
            "1",
            git(
                "rev-list",
                "--count",
                "--merges",
                f"{before}..{after}",
                cwd=self.repo,
            ).stdout.strip(),
        )
        parents = (
            git("rev-list", "--parents", "-n", "1", after, cwd=self.repo)
            .stdout.strip()
            .split()
        )
        self.assertEqual(3, len(parents))
        self.assertEqual(
            after, git("rev-parse", "origin/main", cwd=self.repo).stdout.strip()
        )
        self.assertFalse(
            any("hammer-prod-check-" in path for path in self.temp_worktrees())
        )

    def test_dirty_non_whitelisted_shared_target_fails_closed(self):
        self.add_provisioning_change()
        dirty_path = os.path.join(self.repo, "README.md")
        original = b"base\nlocal work\n"
        with open(dirty_path, "wb") as f:
            f.write(original)
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()

        with self.assertRaises(RuntimeError) as caught:
            ProdReadyCheckHook().execute(
                FakeCLI(self.git), self.task, "PROVISIONING", "DONE", "/tmp/task"
            )

        self.assertEqual("LOCAL_CHANGES_PRESENT", caught.exception.args[0])
        self.assertEqual(before, git("rev-parse", "main", cwd=self.repo).stdout.strip())
        with open(dirty_path, "rb") as f:
            self.assertEqual(original, f.read())
        self.assertEqual(
            " M README.md\n",
            git("status", "--porcelain", "--untracked-files=no", cwd=self.repo).stdout,
        )

    def test_dirty_whitelisted_shared_target_preserves_user_bytes(self):
        self.add_provisioning_change()
        dirty_path = os.path.join(self.repo, "AGENTS.md")
        original = b"base agents\nlocal work\n"
        with open(dirty_path, "wb") as f:
            f.write(original)

        ProdReadyCheckHook().execute(
            FakeCLI(self.git), self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        with open(dirty_path, "rb") as f:
            self.assertEqual(original, f.read())
        self.assertEqual(
            " M AGENTS.md\n",
            git("status", "--porcelain", "--untracked-files=no", cwd=self.repo).stdout,
        )
        self.assertEqual(
            "base agents\n",
            git("show", "main:AGENTS.md", cwd=self.repo).stdout,
        )
        self.assertNotEqual(
            git("rev-parse", "main^", cwd=self.repo).stdout.strip(),
            git("rev-parse", "main", cwd=self.repo).stdout.strip(),
        )

    def test_incoming_whitelist_allows_first_promotion_with_protected_dirt(self):
        with open(
            os.path.join(self.repo, "pyproject.toml"), "w", encoding="utf-8"
        ) as f:
            f.write("[tool.ruff]\n")
        git("add", "pyproject.toml", cwd=self.repo)
        git("commit", "-m", "remove bootstrap config", cwd=self.repo)
        git("push", "origin", "main", cwd=self.repo)
        self.add_provisioning_change()
        git("checkout", "provisioning", cwd=self.repo)
        with open(
            os.path.join(self.repo, "pyproject.toml"), "w", encoding="utf-8"
        ) as f:
            f.write(
                '[tool.tasks_ai.repo]\ndefault_branch_commit_paths = ["AGENTS.md"]\n'
            )
        git("add", "pyproject.toml", cwd=self.repo)
        git("commit", "-m", "configure whitelist", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        dirty_path = os.path.join(self.repo, "AGENTS.md")
        original = b"base agents\nprotected local work\n"
        with open(dirty_path, "wb") as f:
            f.write(original)

        ProdReadyCheckHook().execute(
            FakeCLI(self.git), self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        with open(dirty_path, "rb") as f:
            self.assertEqual(original, f.read())
        self.assertEqual(
            " M AGENTS.md\n",
            git("status", "--porcelain", "--untracked-files=no", cwd=self.repo).stdout,
        )
        self.assertEqual(
            "base agents\n",
            git("show", "main:AGENTS.md", cwd=self.repo).stdout,
        )
        self.assertIn(
            "default_branch_commit_paths",
            git("show", "main:pyproject.toml", cwd=self.repo).stdout,
        )

    def test_dirty_overlapping_shared_target_fails_before_history_change(self):
        self.add_provisioning_change()
        git("checkout", "provisioning", cwd=self.repo)
        with open(os.path.join(self.repo, "AGENTS.md"), "a") as f:
            f.write("provisioning change\n")
        git("add", "AGENTS.md", cwd=self.repo)
        git("commit", "-m", "overlap", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        dirty_path = os.path.join(self.repo, "AGENTS.md")
        original = b"base agents\nlocal work\n"
        with open(dirty_path, "wb") as f:
            f.write(original)
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()

        with self.assertRaises(RuntimeError) as caught:
            ProdReadyCheckHook().execute(
                FakeCLI(self.git), self.task, "PROVISIONING", "DONE", "/tmp/task"
            )

        self.assertEqual("LOCAL_CHANGES_PRESENT", caught.exception.args[0])
        self.assertEqual(before, git("rev-parse", "main", cwd=self.repo).stdout.strip())
        self.assertEqual(
            before, git("rev-parse", "origin/main", cwd=self.repo).stdout.strip()
        )
        with open(dirty_path, "rb") as f:
            self.assertEqual(original, f.read())
        self.assertEqual(
            " M AGENTS.md\n",
            git("status", "--porcelain", "--untracked-files=no", cwd=self.repo).stdout,
        )

    def test_concurrent_merge_completes_while_production_check_runs(self):
        self.add_provisioning_change()
        git("branch", "testing", "main", cwd=self.repo)
        completed = []

        def merge_during_check():
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(
                    self.git.merge_branches, "provisioning", "testing"
                )
                completed.append(future.result(timeout=5))

        cli = FakeCLI(self.git, during_validation=merge_during_check)

        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        self.assertEqual(1, len(completed))
        self.assertTrue(completed[0]["created_commit"])
        self.assertEqual(
            "1",
            git(
                "rev-list",
                "--count",
                "--merges",
                "testing",
                cwd=self.repo,
            ).stdout.strip(),
        )

    def test_rejected_push_rolls_back_and_retry_merges_cleanly(self):
        self.add_provisioning_change()
        hook = os.path.join(self.remote, "hooks", "pre-receive")
        with open(hook, "w", encoding="utf-8") as f:
            f.write(
                "#!/bin/sh\n"
                'marker="$(dirname "$0")/../reject-first-push"\n'
                'if [ ! -e "$marker" ]; then touch "$marker"; exit 1; fi\n'
                "exit 0\n"
            )
        os.chmod(hook, 0o755)

        remote_head = git("rev-parse", "origin/main", cwd=self.repo).stdout.strip()
        source = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()

        with self.assertRaises(PipelinePushError):
            self.git.merge_branches(
                "provisioning",
                "main",
                message="[499] merge: provisioning into main",
                yes=True,
                pull=False,
                expected_source=source,
                expected_target=remote_head,
            )

        self.assertEqual(
            remote_head, git("rev-parse", "main", cwd=self.repo).stdout.strip()
        )
        self.assertEqual(
            remote_head,
            git("rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )

        result = self.git.merge_branches(
            "provisioning",
            "main",
            message="[499] merge: provisioning into main",
            yes=True,
            pull=False,
            expected_source=source,
            expected_target=remote_head,
        )

        self.assertTrue(result["created_commit"])
        self.assertEqual(
            git("rev-parse", "main", cwd=self.repo).stdout.strip(),
            git("rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )

    def test_rejected_push_preserves_concurrent_uncommitted_changes(self):
        self.add_provisioning_change()
        source = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()
        original_run = self.git.run

        def run(args, **kwargs):
            if args[:2] == ["push", "origin"]:
                with open(os.path.join(self.repo, "README.md"), "a") as f:
                    f.write("concurrent local work\n")
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=1, stdout="", stderr="rejected"
                )
            return original_run(args, **kwargs)

        with (
            patch.object(self.git, "run", side_effect=run),
            self.assertRaises(PipelinePushError),
        ):
            self.git.merge_branches(
                "provisioning",
                "main",
                message="[499] merge: provisioning into main",
                yes=True,
                pull=False,
                expected_source=source,
                expected_target=git("rev-parse", "main", cwd=self.repo).stdout.strip(),
            )

        with open(os.path.join(self.repo, "README.md")) as f:
            self.assertIn("concurrent local work", f.read())

    def test_rejected_push_preserves_unpushed_local_commits(self):
        self.add_provisioning_change()
        git("checkout", "main", cwd=self.repo)
        with open(os.path.join(self.repo, "local.txt"), "w", encoding="utf-8") as f:
            f.write("local work\n")
        git("add", "local.txt", cwd=self.repo)
        git("commit", "-m", "unpushed local work", cwd=self.repo)
        local_head = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        remote_head = git("rev-parse", "origin/main", cwd=self.repo).stdout.strip()
        source = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()
        original_run = self.git.run

        def run(args, **kwargs):
            if args[:2] == ["push", "origin"]:
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=1, stdout="", stderr="rejected"
                )
            return original_run(args, **kwargs)

        with (
            patch.object(self.git, "run", side_effect=run),
            self.assertRaises(PipelinePushError),
        ):
            self.git.merge_branches(
                "provisioning",
                "main",
                message="[499] merge: provisioning into main",
                yes=True,
                pull=False,
                expected_source=source,
                expected_target=local_head,
            )

        self.assertEqual(
            local_head, git("rev-parse", "main", cwd=self.repo).stdout.strip()
        )
        self.assertTrue(
            os.path.exists(os.path.join(self.repo, "local.txt")),
            "unpushed local work was discarded by push rollback",
        )
        with self.assertRaises(PipelineMergeConflict):
            self.git.merge_branches(
                "provisioning",
                "main",
                message="[499] merge: provisioning into main",
                yes=True,
                pull=False,
                expected_source=source,
                expected_target=remote_head,
            )

    def test_rejected_push_uses_pre_merge_sha_when_fetch_fails(self):
        self.add_provisioning_change()
        before = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        source = git("rev-parse", "provisioning", cwd=self.repo).stdout.strip()
        original_run = self.git.run

        def run(args, **kwargs):
            if args[:2] == ["push", "origin"]:
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=1, stdout="", stderr="rejected"
                )
            if args[:2] == ["fetch", "origin"]:
                return subprocess.CompletedProcess(
                    args=["git", *args], returncode=1, stdout="", stderr="unavailable"
                )
            return original_run(args, **kwargs)

        with (
            patch.object(self.git, "run", side_effect=run),
            self.assertRaises(PipelinePushError),
        ):
            self.git.merge_branches(
                "provisioning",
                "main",
                message="[499] merge: provisioning into main",
                yes=True,
                pull=False,
                expected_source=source,
                expected_target=before,
            )

        self.assertEqual(before, git("rev-parse", "main", cwd=self.repo).stdout.strip())

    def test_already_merged_provisioning_skips_check_and_runs_merge_path(self):
        self.add_provisioning_change()
        git("merge", "--no-ff", "provisioning", "-m", "already merged", cwd=self.repo)
        git("push", "origin", "main", cwd=self.repo)
        cli = FakeCLI(self.git)
        merge_calls = []
        original_merge_branches = cli.git.merge_branches

        def recording_merge_branches(*args, **kwargs):
            merge_calls.append((args, kwargs))
            return original_merge_branches(*args, **kwargs)

        cli.git.merge_branches = recording_merge_branches

        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        self.assertEqual([], cli.validations)
        self.assertEqual(1, len(merge_calls), "the merge path must still run")
        self.assertEqual(("provisioning", "main"), merge_calls[0][0][:2])
        self.assertEqual(
            git("rev-parse", "main", cwd=self.repo).stdout.strip(),
            git("rev-parse", "origin/main", cwd=self.repo).stdout.strip(),
        )

    def test_second_concurrent_done_check_fails_fast_and_releases_lock(self):
        self.add_provisioning_change()
        from tasks_ai.utils import task_store_lock_dir

        lock_dir = task_store_lock_dir(self.git.context.tasks_path)
        os.makedirs(lock_dir, exist_ok=True)
        lock_path = os.path.join(lock_dir, "hammer-prod-check.lock")
        holder = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        import fcntl

        fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cli = FakeCLI(self.git)
        try:
            with self.assertRaises(RuntimeError) as caught:
                ProdReadyCheckHook().execute(
                    cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
                )
        finally:
            fcntl.flock(holder, fcntl.LOCK_UN)
            os.close(holder)

        self.assertEqual("PROD_CHECK_IN_FLIGHT", caught.exception.args[0])
        self.assertEqual([], cli.validations)

        with self.assertRaises(RuntimeError):
            ProdReadyCheckHook().execute(
                FakeCLI(self.git, fail_checks=True),
                self.task,
                "PROVISIONING",
                "DONE",
                "/tmp/task",
            )

    def test_production_lock_is_released_when_owner_is_killed(self):
        self.add_provisioning_change()
        from tasks_ai.utils import task_store_lock_dir

        lock_dir = task_store_lock_dir(self.git.context.tasks_path)
        os.makedirs(lock_dir, exist_ok=True)
        lock_path = os.path.join(lock_dir, "hammer-prod-check.lock")
        script = (
            "import fcntl, os, sys, time\n"
            "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o644)\n"
            "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
            "print('locked', flush=True)\n"
            "time.sleep(60)\n"
        )
        holder = subprocess.Popen(
            [sys.executable, "-c", script, lock_path],
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "locked")

        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=5)

        cli = FakeCLI(self.git)
        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )
        self.assertEqual(1, len(cli.validations))

    def test_missing_provisioning_is_bootstrapped_from_origin_main(self):
        base = git("rev-parse", "origin/main", cwd=self.repo).stdout.strip()
        cli = FakeCLI(self.git)

        ProdReadyCheckHook().execute(
            cli, self.task, "PROVISIONING", "DONE", "/tmp/task"
        )

        self.assertTrue(self.git.branch_exists("provisioning", self.repo))
        self.assertEqual(
            base,
            git("rev-parse", "provisioning", cwd=self.repo).stdout.strip(),
        )
        self.assertFalse(
            any("hammer-prod-check-" in path for path in self.temp_worktrees())
        )

    def test_run_tool_falls_back_to_installation_check_py_when_missing(self):
        cli = FakeCLI(self.git)
        missing = os.path.join(self.root, "does_not_exist", "check.py")
        self.assertFalse(os.path.exists(missing))

        with patch("tasks_ai.validation.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=[sys.executable, missing, "all"],
                returncode=0,
                stdout="",
                stderr="",
            )
            Validation(cli).run_tool("all", script_path=missing)

        # subprocess must have been invoked with the installation check.py,
        # not the missing path passed in script_path.
        called_cmd = mock_run.call_args[0][0]
        called_script = called_cmd[1]
        self.assertTrue(os.path.basename(called_script) == "check.py")
        self.assertNotEqual(called_script, missing)
        self.assertTrue(os.path.exists(called_script))


class FailingEnterHook(PipelineHook):
    def execute(self, cli, task, current_state, new_status, filepath):
        raise SystemExit(1)


class FakeMoveCLI:
    def __init__(self, tasks_path, task_path):
        self.tasks_path = tasks_path
        self.task_path = task_path
        self.pipeline = SimpleNamespace(
            get_allowed_transitions_for_task=lambda _task: {"PROVISIONING": ["DONE"]},
            validate_gate=lambda *args: True,
            git_merge_transition=lambda *args, **kwargs: None,
        )
        self.git = SimpleNamespace(get_default_branch=lambda: "main")
        self.hook_registry = HookRegistry()
        self.hook_registry.register_enter_hook("DONE", FailingEnterHook())
        self._last_move_force = False

    def find_task(self, filename):
        return self.task_path, "PROVISIONING"

    def log(self, message):
        pass

    def _validate_pipeline_gate(self, task, new_status, task_path=None):
        return True

    def _git_merge_transition(self, task, new_status, yes=False, force=False):
        return None

    def _atomic_write(self, path, task):
        FM.dump(task, path)


class AtomicDoneTransitionTest(unittest.TestCase):
    def test_expected_hook_exit_leaves_task_in_provisioning(self):
        root = tempfile.mkdtemp(prefix="prod_ready_state_")
        self.addCleanup(shutil.rmtree, root, True)
        task_path = os.path.join(root, "provisioning", "499-task-example")
        os.makedirs(task_path)
        task = SimpleNamespace(metadata={"Id": 499, "St": "PROVISIONING"}, parts={})
        FM.dump(task, task_path)
        cli = FakeMoveCLI(root, task_path)

        with self.assertRaises(SystemExit):
            move_logic(cli, "499-task-example", "DONE")

        self.assertTrue(os.path.isdir(task_path))
        self.assertEqual("PROVISIONING", FM.load(task_path).metadata.get("St"))
        self.assertFalse(
            os.path.exists(os.path.join(root, ".ops", "staging", "499-task-example"))
        )


if __name__ == "__main__":
    unittest.main()
