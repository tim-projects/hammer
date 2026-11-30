---
Task: 551-task-done-transition-leaves-review
---

- Progress:
  - Reproduced in a throwaway store: moving a task REVIEW -> STAGING -> PR deleted the tracked `review/<id>/patches/*.patch` set (PRPatchRefreshHook regenerates against provisioning) and left nine ' D' entries pending; a later DONE move inherited them.
  - Root cause: move_logic's store commit (tasks_ai/commands/move.py) scoped the task record, the old state folder, the .ops staging copy and the audit sibling, but not review/<id>/patches - the directory the move's own enter hooks (PRPatchRefreshHook on STAGING->PR, ReviewDiffHook on entering REVIEW, CleanupReviewArtifactsHook on demotion) rewrite.
  - Fix: pass review_patch_dir(cli, new_filepath) to commit_task_paths so the same transaction closes out the deletions it caused. 'git add review/<id>/patches' stages the deleted tracked paths as long as the directory itself still exists (the generator empties it, not removes it).
  - Regression test: tests/test_store_writes.py::TestCheckpointStoreWrites::test_done_transition_commits_review_patch_deletions - fails without the fix (the PR move commit has no review/ paths), passes with it, and asserts the store porcelain is empty after the DONE move.
  - Note: tests/test_store_writes.py is NOT in the pinned pytest list, so the pinned suite does not execute the new test; the pinned suite itself passes (111 passed, 1 skipped).
  - Pre-existing, unrelated to 551 (both fail with the fix reverted): test_move_clears_legacy_ops_copy and test_archive_hook_pushes_only_the_archived_task fail because the store .gitignore ignores /.ops/ (task 539, commit d3a0c4b1), so 'git add .ops/staging' is refused and _stageable's disk-or-index check does not catch ignored paths. Filed as task 553.
- Blocker (2026-11-30): the PROGRESSING -> TESTING gate failed with "Fix the failed test validation check (exit code unknown)". Re-ran `./hammer check test --json` in the worktree: pytest times out after 300s (default) and the gate's run_all budget is 1800s, while the pinned suite takes ~70 min on this machine because three other hammer-agent sessions (pids 3138983, 3309482, 3310023) are running pytest concurrently in the same checkout. The failure is contention, not a test failure:
  - the same pinned suite run in the main checkout with this exact change passed: 111 passed, 1 skipped;
  - tests/test_store_writes.py in the worktree: 18 passed, only the two pre-existing .ops-ignore failures (task 553);
  - ruff lint + ruff format pass; pyright is not installed in this environment (`python3 -m pyright` -> No module named pyright), so the typecheck tool cannot run for any task here.
  Retry the move when the concurrent pytest runs finish.
- Update: the BLOCKED move also stopped at the same validation gate (every exit from PROGRESSING runs the full validation), so the task stays PROGRESSING. Nothing is wrong with the change; the gate cannot complete while three concurrent hammer-agent pytest runs saturate the machine (pinned suite ~70 min vs the validator's 1800s budget) and pyright is absent from this environment.
