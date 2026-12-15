import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tasks_ai.commit_whitelist import (
    WhitelistConfigError,
    normalize_commit_paths,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPO_SCRIPT = PROJECT_ROOT / "repo.py"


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


class CommitWhitelistTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="commit_whitelist_")
        self.repo = self.temp.name
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        git("config", "commit.gpgsign", "false", cwd=self.repo)
        self.write("AGENTS.md", "base agents\n")
        self.write("other.txt", "base other\n")
        self.write(
            "pyproject.toml",
            '[tool.tasks_ai.repo]\ndefault_branch_commit_paths = ["AGENTS.md"]\n',
        )
        git("add", ".", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, path, content):
        target = os.path.join(self.repo, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)

    def read_bytes(self, path):
        with open(os.path.join(self.repo, path), "rb") as handle:
            return handle.read()

    def run_commit(self, message="docs: update AGENTS.md", *extra):
        return subprocess.run(
            [sys.executable, str(REPO_SCRIPT), "commit-whitelisted", *extra, message],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_commits_only_whitelisted_path_and_preserves_other_state(self):
        self.write("AGENTS.md", "approved agents\n")
        self.write("other.txt", "staged other\n")
        git("add", "other.txt", cwd=self.repo)
        self.write("other.txt", "staged other\nunstaged other\n")
        other_bytes = self.read_bytes("other.txt")
        other_index = git("ls-files", "-s", "other.txt", cwd=self.repo).stdout
        other_status = git(
            "status", "--porcelain", "--", "other.txt", cwd=self.repo
        ).stdout

        result = self.run_commit()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            git(
                "show", "--name-only", "--format=", "HEAD", cwd=self.repo
            ).stdout.split(),
            ["AGENTS.md"],
        )
        self.assertEqual(self.read_bytes("other.txt"), other_bytes)
        self.assertEqual(
            git("ls-files", "-s", "other.txt", cwd=self.repo).stdout, other_index
        )
        self.assertEqual(
            git("status", "--porcelain", "--", "other.txt", cwd=self.repo).stdout,
            other_status,
        )
        self.assertEqual(other_status, "MM other.txt\n")
        self.assertEqual(
            git("status", "--porcelain", "--", "AGENTS.md", cwd=self.repo).stdout, ""
        )

    def test_does_not_commit_when_only_non_whitelisted_path_changed(self):
        self.write("other.txt", "unrelated\n")
        before = git("rev-parse", "HEAD", cwd=self.repo).stdout.strip()

        result = self.run_commit()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("No configured whitelist paths have changes", result.stdout)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.repo).stdout.strip(), before)
        self.assertEqual(self.read_bytes("other.txt"), b"unrelated\n")

    def test_rejects_invalid_ambiguous_and_escaping_paths(self):
        os.makedirs(os.path.join(self.repo, "docs"))
        invalid = [
            ["/tmp/AGENTS.md"],
            ["../AGENTS.md"],
            ["*.md"],
            ["docs"],
            ["AGENTS.md", "./AGENTS.md"],
        ]
        for paths in invalid:
            with (
                self.subTest(paths=paths),
                self.assertRaises(WhitelistConfigError),
            ):
                normalize_commit_paths(paths, self.repo)

    def test_rejects_command_outside_default_branch(self):
        git("checkout", "-b", "feature", cwd=self.repo)
        self.write("AGENTS.md", "approved agents\n")

        result = self.run_commit()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("must run on the default branch", result.stdout)
        self.assertEqual(
            git("status", "--porcelain", cwd=self.repo).stdout, " M AGENTS.md\n"
        )

    def test_rejects_invalid_config_without_creating_commit(self):
        self.write(
            "pyproject.toml",
            '[tool.tasks_ai.repo]\ndefault_branch_commit_paths = ["../AGENTS.md"]\n',
        )
        self.write("AGENTS.md", "approved agents\n")
        before = git("rev-parse", "HEAD", cwd=self.repo).stdout.strip()

        result = self.run_commit()

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("Invalid whitelist path", result.stdout)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.repo).stdout.strip(), before)

    def test_loads_whitelist_from_tasks_store_config(self):
        os.remove(os.path.join(self.repo, "pyproject.toml"))
        os.makedirs(os.path.join(self.repo, ".tasks"))
        self.write(
            ".tasks/config.yaml",
            "repo:\n  default_branch_commit_paths:\n    - AGENTS.md\n",
        )
        self.write("AGENTS.md", "approved agents\n")

        result = self.run_commit()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(
            git(
                "show", "--name-only", "--format=", "HEAD", cwd=self.repo
            ).stdout.split(),
            ["AGENTS.md"],
        )

    def test_json_reports_only_committed_paths(self):
        self.write("AGENTS.md", "approved agents\n")

        result = subprocess.run(
            [
                sys.executable,
                str(REPO_SCRIPT),
                "--json",
                "commit-whitelisted",
                "docs: update AGENTS.md",
            ],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["success"])
        self.assertEqual(payload["data"]["committed_paths"], ["AGENTS.md"])


if __name__ == "__main__":
    unittest.main()
