Read-only pass, 2026-11-26, against main a9094307. Sources: tasks_ai/pipeline_hooks.py
(ProdReadyCheckHook :344-485), tasks_ai/git_service.py (merge_branches :424-445,
_merge_branches_locked :447-541, promote_task stage merges :815-832),
tasks_ai/utils.py (merge_lock :58-78, merge lock is a blocking flock at :67),
tests/test_prod_ready_check.py, plus the 499 task record in upgrade-work.

Findings:
- The check mutates no shared ref until `merge_branches` (:468), so it is safe outside the lock.
- Task-local stage merges (`git_service.py:826`) also take the shared lock with
  `cwd=wt_path`, which is why one check blocks unrelated worktrees, not just funnel merges.
- `merge_branches` already enforces `expected_target`/`expected_source` after the lock is
  taken (`:477-495`), so moving the check out only widens the fail-closed window and cannot
  let a stale base through.
- `before` (pre-merge target sha) is captured at `git_service.py:505` and is the correct
  rollback fallback if the fetch of origin/<target> fails.
- No existing test asserts lock hold duration across the check; new coverage needed.