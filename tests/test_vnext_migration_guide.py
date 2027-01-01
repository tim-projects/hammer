"""Contract tests for the vNext manual migration guide."""

import subprocess
import unittest
from pathlib import Path

from tasks_ai.version import APP_VERSION, RECORD_VERSION, STORE_VERSION

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GUIDE = PROJECT_ROOT / "docs" / "VNEXT_MIGRATION.md"
HAMMER = PROJECT_ROOT / "hammer"


class VNextMigrationGuideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guide = GUIDE.read_text(encoding="utf-8")

    def test_release_and_format_contract_match_the_runtime(self):
        self.assertIn(f"**Release:** `{APP_VERSION}`", self.guide)
        self.assertIn(f"**Store format:** `{STORE_VERSION}`", self.guide)
        self.assertIn(f"**Record format:** `{RECORD_VERSION}`", self.guide)

        result = subprocess.run(
            [str(HAMMER), "tasks", "--version"],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"tasks version {APP_VERSION}", result.stdout)

    def test_guide_covers_every_manual_migration_area(self):
        required = (
            "STORE_VERSION_UNSUPPORTED",
            "RECORD_VERSION_UNSUPPORTED",
            "LEGACY_STORE_LAYOUT_UNSUPPORTED",
            "LEGACY_RECORD_UNSUPPORTED",
            "does not migrate stores or records automatically",
            ".tasks/live/",
            "Rv",
            "<numeric-id>-PROGRESSING",
            "ApMd5",
            "ApSha256",
            "patch_hash",
            "patch_sha256",
            ".tasks/review/<numeric-id>/patches/",
            ".tasks/review/<task-folder>/patches/",
            ".tasks/review/<numeric-id>/approval-patches/",
            ".task_counter",
            "task_counter",
            "worktrees.json",
            ".ops/",
            "tests/test_removed_surface_user.py",
            "hammer tasks --version",
            "hammer tasks doctor",
            "hammer check all",
        )
        for text in required:
            with self.subTest(text=text):
                self.assertIn(text, self.guide)

    def test_guide_names_the_runtime_sources_and_has_no_automatic_path(self):
        for source in (
            "tasks_ai/version.py",
            "tasks_ai/constants.py",
            "tasks_ai/utils.py",
            "tasks_ai/review_paths.py",
            "tasks_ai/approval.py",
            "tasks_ai/audit.py",
            "tasks_ai/commands/review.py",
            "tasks_ai/cli.py",
            "tasks_ai/commands/doctor.py",
            "data/errors.json",
            "data/hints.json",
        ):
            with self.subTest(source=source):
                self.assertIn(source, self.guide)

        self.assertNotIn("hammer tasks migrate", self.guide)
        self.assertNotIn("hammer migrate", self.guide)

    def test_documented_command_entrypoints_exist_in_the_release(self):
        commands = (
            ("tasks", "config", "-h"),
            ("tasks", "modify", "-h"),
            ("tasks", "audit", "-h"),
            ("tasks", "review", "-h"),
            ("tasks", "verify", "-h"),
            ("tasks", "doctor", "-h"),
            ("check", "all", "-h"),
        )
        for args in commands:
            with self.subTest(args=args):
                result = subprocess.run(
                    [str(HAMMER), *args],
                    cwd=PROJECT_ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("usage", result.stdout.lower())


if __name__ == "__main__":
    unittest.main()
