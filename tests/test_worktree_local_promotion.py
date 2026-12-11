import os
import shutil
import subprocess
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor

from tasks_ai.cli_errors import PipelineDirtyWorktree, PipelineMergeConflict
from tasks_ai.git_service import GitService
from tasks_ai.pipeline import PipelineService


def git(*args, cwd, check=True):
    return subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=check
    )


class WorktreeLocalPromotionTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="worktree_local_promotion_")
        self.repo = os.path.join(self.root, "repo")
        os.makedirs(self.repo)
        git("init", "-b", "main", cwd=self.repo)
        git("config", "user.email", "test@example.com", cwd=self.repo)
        git("config", "user.name", "Test User", cwd=self.repo)
        git("config", "commit.gpgsign", "false", cwd=self.repo)
        with open(
            os.path.join(self.repo, "README.md"), "w", encoding="utf-8"
        ) as handle:
            handle.write("base\n")
        git("add", "README.md", cwd=self.repo)
        git("commit", "-m", "base", cwd=self.repo)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def create_task(self, task_id):
        branch = f"{task_id}-task-example"
        git("checkout", "-b", branch, cwd=self.repo)
        with open(
            os.path.join(self.repo, f"{task_id}.txt"), "w", encoding="utf-8"
        ) as handle:
            handle.write(f"task {task_id}\n")
        git("add", f"{task_id}.txt", cwd=self.repo)
        git("commit", "-m", f"task {task_id}", cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        worktree = os.path.join(self.root, f"worktree-{task_id}")
        git("worktree", "add", worktree, branch, cwd=self.repo)
        return branch, worktree

    def service_for(self, worktrees):
        context = types.SimpleNamespace(
            repo_root=self.repo,
            main_repo_root=self.repo,
            tasks_path=self.repo,
            dev=True,
        )
        service = GitService(context)
        service._worktree_manager = types.SimpleNamespace(
            get_worktree_path=lambda task_id: worktrees.get(str(task_id)),
            get_worktree_branch=lambda task_id: None,
            stage_branch=lambda task_id, stage: f"{task_id}-{stage}",
            validate_stage_transition=lambda task_id, stage: None,
            transition_stage=lambda task_id, stage: worktrees.get(str(task_id)),
            task_metadata=lambda task_id: {},
        )
        return service

    def task(self, task_id, branch):
        return types.SimpleNamespace(metadata={"Id": task_id, "Br": branch})

    def local_refs(self):
        result = git("for-each-ref", "--format=%(refname)", "refs/heads", cwd=self.repo)
        return set(result.stdout.splitlines())

    def current_branch(self, cwd):
        return git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd).stdout.strip()

    def commit_on_branch(self, branch, worktree, name, content):
        git("checkout", branch, cwd=worktree)
        with open(os.path.join(worktree, name), "w", encoding="utf-8") as handle:
            handle.write(content)
        git("add", name, cwd=worktree)
        git("commit", "-m", f"commit {name}", cwd=worktree)
        return git("rev-parse", "HEAD", cwd=worktree).stdout.strip()

    def is_ancestor(self, commit, branch):
        return (
            git(
                "merge-base",
                "--is-ancestor",
                commit,
                branch,
                cwd=self.repo,
                check=False,
            ).returncode
            == 0
        )

    def worktree_branches(self):
        result = git("worktree", "list", "--porcelain", cwd=self.repo)
        entries = {}
        path = None
        for line in result.stdout.splitlines():
            if line.startswith("worktree "):
                path = line.removeprefix("worktree ")
            elif line.startswith("branch refs/heads/"):
                entries[path] = line.removeprefix("branch refs/heads/")
        return entries

    def test_stage_promotions_only_add_task_local_refs(self):
        branch, worktree = self.create_task(481)
        service = self.service_for({"481": worktree})
        task = self.task(481, branch)
        before = self.local_refs()

        for state, stage in (
            ("TESTING", "TESTING"),
            ("STAGING", "STAGING"),
            ("PR", "PR"),
        ):
            service.promote_task(task, state)
            after = self.local_refs()
            self.assertEqual(after - before, {f"refs/heads/481-{stage}"})
            before = after
            self.assertEqual(self.current_branch(self.repo), "main")
            self.assertEqual(self.current_branch(worktree), f"481-{stage}")
            worktree_branches = self.worktree_branches()
            self.assertEqual(worktree_branches[self.repo], "main")
            self.assertEqual(worktree_branches[worktree], f"481-{stage}")

    def test_dirty_worktree_refuses_promotion_without_creating_commits(self):
        branch, worktree = self.create_task(493)
        service = self.service_for({"493": worktree})
        task = self.task(493, branch)
        with open(
            os.path.join(worktree, "pending.txt"), "w", encoding="utf-8"
        ) as handle:
            handle.write("uncommitted\n")
        before = git("rev-list", "--count", "HEAD", cwd=self.repo).stdout.strip()

        for target in ("TESTING", "STAGING", "PR", "PROVISIONING", "DONE"):
            with self.subTest(target=target):
                with self.assertRaises(PipelineDirtyWorktree) as raised:
                    service.promote_task(task, target)
                self.assertEqual(raised.exception.task_id, 493)
                self.assertEqual(raised.exception.paths, ["pending.txt"])

        after = git("rev-list", "--count", "HEAD", cwd=self.repo).stdout.strip()
        self.assertEqual(before, after)
        self.assertEqual(
            git("status", "--porcelain", cwd=worktree).stdout.strip(), "?? pending.txt"
        )

    def test_clean_worktree_still_promotes(self):
        branch, worktree = self.create_task(493)
        service = self.service_for({"493": worktree})
        task = self.task(493, branch)

        service.promote_task(task, "TESTING")

        self.assertTrue(self.is_ancestor(branch, "493-TESTING"))
        self.assertEqual(git("status", "--porcelain", cwd=worktree).stdout.strip(), "")

    def test_missing_stage_ref_starts_at_previous_tip(self):
        branch, worktree = self.create_task(481)
        service = self.service_for({"481": worktree})

        service.promote_task(self.task(481, branch), "STAGING")

        source_tip = git("rev-parse", branch, cwd=self.repo).stdout.strip()
        stage_tip = git("rev-parse", "481-STAGING", cwd=self.repo).stdout.strip()
        self.assertEqual(stage_tip, source_tip)

    def test_demotion_syncs_task_local_refs_for_each_target(self):
        branch, worktree = self.create_task(485)
        service = self.service_for({"485": worktree})
        task = self.task(485, branch)

        service.promote_task(task, "TESTING")
        testing_commit = self.commit_on_branch(
            "485-TESTING", worktree, "testing.txt", "testing\n"
        )
        service.promote_task(task, "STAGING")
        staging_commit = self.commit_on_branch(
            "485-STAGING", worktree, "staging.txt", "staging\n"
        )
        service.promote_task(task, "PR")
        pr_commit = self.commit_on_branch("485-PR", worktree, "pr.txt", "pr\n")
        main_commit = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        git("update-ref", "refs/remotes/origin/main", main_commit, cwd=self.repo)

        cases = (
            ("TESTING", testing_commit, staging_commit),
            ("STAGING", staging_commit, pr_commit),
            ("PR", pr_commit, None),
            ("PROGRESSING", pr_commit, None),
        )
        for target, included, excluded in cases:
            with self.subTest(target=target):
                service.demote_task(task, target)
                self.assertTrue(self.is_ancestor(included, branch))
                if excluded:
                    self.assertFalse(self.is_ancestor(excluded, branch))
                self.assertEqual(self.current_branch(worktree), f"485-{target}")

                promotion_target = target if target != "PROGRESSING" else "TESTING"
                service.promote_task(task, promotion_target)
                self.assertTrue(self.is_ancestor(branch, f"485-{promotion_target}"))

    def test_repromotion_preserves_branch_only_change_in_pr_and_provisioning(self):
        branch, worktree = self.create_task(577)
        service = self.service_for({"577": worktree})
        task = self.task(577, branch)

        for state in ("TESTING", "STAGING", "PR"):
            service.promote_task(task, state)
        service.demote_task(task, "STAGING")
        self.commit_on_branch(branch, worktree, "branch-only.txt", "keep me\n")
        self.assertNotEqual(
            git(
                "show",
                "577-TESTING:branch-only.txt",
                cwd=self.repo,
                check=False,
            ).returncode,
            0,
        )

        for state in ("TESTING", "STAGING", "PR"):
            service.promote_task(task, state)
            self.assertTrue(self.is_ancestor(branch, f"577-{state}"))
            self.assertEqual(
                git(
                    "show",
                    f"577-{state}:branch-only.txt",
                    cwd=self.repo,
                ).stdout,
                "keep me\n",
            )

        service.merge_pr_into_provisioning("577-PR")
        self.assertEqual(
            git("show", "provisioning:branch-only.txt", cwd=self.repo).stdout,
            "keep me\n",
        )

    def test_demotion_conflict_reports_paths_and_leaves_worktree_clean(self):
        branch, worktree = self.create_task(485)
        service = self.service_for({"485": worktree})
        task = self.task(485, branch)
        service.promote_task(task, "TESTING")

        self.commit_on_branch(branch, worktree, "README.md", "task version\n")
        self.commit_on_branch("485-TESTING", worktree, "README.md", "stage version\n")
        git("checkout", branch, cwd=worktree)

        with self.assertRaises(PipelineMergeConflict) as raised:
            service.demote_task(task, "TESTING")

        self.assertEqual(raised.exception.paths, ["README.md"])
        self.assertEqual(git("status", "--porcelain", cwd=worktree).stdout.strip(), "")
        merge_head = git(
            "rev-parse", "--verify", "MERGE_HEAD", cwd=worktree, check=False
        )
        self.assertNotEqual(0, merge_head.returncode)
        unmerged = git("ls-files", "--unmerged", cwd=worktree)
        self.assertEqual(unmerged.stdout.strip(), "")

    def test_create_stage_refs_survives_forced_promotion(self):
        """Stage refs must be created even when --force bypasses conflict checks.

        Regression test: forced promotion used to skip the whole git transition,
        so a later non-forced promotion failed with STAGE_REF_NOT_MERGED.
        """
        branch, worktree = self.create_task(491)
        service = self.service_for({"491": worktree})

        # Simulate move.py's forced path: create refs first, then skip checks.
        for stage in ("TESTING", "STAGING", "PR"):
            stage_order = {
                "TESTING": ["TESTING"],
                "STAGING": ["TESTING", "STAGING"],
                "PR": ["TESTING", "STAGING", "PR"],
            }[stage]
            service._create_stage_refs("491", branch, worktree, stage_order, stage)
            self.assertIn(f"refs/heads/491-{stage}", self.local_refs())

        # A later non-forced promotion must not see missing stage refs.
        pipeline = PipelineService(service)
        for source, target in (
            ("491-TESTING", "491-STAGING"),
            ("491-STAGING", "491-PR"),
        ):
            self.assertTrue(pipeline.git.is_merged(source, target))

    def test_check_main_divergence_tolerates_strictly_ahead_local(self):
        """A local main strictly ahead of origin/main is not divergence."""
        _, worktree = self.create_task(492)
        service = self.service_for({"492": worktree})
        remote_tip = git("rev-parse", "main", cwd=self.repo).stdout.strip()
        git("update-ref", "refs/remotes/origin/main", remote_tip, cwd=self.repo)
        # Local main moves ahead of origin/main.
        git("checkout", "main", cwd=self.repo)
        with open(
            os.path.join(self.repo, "ahead.txt"), "w", encoding="utf-8"
        ) as handle:
            handle.write("ahead\n")
        git("add", "ahead.txt", cwd=self.repo)
        git("commit", "-m", "ahead", cwd=self.repo)

        synced, local, remote = service.check_main_divergence()
        self.assertTrue(synced)
        self.assertNotEqual(local, remote)

    def test_check_main_divergence_reports_real_divergence(self):
        _, worktree = self.create_task(493)
        service = self.service_for({"493": worktree})
        # Remote advances on its own.
        git("checkout", "-b", "upstream", cwd=self.repo)
        with open(
            os.path.join(self.repo, "remote.txt"), "w", encoding="utf-8"
        ) as handle:
            handle.write("remote\n")
        git("add", "remote.txt", cwd=self.repo)
        git("commit", "-m", "remote", cwd=self.repo)
        remote_commit = git("rev-parse", "HEAD", cwd=self.repo).stdout.strip()
        git("update-ref", "refs/remotes/origin/main", remote_commit, cwd=self.repo)
        git("checkout", "main", cwd=self.repo)
        # Local makes an unrelated commit.
        with open(
            os.path.join(self.repo, "local.txt"), "w", encoding="utf-8"
        ) as handle:
            handle.write("local\n")
        git("add", "local.txt", cwd=self.repo)
        git("commit", "-m", "local", cwd=self.repo)

        synced, _, _ = service.check_main_divergence()
        self.assertFalse(synced)

    def test_two_concurrent_promotions_both_succeed(self):
        branch_a, worktree_a = self.create_task(481)
        branch_b, worktree_b = self.create_task(482)
        service_a = self.service_for({"481": worktree_a})
        service_b = self.service_for({"482": worktree_b})

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    service_a.promote_task, self.task(481, branch_a), "TESTING"
                ),
                executor.submit(
                    service_b.promote_task, self.task(482, branch_b), "TESTING"
                ),
            ]
            for future in futures:
                future.result()

        self.assertEqual(self.current_branch(self.repo), "main")
        for task_id, branch in ((481, branch_a), (482, branch_b)):
            stage_tip = git(
                "rev-parse", f"{task_id}-TESTING", cwd=self.repo
            ).stdout.strip()
            source_tip = git("rev-parse", branch, cwd=self.repo).stdout.strip()
            self.assertEqual(stage_tip, source_tip)


if __name__ == "__main__":
    unittest.main()
