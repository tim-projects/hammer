"""Focused user regressions for task-board listing and lifecycle diagnostics."""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks_ai.commands import cleanup as cleanup_command
from tasks_ai.commands import list as list_command
from tasks_ai.constants import BRANCH_REQUIRED_STATES
from tasks_ai.version import RECORD_VERSION
from tasks_ai.worktree_manager import WorktreeManager


class ListCLI:
    def __init__(self, tasks_path):
        self.tasks_path = tasks_path
        self.as_json = False
        self.finished = None

    def log(self, message):
        pass

    def next_step(self, code, **kwargs):
        raise AssertionError(f"unexpected next step: {code}")

    def finish(self, data):
        self.finished = data


class CleanupWorktrees:
    def __init__(self, entries=None, pruned=None):
        self.entries = entries or []
        self.pruned = pruned or []
        self.list_calls = 0
        self.removed = []

    def prune_worktrees(self):
        return self.pruned

    def list_worktrees(self):
        self.list_calls += 1
        return self.entries

    def remove_task_worktree(
        self, task_id, force=False, delete_branch=True, worktree=None
    ):
        self.removed.append((task_id, force, delete_branch, worktree))
        return True


class CleanupGit:
    def __init__(self, merged=(), delete_ok=True):
        self.merged = set(merged)
        self.delete_ok = delete_ok
        self.calls = []

    def get_current_branch(self):
        return "main"

    def get_default_branch(self):
        return "main"

    def run(self, args, cwd=None, check=False):
        self.calls.append(list(args))
        if args[:2] == ["rev-parse", "main"]:
            return SimpleNamespace(returncode=0, stdout="main-sha\n", stderr="")
        if args[:2] == ["branch", "--merged"]:
            return SimpleNamespace(
                returncode=0,
                stdout="\n".join(sorted(self.merged)) + "\n",
                stderr="",
            )
        if args[:2] == ["branch", "-d"]:
            return SimpleNamespace(
                returncode=0 if self.delete_ok else 1,
                stdout="",
                stderr="" if self.delete_ok else "refusing deletion",
            )
        raise AssertionError(f"unexpected git command: {args}")


class CleanupCLI:
    def __init__(self, git, worktrees):
        self.git = git
        self.git.worktrees = worktrees
        self.worktrees = worktrees
        self.context = SimpleNamespace(main_repo_root="/repo")
        self.as_json = True
        self.finished = None
        self.messages = []

    def error(self, code, **kwargs):
        raise AssertionError(f"unexpected cleanup error: {code}")

    def console(self, *args):
        self.messages.append(args)

    def log(self, message):
        self.messages.append(message)

    def finish(self, data):
        self.finished = data


class FakeGuardEngine:
    def __init__(self):
        self.verdict_calls = []

    def scan(self):
        return []

    def report_with_verdicts(self, requests):
        self.verdict_calls.extend(requests)
        return []


class DoctorWorktrees:
    def __init__(self, entries=None):
        self.entries = entries or []
        self.list_calls = 0

    def list_worktrees(self):
        self.list_calls += 1
        return self.entries


class DoctorGit:
    def __init__(self, worktrees):
        self.worktrees = worktrees


class DoctorCLI:
    def __init__(self, tasks_path):
        self.tasks_path = tasks_path
        self.context = SimpleNamespace(main_repo_root=tasks_path, repo_root=tasks_path)
        self.dev = False
        self.git = DoctorGit(DoctorWorktrees())
        self.messages = SimpleNamespace(get_hint=lambda *args, **kwargs: "")
        self.finished = None

    def error(self, code, **kwargs):
        raise AssertionError(f"unexpected doctor error: {code}")

    def log(self, message):
        pass

    def console(self, *args):
        pass

    def finish(self, data):
        self.finished = data


class TaskBoardDiagnosticsTest(unittest.TestCase):
    def test_list_excludes_numeric_review_patch_storage(self):
        with tempfile.TemporaryDirectory() as root:
            review = os.path.join(root, "review")
            os.makedirs(os.path.join(review, "42", "patches"))
            with open(
                os.path.join(review, "42", "patches", "feature.patch"), "w"
            ) as handle:
                handle.write("diff\n")

            cli = ListCLI(root)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                list_command.run(cli)

            self.assertNotIn("REVIEW", cli.finished)
            self.assertNotIn("No Title", output.getvalue())
            self.assertNotIn("42", output.getvalue())

    def test_reconcile_uses_ancestry_not_merge_base_tip_equality(self):
        with tempfile.TemporaryDirectory() as root:
            repo = os.path.join(root, "repo")
            store = os.path.join(root, "store")
            os.makedirs(repo)
            os.makedirs(store)

            def git(*args):
                return subprocess.run(
                    ["git", *args],
                    cwd=repo,
                    check=True,
                    capture_output=True,
                    text=True,
                )

            git("init", "-b", "main")
            git("config", "user.email", "test@example.com")
            git("config", "user.name", "Test User")
            with open(os.path.join(repo, "README"), "w") as handle:
                handle.write("base\n")
            git("add", "README")
            git("commit", "-m", "base")
            git("branch", "42-task-example")
            with open(os.path.join(repo, "README"), "a") as handle:
                handle.write("main\n")
            git("commit", "-am", "main")
            git("checkout", "-b", "43-task-example", "HEAD~1")
            with open(os.path.join(repo, "unrelated"), "w") as handle:
                handle.write("unrelated\n")
            git("add", "unrelated")
            git("commit", "-m", "unrelated")
            git("checkout", "main")

            for task_id, branch in (
                (42, "42-task-example"),
                (43, "43-task-example"),
            ):
                task_dir = os.path.join(store, "done", f"{branch}")
                os.makedirs(task_dir)
                metadata = {
                    "Id": task_id,
                    "Ti": "Example task",
                    "Ty": "task",
                    "St": "DONE",
                    "Br": branch,
                    "Rv": RECORD_VERSION,
                }
                with open(os.path.join(task_dir, "meta.json"), "w") as handle:
                    json.dump(metadata, handle)

            from tasks_ai.cli import TasksCLI

            cli = object.__new__(TasksCLI)
            cli.tasks_path = store
            cli.root = repo
            cli.context = SimpleNamespace(main_repo_root=repo)
            cli.as_json = True
            cli.finished = None
            cli._get_default_branch = lambda: "main"
            cli._run_git = lambda args, cwd=None, check=False: git(*args)
            cli.console = lambda *args: None
            cli.finish = lambda data: setattr(cli, "finished", data)

            cli._reconcile_scan(dry_run=True)

            self.assertEqual(1, cli.finished["count"])
            self.assertEqual("42-task-example", cli.finished["candidates"][0]["branch"])
            self.assertNotIn(
                "43-task-example",
                [candidate["branch"] for candidate in cli.finished["candidates"]],
            )

    def test_cleanup_uses_one_batched_merged_branch_query(self):
        git = CleanupGit(merged={"42-task-example", "main"})
        worktrees = CleanupWorktrees()
        cli = CleanupCLI(git, worktrees)

        cleanup_command.run(cli, dry_run=True)

        merged_queries = [
            call for call in git.calls if call[:2] == ["branch", "--merged"]
        ]
        self.assertEqual(1, len(merged_queries))
        self.assertFalse(any("merge-base" in call for call in git.calls))
        self.assertEqual(1, worktrees.list_calls)

    def test_cleanup_does_not_report_failed_branch_deletion(self):
        git = CleanupGit(merged={"42-task-example"}, delete_ok=False)
        cli = CleanupCLI(git, CleanupWorktrees())

        cleanup_command.run(cli, dry_run=False)

        self.assertNotIn("42-task-example", cli.finished["cleaned"])

    def test_cleanup_passes_cached_worktree_to_manager(self):
        entry = {"task_id": "42", "branch": "42-task-example", "path": "/wt"}
        git = CleanupGit(merged={"42-task-example"})
        worktrees = CleanupWorktrees(entries=[entry])
        cli = CleanupCLI(git, worktrees)

        cleanup_command.run(cli, dry_run=False)

        self.assertEqual(
            [("42", False, False, entry)],
            worktrees.removed,
        )

    def test_worktree_manager_reports_failed_dirty_removal(self):
        with tempfile.TemporaryDirectory() as root:
            repo = os.path.join(root, "repo")
            worktree = os.path.join(root, "task-worktree")
            os.makedirs(repo)

            def git(*args, cwd=repo):
                return subprocess.run(
                    ["git", *args],
                    cwd=cwd,
                    check=True,
                    capture_output=True,
                    text=True,
                )

            git("init", "-b", "main")
            git("config", "user.email", "test@example.com")
            git("config", "user.name", "Test User")
            with open(os.path.join(repo, "README"), "w") as handle:
                handle.write("base\n")
            git("add", "README")
            git("commit", "-m", "base")
            git("branch", "42-task-example")
            git("worktree", "add", worktree, "42-task-example")
            with open(os.path.join(worktree, "dirty.txt"), "w") as handle:
                handle.write("uncommitted\n")

            from tasks_ai.git_service import GitService

            store = os.path.join(root, "store")
            os.makedirs(store)
            context = SimpleNamespace(
                dev=False,
                repo_root=repo,
                main_repo_root=repo,
                tasks_path=store,
            )
            manager = WorktreeManager(context, GitService(context))

            self.assertFalse(
                manager.remove_task_worktree("42", force=False, delete_branch=False)
            )
            self.assertTrue(os.path.isdir(worktree))
            self.assertEqual(
                0,
                subprocess.run(
                    ["git", "rev-parse", "--verify", "42-task-example"],
                    cwd=repo,
                    capture_output=True,
                    check=False,
                ).returncode,
            )

    def test_archive_hook_stops_when_worktree_removal_fails(self):
        from tasks_ai.pipeline_hooks import ArchivedCommitHook

        class ArchiveWorktrees:
            def has_worktree(self, task_id):
                return True

            def remove_task_worktree(self, task_id, force=False):
                return False

        class ArchiveGit:
            def get_default_branch(self):
                return "main"

            def is_merged(self, branch, default_branch):
                return True

            worktrees = ArchiveWorktrees()

        class ArchiveCLI:
            def __init__(self):
                self.git = ArchiveGit()
                self.tasks_path = "/store"
                self.context = SimpleNamespace(main_repo_root="/repo")
                self._last_move_force = False

            def error(self, code, **kwargs):
                raise RuntimeError(code)

            def console(self, *args):
                pass

            def _push_tasks_branch(self, branch, fatal=True):
                pass

        task = SimpleNamespace(
            metadata={"Id": 42, "Br": "42-task-example", "Ti": "Example task"},
            parts={},
        )
        with (
            patch("tasks_ai.pipeline_hooks.commit_task_paths"),
            self.assertRaisesRegex(RuntimeError, "WORKTREE_REMOVE_FAILED"),
        ):
            ArchivedCommitHook().execute(
                ArchiveCLI(),
                task,
                "DONE",
                "ARCHIVED",
                "/store/done/42-task-example",
            )

    def test_doctor_checks_only_active_states_and_lists_worktrees_once(self):
        self.assertEqual(
            (
                "PROGRESSING",
                "TESTING",
                "REVIEW",
                "STAGING",
                "PR",
                "PROVISIONING",
            ),
            BRANCH_REQUIRED_STATES,
        )

        with tempfile.TemporaryDirectory() as root:
            states = (
                "progressing",
                "testing",
                "review",
                "staging",
                "pr",
                "provisioning",
                "done",
                "backlog",
            )
            for task_id, state in enumerate(states, start=42):
                branch = f"{task_id}-task-example"
                task_dir = os.path.join(root, state, branch)
                os.makedirs(task_dir)
                metadata = {
                    "Id": task_id,
                    "Ti": "Example task",
                    "Ty": "task",
                    "St": state.upper(),
                    "Br": branch,
                    "Rv": RECORD_VERSION,
                }
                with open(os.path.join(task_dir, "meta.json"), "w") as handle:
                    json.dump(metadata, handle)

            cli = DoctorCLI(root)
            engine = FakeGuardEngine()
            with patch(
                "tasks_ai.commands.doctor.get_guard_engine", return_value=engine
            ):
                from tasks_ai.commands import doctor as doctor_command

                doctor_command.run(cli)

            self.assertEqual(1, cli.git.worktrees.list_calls)
            self.assertEqual(
                [
                    (42, "42-task-example", "PROGRESSING", "TESTING"),
                    (43, "43-task-example", "TESTING", "REVIEW"),
                    (44, "44-task-example", "REVIEW", "STAGING"),
                    (45, "45-task-example", "STAGING", "PR"),
                    (46, "46-task-example", "PR", "PROVISIONING"),
                    (47, "47-task-example", "PROVISIONING", "DONE"),
                ],
                engine.verdict_calls,
            )


if __name__ == "__main__":
    unittest.main()
