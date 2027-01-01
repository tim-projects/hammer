"""Black-box checks for the vNext manual migration guide.

The guide is executable documentation. These tests copy the released project
into an isolated Git fixture, run the documented commands there, and verify the
promised results without touching the real task store.
"""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GUIDE = PROJECT_ROOT / "docs" / "VNEXT_MIGRATION.md"


class VNextMigrationGuideUserTest(unittest.TestCase):
    """Execute the guide as an upgrading user would."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="hammer_migration_guide_")
        self.addCleanup(self.temp_dir.cleanup)
        self.project = None
        self.remote = None

    def create_fixture(self):
        if self.project is not None:
            return
        self.project = Path(self.temp_dir.name) / "project"
        shutil.copytree(
            PROJECT_ROOT,
            self.project,
            ignore=shutil.ignore_patterns(
                ".git", ".tasks", ".task-worktrees", "__pycache__", ".pytest_cache"
            ),
        )
        self.remote = Path(self.temp_dir.name) / "remote.git"
        self.run_git("init", "--bare", str(self.remote), cwd=self.project)
        self.run_git("init", "-b", "main", cwd=self.project)
        self.run_git("config", "user.email", "test@example.com", cwd=self.project)
        self.run_git("config", "user.name", "Test User", cwd=self.project)
        self.run_git("add", ".", cwd=self.project)
        self.run_git("commit", "-m", "fixture base", cwd=self.project)
        self.run_git("remote", "add", "origin", str(self.remote), cwd=self.project)
        self.run_git("push", "-u", "origin", "main", cwd=self.project)
        self.run_hammer("tasks", "init", "--force")

    def run_git(self, *args, cwd=None, check=True):
        result = subprocess.run(
            ["git", *args],
            cwd=cwd or self.project,
            capture_output=True,
            text=True,
            check=False,
        )
        if check and result.returncode != 0:
            self.fail(
                f"git {' '.join(args)} failed ({result.returncode}):\n"
                f"{result.stdout}{result.stderr}"
            )
        return result

    def run_hammer(self, *args, check=True):
        result = subprocess.run(
            ["./hammer", *args],
            cwd=self.project,
            capture_output=True,
            text=True,
            check=False,
        )
        if check and result.returncode != 0:
            self.fail(
                f"hammer {' '.join(args)} failed ({result.returncode}):\n"
                f"{result.stdout}{result.stderr}"
            )
        return result

    def run_block(self, block, cwd=None):
        result = subprocess.run(
            ["bash", "-c", block],
            cwd=cwd or self.project,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            self.fail(
                f"documented command block failed ({result.returncode}):\n"
                f"{block}\n{result.stdout}{result.stderr}"
            )
        return result

    @staticmethod
    def guide_blocks():
        guide = GUIDE.read_text(encoding="utf-8")
        return re.findall(r"```bash\n(.*?)```", guide, re.DOTALL)

    @staticmethod
    def find_block(*needles):
        for block in VNextMigrationGuideUserTest.guide_blocks():
            if all(needle in block for needle in needles):
                return block
        raise AssertionError(f"no guide block contains {needles!r}")

    def seed_legacy_store_and_branch(self):
        store = self.project / ".tasks"
        live = store / "live" / "42-task-old-title"
        live.mkdir(parents=True)
        metadata = {
            "Id": 42,
            "Ti": "Current title",
            "Ty": "task",
            "St": "DONE",
            "Br": "42-PROGRESSING",
            "Rv": 2,
        }
        (live / "meta.json").write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )
        self.run_git("-C", ".tasks", "add", "live/42-task-old-title")
        self.run_git(
            "-C", ".tasks", "commit", "-m", "Add legacy task record", cwd=self.project
        )

        self.run_git("branch", "42-task-old-title", "main")
        self.run_git("push", "origin", "42-task-old-title", cwd=self.project)
        worktree = self.project / ".task-worktrees" / "42-task-old-title"
        worktree.parent.mkdir(exist_ok=True)
        self.run_git("worktree", "add", str(worktree), "42-task-old-title")

    def move_record_to_review(self):
        store = self.project / ".tasks"
        source = store / "done" / "42-task-current-title"
        target = store / "review" / "42-task-current-title"
        target.parent.mkdir(exist_ok=True)
        source.rename(target)
        metadata = json.loads((target / "meta.json").read_text(encoding="utf-8"))
        metadata["St"] = "REVIEW"
        (target / "meta.json").write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )
        (target / "criteria.md").write_text("- [x] migrated\n", encoding="utf-8")
        (target / "progress.md").write_text("progress\n", encoding="utf-8")
        self.run_git("-C", ".tasks", "add", "--all")
        self.run_git("-C", ".tasks", "commit", "-m", "Prepare review task")

    def add_task_change(self):
        worktree = self.project / ".task-worktrees" / "42-PROGRESSING"
        (worktree / "migration_feature.py").write_text("value = 1\n", encoding="utf-8")
        self.run_git("add", "migration_feature.py", cwd=worktree)
        self.run_git("commit", "-m", "Add migration feature", cwd=worktree)

    def remove_store_version(self):
        config_path = self.project / ".tasks" / "config.yaml"
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        config.pop("store_version", None)
        config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    def test_manual_conversion_review_approval_and_cleanup_examples_execute(self):
        self.create_fixture()
        self.seed_legacy_store_and_branch()

        inventory = self.run_block(
            self.find_block("git -C .tasks rev-parse --show-toplevel")
        )
        self.assertIn(".tasks", inventory.stdout)

        self.run_block(self.find_block("git -C .tasks mv live/42-task-old-title"))
        self.run_block(self.find_block("python3 -m json.tool"))
        converted = self.run_block(self.find_block("git -C .tasks add -- done/42"))
        self.assertIn("Convert legacy task store records", converted.stdout)
        self.assertFalse((self.project / ".tasks" / "live").exists())

        renamed = self.run_block(self.find_block("branch -m 42-PROGRESSING"))
        self.assertEqual(renamed.returncode, 0)
        self.assertTrue(
            (self.project / ".task-worktrees" / "42-PROGRESSING" / ".git").exists()
        )

        self.run_git("push", "origin", "42-PROGRESSING")
        self.run_git("push", "origin", "--delete", "42-task-old-title")
        remote = self.run_block(self.find_block("git ls-remote --heads origin"))
        self.assertIn("refs/heads/42-PROGRESSING", remote.stdout)
        self.assertNotIn("refs/heads/42-task-old-title", remote.stdout)

        registry = self.run_block(self.find_block("git worktree list --porcelain"))
        self.assertIn("42-PROGRESSING", registry.stdout)

        self.remove_store_version()
        versioned = self.run_block(self.find_block("tasks config set store_version"))
        self.assertIn("Set store_version = 1", versioned.stdout)
        self.assertIn("1", versioned.stdout.splitlines())
        committed = self.run_block(self.find_block("Set vNext store format version"))
        self.assertIn("Set vNext store format version", committed.stdout)

        self.move_record_to_review()
        self.add_task_change()
        self.run_block(self.find_block("rm -f .tasks/review/42-task-old-title"))
        audit = self.run_block(self.find_block("tasks audit 42", "tasks review 42"))
        self.assertIn("Audit log created for task 42", audit.stdout)
        self.assertIn("all 1 patch(es) reviewed", audit.stdout)

        reviewed = self.run_block(self.find_block("tasks modify 42 --reviewed"))
        self.assertIn("Review finalized", reviewed.stdout)
        verified = self.run_block(self.find_block("tasks verify 42 --proof"))
        self.assertIn("verified", verified.stdout)
        promoted = self.run_block(self.find_block("tasks modify 42 --regression-check"))
        self.assertIn("Modified: [42]", promoted.stdout)

        approved = self.run_block(self.find_block("tasks modify 42 --approve"))
        self.assertIn("Modified: [42]", approved.stdout)
        approval = self.run_block(self.find_block('assert m["Ap"] == "APPROVED"'))
        self.assertEqual(approval.stdout, "")
        formats = self.run_block(self.find_block('assert "patch_sha256" in a'))
        self.assertEqual(formats.stdout, "")

        floor = self.run_block(self.find_block("cat .tasks/.task_counter"))
        self.assertIn("42", floor.stdout)
        cleanup = self.run_block(self.find_block("rm -f .tasks/.task_counter"))
        self.assertEqual(cleanup.returncode, 0)
        self.assertFalse((self.project / ".tasks" / ".task_counter").exists())
        scratch = self.run_block(self.find_block("git -C .tasks clean -ndX"))
        self.assertEqual(scratch.returncode, 0)

    def test_branch_rename_without_a_worktree_example_executes(self):
        self.create_fixture()
        self.run_git("branch", "42-task-old-title", "main")
        renamed = self.run_block(self.find_block("git branch -m 42-task-old-title"))
        self.assertEqual(renamed.returncode, 0)
        branches = self.run_git("branch", "--format=%(refname:short)")
        self.assertIn("42-PROGRESSING", branches.stdout)
        self.assertNotIn("42-task-old-title", branches.stdout)

    def test_removed_surface_and_help_examples_execute(self):
        removed = self.run_block(
            self.find_block("test_removed_files_are_absent_and_not_referenced")
        )
        self.assertIn("OK", removed.stdout + removed.stderr)
        commands = self.run_block(self.find_block("hammer tasks -h", "hammer guard -h"))
        self.assertIn("usage", commands.stdout.lower())
        self.assertEqual(commands.stdout.count("usage"), 4)

    def test_final_validation_commands_except_project_wide_check_execute(self):
        self.create_fixture()
        version = self.run_hammer("tasks", "--version")
        self.assertIn("tasks version 1.0.0", version.stdout)
        listed = self.run_hammer("tasks", "-j", "list")
        payload = json.loads(listed.stdout)
        self.assertTrue(payload["success"])
        doctor = self.run_hammer("tasks", "doctor")
        self.assertEqual(doctor.returncode, 0, doctor.stdout + doctor.stderr)
        status = self.run_git("-C", ".tasks", "status", "--short")
        self.assertEqual(status.stdout, "")

    def test_guide_documents_every_manual_conversion_and_no_auto_migration(self):
        guide = GUIDE.read_text(encoding="utf-8")
        conversions = {
            "legacy live state": ".tasks/live/",
            "record version": "Set `Rv` to `2`",
            "legacy branch": "<numeric-id>-PROGRESSING",
            "legacy approval": "`ApMd5` map",
            "current approval": "`ApSha256` map",
            "legacy receipt": "receipt containing `md5`",
            "current receipt": "`sha256`, `bytes`, `seq`, and `prev_hash`",
            "legacy patch digest": "`patch_hash`",
            "current patch digest": "`patch_sha256`",
            "legacy counter": ".task_counter",
            "legacy manifest": "worktrees.json",
            "removed promote command": "no longer accepts its removed `promote`",
            "removed source files": "tests/test_removed_surface_user.py",
        }
        for area, text in conversions.items():
            with self.subTest(area=area):
                self.assertIn(text, guide)

        self.assertIn("does not migrate stores or records automatically", guide)
        self.assertIn("require a complete new review and approval", guide)
        self.assertNotIn("hammer tasks migrate", guide)
        self.assertNotIn("hammer migrate", guide)

        errors = json.loads((PROJECT_ROOT / "data" / "errors.json").read_text())
        for code in (
            "STORE_VERSION_UNSUPPORTED",
            "RECORD_VERSION_UNSUPPORTED",
            "LEGACY_STORE_LAYOUT_UNSUPPORTED",
            "LEGACY_RECORD_UNSUPPORTED",
        ):
            with self.subTest(error_code=code):
                self.assertIn(code, guide)
                self.assertIn(code, errors)

    def test_documentation_links_resolve(self):
        for document in (
            PROJECT_ROOT / "README.md",
            PROJECT_ROOT / "docs" / "TROUBLESHOOTING.md",
        ):
            text = document.read_text(encoding="utf-8")
            for target in re.findall(r"\[[^]]+\]\(([^)#]+)(?:#[^)]+)?\)", text):
                if "://" in target or target.startswith("mailto:"):
                    continue
                resolved = (document.parent / target).resolve()
                with self.subTest(document=document.name, target=target):
                    self.assertTrue(resolved.exists(), f"broken link: {target}")


if __name__ == "__main__":
    unittest.main()
