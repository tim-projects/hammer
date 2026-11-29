---
Task: 517-task-harden-the-funnel-merge-path-a
---

Implemented the four funnel hardening fixes:
- Guarded rejected-push rollback with `merge-base --is-ancestor`; unpushed local commits now survive and trigger the expected-target conflict on retry.
- Added the already-merged production-check fast path and an atomic shared in-flight marker with explicit `PROD_CHECK_IN_FLIGHT` messaging and cleanup on every exit.
- Removed the lock fallback's `makedirs`; unavailable git now uses the repository root without touching a file-typed `.git`.
- Added regression coverage in `tests/test_prod_ready_check.py` and `tests/test_merge_lock_guard.py`.

Validation: focused pytest passed (26 tests); `./hammer check all` passed lint, test, typecheck, and format.

## Review resolution (post-demotion, 2026-11-29)

Manual review of the PR patch set raised five findings. Disposition:

1. **Stale marker after an uncatchable kill** — real. The `O_EXCL` marker + `finally` removal could strand
   `.tasks/.ops/.prod-ready-check.inflight` after SIGKILL/container death, blocking every later
   PROVISIONING -> DONE and leaving task-store residue. Already remediated on main by task 519
   (advisory flock in the store's git common dir, `utils.py:task_store_lock_dir` /
   `acquire_nonblocking_lock` / `release_lock`, `pipeline_hooks.py` in-flight block). Verified on this
   branch: no marker code and no `.ops` residue remain. No new code needed — re-implementing a marker
   here would regress 519.
2. **Weak lock-fallback test** — real. `test_merge_lock_fallback_accepts_file_git_without_git` proved
   only "no exception". Strengthened: it now resolves `_merge_lock_dir(worktree)` with git unavailable
   and asserts `hammer-merge.lock` is created there. 519's
   `test_unavailable_git_linked_worktrees_share_the_same_lock` additionally asserts the linked worktree
   resolves the same common dir as the main checkout, so the hidden property is now asserted twice.
3. **Test name overclaims** — real. `test_already_merged_provisioning_skips_check_and_runs_merge_path`
   relied on `main == origin/main`, trivially true after the test's own push. It now wraps
   `cli.git.merge_branches`, asserts exactly one call, and asserts its first two args are
   `("provisioning", "main")` — the merge path is proven, not assumed.
4. **Retry semantics after guarded rollback** — intended and already covered: parking the target at the
   pre-merge sha makes the retry raise `PipelineMergeConflict` so an operator reconciles the local
   commits instead of the merge silently proceeding without them. No code change.
5. **Approval signs a stale patch snapshot** — process issue. The PR patch set was generated against the
   older branch tip; the record now re-enters the funnel from PROGRESSING so the patch set is regenerated
   from the current branch before any approval is requested.

Validation after the edits:
- `pytest tests/test_prod_ready_check.py::ProdReadyCheckTest::test_already_merged_provisioning_skips_check_and_runs_merge_path tests/test_prod_ready_check.py::ProdReadyCheckTest::test_second_concurrent_done_check_fails_fast_and_releases_lock tests/test_prod_ready_check.py::ProdReadyCheckTest::test_production_lock_is_released_when_owner_is_killed tests/test_merge_lock_guard.py::MergeLockGuardTest::test_merge_lock_fallback_accepts_file_git_without_git tests/test_merge_lock_guard.py::MergeLockGuardTest::test_unavailable_git_linked_worktrees_share_the_same_lock` — 5 passed.
