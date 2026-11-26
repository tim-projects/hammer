Two defects found reviewing task 499 (merged to main as a9094307):

1. Lock held for the whole check. `tasks_ai/pipeline_hooks.py:344-485` (ProdReadyCheckHook):
   the entire body runs under `with merge_lock(repo_root)` at line 377. The slow part --
   detached check worktree (`worktree add --detach`, :400), detached merge of provisioning
   (:413-431), `check.py all` (:433) -- moves no shared ref; only `merge_branches` at :468
   does, and it re-verifies first. But `merge_lock` is a blocking flock
   (`tasks_ai/utils.py:67`), so every other `merge_branches` waits the full ~12 min --
   including task-local stage merges invoked with `cwd=wt_path`
   (`tasks_ai/git_service.py:826`). Restructure: fetch/verify/worktree/check unlocked, then
   re-fetch + re-verify + merge under the lock. Fail-closed is preserved because the
   post-check fetch still compares `base` (= origin/<default>) and the `provisioning` sha,
   and `expected_source`/`expected_target` are enforced inside the merge
   (`git_service.py:477-495`). Keep the verification inside the lock so a waiter re-checks
   after acquiring, not before waiting.
2. Rejected push bricks the retry. `tasks_ai/git_service.py:532-539`: on push failure
   `PipelinePushError` is raised with the local target still pointing at the rejected merge
   commit. The hook retries with `pull=False, expected_target=base` where base is the newly
   fetched origin head (`pipeline_hooks.py:473-475`), so the check at `git_service.py:487-495`
   raises `PipelineMergeConflict` on every retry until an operator runs
   `git reset --hard origin/<target>` by hand. Fix in the shared code: when the push is
   rejected, `git fetch origin <target>` and `reset --hard <target>` back to the remote head
   (fallback: the pre-merge sha captured at `git_service.py:505`) before raising.

Out of scope (separate follow-up): skipping the shared merge lock for task-local merges
(`cwd != main_repo_root`) — unrelated to this task.
