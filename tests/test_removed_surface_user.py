"""User-level regression tests for the vNext public command inventory."""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HAMMER = PROJECT_ROOT / "hammer"

EXPECTED_COMMANDS = {
    "tasks": {
        "init",
        "init-hooks",
        "save",
        "restore",
        "list",
        "status",
        "current",
        "show",
        "review",
        "checkpoint",
        "link",
        "unlink",
        "unarchive",
        "create",
        "audit",
        "modify",
        "move",
        "delete",
        "mount",
        "reconcile",
        "cleanup",
        "config",
        "upgrade",
        "check",
        "undo",
        "verify",
        "doctor",
    },
    "check": {"lint", "test", "typecheck", "format", "debug", "all"},
    "repo": {
        "merge",
        "demote",
        "sync",
        "commit",
        "commit-whitelisted",
        "git",
        "status",
        "check-merged",
        "check-merged-testing",
        "branch",
    },
    "guard": {"check", "scan", "refresh", "rebuild", "hooks"},
}

REMOVED_FILES = {
    "check_cols.py",
    "check_env.py",
    "check_shutil.py",
    "check_width.py",
    "feature_file.py",
    "repo_fix.py",
    "repro_audit_script.py",
    "setup_test_env.py",
    "tasks_ai/cli_commands.py",
    "tasks_ai/cli_help.py",
    "tasks_ai/libs/file_utils.py",
    "tasks_ai/libs/path_utils.py",
    "tests/check.py",
    "tests/repo.py",
    "tests/tasks.py",
    "tmp_cli.py",
}

REMOVED_MODULES = {
    "check_cols",
    "check_env",
    "check_shutil",
    "check_width",
    "feature_file",
    "repo_fix",
    "repro_audit_script",
    "setup_test_env",
    "tmp_cli",
    "cli_commands",
    "cli_help",
    "file_utils",
    "path_utils",
    "tests.check",
    "tests.repo",
    "tests.tasks",
}


def run_hammer(*args, cwd=PROJECT_ROOT, env=None, executable=HAMMER):
    return subprocess.run(
        [str(executable), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def advertised_commands(tool):
    result = run_hammer(tool, "-h")
    if result.returncode != 0:
        raise AssertionError(f"hammer {tool} -h failed: {result.stderr}")

    braces = re.search(r"\{([^}]*)\}", result.stdout)
    if braces:
        return {name for name in braces.group(1).split(",") if name}

    section = result.stdout.split("positional arguments:", 1)[1].split("options:", 1)[0]
    return {
        match.group(1)
        for match in re.finditer(r"^ {4}([a-z][a-z-]*)\s", section, re.MULTILINE)
    }


class TestRemovedSurfaceUser(unittest.TestCase):
    def test_removed_repo_promote_command_is_rejected_and_not_advertised(self):
        explicit = run_hammer("repo", "promote")
        self.assertNotEqual(explicit.returncode, 0)
        self.assertIn("promote", explicit.stdout + explicit.stderr)

        auto_detected = run_hammer("promote")
        self.assertNotEqual(auto_detected.returncode, 0)
        self.assertIn(
            "Unknown tool or command", auto_detected.stdout + auto_detected.stderr
        )

        for args in (("--help",), ("repo", "--help")):
            with self.subTest(args=args):
                result = run_hammer(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn("promote", result.stdout)

    def test_supported_command_inventory_is_complete_and_dispatches(self):
        for tool, expected in EXPECTED_COMMANDS.items():
            with self.subTest(tool=tool):
                self.assertEqual(advertised_commands(tool), expected)

        invocations = [
            (tool, command)
            for tool, commands in EXPECTED_COMMANDS.items()
            for command in commands
        ]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(
                    lambda args: run_hammer(args[0], args[1], "-h"),
                    invocations,
                )
            )

        for (tool, command), result in zip(invocations, results, strict=True):
            with self.subTest(tool=tool, command=command):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage", result.stdout.lower())

    def test_removed_files_are_absent_and_not_referenced_by_tracked_code(self):
        for relative_path in REMOVED_FILES:
            with self.subTest(path=relative_path):
                self.assertFalse((PROJECT_ROOT / relative_path).exists())

        tracked_files = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            check=True,
        ).stdout.split(b"\0")
        this_test = Path(__file__).relative_to(PROJECT_ROOT).as_posix()

        for raw_path in tracked_files:
            if not raw_path:
                continue
            relative_path = raw_path.decode()
            if relative_path == this_test:
                continue
            path = PROJECT_ROOT / relative_path
            if path.suffix == ".py":
                self.assert_no_removed_imports(path, relative_path)
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="replace")
                for removed_path in REMOVED_FILES:
                    self.assertNotIn(
                        removed_path,
                        text,
                        f"{relative_path} still references {removed_path}",
                    )

    def assert_no_removed_imports(self, path, relative_path):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=relative_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
                modules.extend(alias.name for alias in node.names)
            else:
                continue

            for module in modules:
                normalized = module.removesuffix(".*")
                leaf = normalized.rsplit(".", 1)[-1]
                self.assertNotIn(
                    normalized,
                    REMOVED_MODULES,
                    f"{relative_path} still imports {normalized}",
                )
                self.assertNotIn(
                    leaf,
                    REMOVED_MODULES,
                    f"{relative_path} still imports {normalized}",
                )

    def test_hammer_check_and_production_validation_share_one_entrypoint(self):
        with tempfile.TemporaryDirectory(prefix="hammer_public_surface_") as temp_dir:
            root = Path(temp_dir)
            marker = root / "check-calls.txt"
            project = root / "project"
            project.mkdir()

            shutil.copytree(
                PROJECT_ROOT / "tasks_ai",
                project / "tasks_ai",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            for filename in ("hammer", "repo.py", "guard.py", "tasks.py"):
                shutil.copy2(PROJECT_ROOT / filename, project / filename)
            (project / "check.py").write_text(
                "import json\n"
                "import os\n"
                "import sys\n"
                "commands = {'lint', 'test', 'typecheck', 'format', 'debug', 'all'}\n"
                "command = next((arg for arg in sys.argv[1:] if arg in commands), 'all')\n"
                "with open(os.environ['HAMMER_CHECK_MARKER'], 'a', encoding='utf-8') as marker:\n"
                "    marker.write(command + '\\n')\n"
                "print(json.dumps({'success': True, 'tool': command, "
                "'status': 'pass', 'exit_code': 0}))\n",
                encoding="utf-8",
            )

            subprocess.run(
                ["git", "init", "-b", "main"],
                cwd=project,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "config", "user.email", "test@example.com"],
                cwd=project,
                check=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Test User"], cwd=project, check=True
            )
            (project / "base.txt").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "add", "base.txt"], cwd=project, check=True)
            subprocess.run(
                ["git", "commit", "-m", "base"],
                cwd=project,
                check=True,
                capture_output=True,
            )
            (project / "change.txt").write_text("change\n", encoding="utf-8")

            env = os.environ.copy()
            env["HAMMER_CHECK_MARKER"] = str(marker)
            check_result = run_hammer(
                "check", "lint", cwd=project, env=env, executable=project / "hammer"
            )
            self.assertEqual(check_result.returncode, 0, check_result.stderr)

            production_result = subprocess.run(
                [
                    sys.executable,
                    str(project / "repo.py"),
                    "commit",
                    "-y",
                    "test commit",
                ],
                cwd=project,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                production_result.returncode,
                0,
                production_result.stdout + production_result.stderr,
            )

            calls = marker.read_text(encoding="utf-8").splitlines()
            self.assertIn("lint", calls)
            self.assertIn("all", calls)
            self.assertFalse((project / "tasks_ai" / "check.py").exists())
            self.assertFalse((project / "tests" / "check.py").exists())

    def test_documentation_advertises_only_current_commands(self):
        matrix = (PROJECT_ROOT / "docs" / "JSON_FLAG_MATRIX.md").read_text(
            encoding="utf-8"
        )
        rows = {
            match.group(1): match.group(2)
            for match in re.finditer(
                r"^\| `(tasks|check|repo|guard)` \| (.+) \|$", matrix, re.MULTILINE
            )
        }
        self.assertEqual(set(rows), set(EXPECTED_COMMANDS))
        for tool, commands in EXPECTED_COMMANDS.items():
            for command in commands:
                self.assertIn(f"`{command}`", rows[tool])
        self.assertNotIn("`promote`", rows["repo"])

        for path in (
            PROJECT_ROOT / "README.md",
            *sorted((PROJECT_ROOT / "docs").glob("*.md")),
        ):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"repo\s+promote")


if __name__ == "__main__":
    unittest.main()
