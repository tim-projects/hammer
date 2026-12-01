import errno
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from tasks_ai.version import RECORD_VERSION


def dev_repo_path(tasks_dir):
    """Where the --dev CLI keeps its throwaway repo (see tasks_ai/context.py)."""
    return os.path.abspath(tasks_dir) + "-repo"


def cleanup_path(path):
    """Remove a test-owned path, failing loudly if cleanup fails."""
    for attempt in range(5):
        if not os.path.lexists(path):
            return
        try:
            shutil.rmtree(path)
            return
        except OSError as error:
            if error.errno != errno.ENOTEMPTY or attempt == 4:
                raise
            time.sleep(0.1)


def cleanup_dev_store(tasks_dir):
    """Remove the dev repo clone and its store."""
    cleanup_path(dev_repo_path(tasks_dir))
    cleanup_path(tasks_dir)


def ensure_dev_repo(tasks_dir):
    """Path of the dev repo, creating it (a clone) on first use.

    The CLI creates it lazily on its first --dev invocation; tests that touch
    the repo before running a command need it to exist already.
    """
    import importlib

    context = importlib.import_module("tasks_ai.context")
    return context.ProjectContext(dev=True).repo_root


class MockGitRemote:
    def __init__(self, repo_dir):
        self._remote = tempfile.TemporaryDirectory(prefix="hammer_remote_")
        self.remote_dir = self._remote.name
        self.repo_dir = repo_dir
        subprocess.run(["git", "init", "--bare", self.remote_dir], check=True)

    def __enter__(self):
        subprocess.run(
            ["git", "remote", "remove", "origin"],
            cwd=self.repo_dir,
            check=False,
            capture_output=True,
        )
        subprocess.run(
            ["git", "remote", "add", "origin", self.remote_dir],
            cwd=self.repo_dir,
            check=True,
        )
        return self.remote_dir

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._remote.cleanup()


class HammerTestBase(unittest.TestCase):
    def setUp(self):
        self.test_root = tempfile.mkdtemp(prefix="hammer_test_")
        self.addCleanup(cleanup_path, self.test_root)
        self.dev_tasks_dir = tempfile.mkdtemp(prefix="hammer_tasks_")
        self.addCleanup(cleanup_dev_store, self.dev_tasks_dir)
        # Leak-proofing: register the restores BEFORE any mutation. A test that
        # failed mid-way used to skip tearDown and leak the env var (and a
        # deleted cwd) into every later test file in the same run.
        prev_env = os.environ.get("HAMMER_DEV_TASKS_DIR")
        prev_cwd = os.getcwd()

        def _restore_env():
            if prev_env is None:
                os.environ.pop("HAMMER_DEV_TASKS_DIR", None)
            else:
                os.environ["HAMMER_DEV_TASKS_DIR"] = prev_env

        def _restore_cwd():
            if os.path.isdir(prev_cwd):
                os.chdir(prev_cwd)

        self.addCleanup(_restore_env)
        self.addCleanup(_restore_cwd)
        os.environ["HAMMER_DEV_TASKS_DIR"] = self.dev_tasks_dir
        self.repo_path = os.path.join(self.test_root, "repo")
        subprocess.run(
            ["git", "clone", os.getcwd(), self.repo_path],
            check=True,
            capture_output=True,
            env={
                **os.environ,
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "maintenance.auto",
                "GIT_CONFIG_VALUE_0": "false",
            },
        )
        subprocess.run(
            ["git", "fetch", "origin", "tasks"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "branch", "tasks", "origin/tasks"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--detach"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "branch", "-f", "main", "origin/main"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "main"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "remote", "set-head", "origin", "main"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        tasks_clone_path = os.path.join(self.repo_path, ".tasks")
        if os.path.exists(tasks_clone_path):
            shutil.rmtree(tasks_clone_path)
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in ("hammer", "tasks.py"):
            shutil.copy2(
                os.path.join(project_root, rel), os.path.join(self.repo_path, rel)
            )
        for rel in ("tasks_ai", "data"):
            source = os.path.join(project_root, rel)
            target = os.path.join(self.repo_path, rel)
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(
                source, target, ignore=shutil.ignore_patterns("__pycache__")
            )
        self.script_path = os.path.join(self.repo_path, "hammer")
        if os.path.exists(self.dev_tasks_dir):
            shutil.rmtree(self.dev_tasks_dir)
        os.makedirs(self.dev_tasks_dir, exist_ok=True)
        tasks_dir = os.path.join(self.repo_path, ".tasks")
        os.makedirs(tasks_dir, exist_ok=True)
        with open(os.path.join(tasks_dir, "config.yaml"), "w") as f:
            json.dump({}, f)
        subprocess.run(
            [self.script_path, "tasks", "--dev", "init", "--force"],
            cwd=self.repo_path,
            check=True,
            capture_output=True,
        )
        ops_path = os.path.join(self.dev_tasks_dir, ".ops")
        if os.path.exists(ops_path):
            shutil.rmtree(ops_path)
        # The shared tasks branch still contains pre-vNext records. Tests need a
        # current-version store, so discard them explicitly in the fixture
        # rather than teaching the runtime to migrate records.
        for state in os.listdir(self.dev_tasks_dir):
            state_path = os.path.join(self.dev_tasks_dir, state)
            if not os.path.isdir(state_path):
                continue
            for item in os.listdir(state_path):
                item_path = os.path.join(state_path, item)
                meta_path = os.path.join(item_path, "meta.json")
                if not os.path.isfile(meta_path):
                    continue
                with open(meta_path) as handle:
                    metadata = json.load(handle)
                if metadata.get("Rv") != RECORD_VERSION:
                    shutil.rmtree(item_path)
        config_data = {
            "repo": {
                "lint": "ruff",
                "test": "noop",
                "type_check": "noop",
                "format": "ruff",
            },
            # init stamped the current store version; this rewrite keeps it.
            "store_version": 1,
        }
        with open(os.path.join(self.dev_tasks_dir, "config.yaml"), "w") as f:
            json.dump(config_data, f)

    def run_tasks(self, args):
        if len(args) > 2 and args[0] == "move" and "READY" in args[2].split(","):
            for task_ref in args[1].split(","):
                self._run_tasks(
                    [
                        "modify",
                        task_ref,
                        "--research",
                        "Read the relevant pipeline implementation and regression tests.",
                    ]
                )
        return self._run_tasks(args)

    def _run_tasks(self, args):
        return subprocess.run(
            [self.script_path, "tasks", "-j", "--dev"] + args,
            cwd=self.repo_path,
            capture_output=True,
            text=True,
            check=False,
        )

    def seed_task_id_floor(self, value):
        """Set the ref-derived allocation floor so fixtures never collide."""
        repo = ensure_dev_repo(self.dev_tasks_dir)
        subprocess.run(
            ["git", "update-ref", f"refs/heads/{value}-task-seed", "HEAD"],
            cwd=repo,
            check=True,
            capture_output=True,
        )
