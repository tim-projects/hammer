# Research findings

## Scope traced

The fix reaches four source paths and their shared callers:

- `tasks_ai/commands/list.py`: task-card discovery and the non-JSON problem-task scan.
- `tasks_ai/cli.py`: `TasksCLI._reconcile_scan()` and `TasksCLI._reconcile_archive_all()`.
- `tasks_ai/commands/cleanup.py`: branch cleanup and merged-worktree cleanup.
- `tasks_ai/commands/doctor.py`: per-record branch verdicts and worktree-path validation.
- `tasks_ai/worktree_manager.py`: shared `remove_task_worktree()` behavior used by cleanup and the archive hook.
- `tasks_ai/guard_engine.py`: `PROMOTED_STATES`, `scan()`, and `verdict()` semantics used by doctor and pipeline gates.
- Existing tests: `tests/test_doctor_review_patch_storage.py`, `tests/test_doctor_guard_anomalies.py`, `tests/test_task_naming_user.py`, `tests/test_robustness.py`, `tests/test_guard.py`, and `tests/release_matrix.json`.

The recovered evidence remains directly available at:

- `recovered/tracked-changes.patch`
- `recovered/index-changes.patch` (empty at capture time)

No online research is needed for these defects: the local source, guard contract, tests, Git history, and live read-only board output are authoritative.

## F1 — Numeric review artifact directories become phantom task cards

### Evidence

- `STATE_FOLDERS` maps `REVIEW` to the `review` directory, which contains both task records and canonical numeric patch-storage directories such as `review/42/patches/`.
- `tasks_ai/commands/doctor.py` already excludes numeric `REVIEW` directories in both discovery loops (`tasks_ai/commands/doctor.py:50` and `tasks_ai/commands/doctor.py:89`).
- `tasks_ai/commands/list.py` has no equivalent exclusion. It attempts `FM.load()` on every directory and then emits a card even when metadata is absent, using `No Title` as the fallback (`tasks_ai/commands/list.py:55`).
- The current board has 54 numeric review directories and 54 `No Title` cards in the `REVIEW` group. No numeric review directory contains `meta.json`.
- `FM.load()` returns an empty, non-corrupted task for a directory without `meta.json`, explaining why the list path silently renders these artifacts instead of rejecting them (`tasks_ai/file_manager.py:21-66`).
- The problem-task scan has the same discovery flaw and would report numeric patch storage as corrupted metadata.

### Root cause

Task discovery in `list.py` does not distinguish task records from canonical numeric review-patch storage, while doctor already has that distinction.

### Required change and test boundary

- Apply the same numeric-`REVIEW` exclusion to both list loops.
- Preserve all numeric review directories and their patch contents.
- Add a list regression proving a numeric review artifact is absent from both task cards and the problem-task scan. The existing doctor test does not cover `list.py`.

## F2 — Reconciliation uses the wrong Git relation

### Evidence

- `_reconcile_scan()` computes `merge-base(branch_sha, default_branch)` and compares that result with the default branch tip (`tasks_ai/cli.py:1173-1180`).
- `_reconcile_archive_all()` repeats the same relation (`tasks_ai/cli.py:1242-1246`).
- If the branch tip is an ancestor of the default branch, the merge base is the branch tip, not the default branch tip. The comparison therefore rejects an already-contained branch.
- The repository already has the correct shared primitive: `GitService.is_ancestor(source, target)` uses `git merge-base --is-ancestor` (`tasks_ai/git_service.py:112-118`).
- The recovered patch changes both sites to `merge-base --is-ancestor`; this is the correct Git relation. `_reconcile_single()` has separate remote/push logic and is not part of this defect.

### Required change and test boundary

- Use ancestry semantics in both scan and archive-all paths.
- Test both sides: a branch contained in the default branch is recognized, while an unrelated branch is rejected.
- Preserve dry-run behavior and existing workflow gates.

## F3 — Cleanup performs redundant Git/network work and reports false success

### Evidence

- Cleanup lists every branch, runs one ancestry process per branch, and then runs `git status --porcelain <branch>` per merged branch (`tasks_ai/commands/cleanup.py:40-72`).
- `git status --porcelain <branch>` treats `<branch>` as a pathspec in the current checkout; it does not inspect the branch's worktree. A direct Git check returned empty output for a branch with a different name, so the claimed dirty-state safeguard is ineffective.
- Cleanup then calls `GitService.is_merged()` for every worktree (`tasks_ai/commands/cleanup.py:74-86`). Outside dev mode, `is_merged()` runs `git fetch --all` before each call (`tasks_ai/git_service.py:120-154`), producing hundreds of subprocesses and network fetches on a large board.
- `WorktreeManager.remove_task_worktree()` calls `is_merged()` again, performs `git worktree remove` without `--force`, ignores the removal result, attempts branch deletion, and returns/logs success even when Git refused removal (`tasks_ai/worktree_manager.py:234-277`).
- Git confirms `git worktree remove <path>` refuses a dirty worktree with exit code 128 unless `--force` is supplied. This is the real protection against deleting dirty checked-out work.
- The branch-cleanup phase currently appends a branch to `cleaned` without checking whether `git branch -d` succeeded.
- `remove_task_worktree()` is also called by `ArchivedCommitHook` with `force=True` (`tasks_ai/pipeline_hooks.py:603-616`), so any correction to its return/removal semantics must preserve that caller.

### Required change and test boundary

- Obtain merged branches in one batched Git query and reuse that set for branch/worktree decisions.
- Avoid repeated remote fetches in cleanup. The local ancestry relation is sufficient for the cleanup target already used by the branch phase.
- Keep non-forced worktree removal so dirty work is retained. Report the worktree as removed only when Git actually removed it.
- Check `git branch -d` return status and do not report a failed deletion as cleaned.
- Make `remove_task_worktree()` return truthful success/failure to its cleanup caller, or keep equivalent truthful handling inside cleanup without weakening the archive hook.
- Add focused tests for bounded Git calls, dirty checked-out work retention, and failed branch/worktree deletion not being reported as cleaned.

## F4 — Doctor applies a promoted-state branch requirement to every historical record

### Evidence

- Doctor collects `(task_id, branch)` for every discovered task and calls `engine.verdict(..., to_state="TESTING")` for every one (`tasks_ai/commands/doctor.py:117` and `tasks_ai/commands/doctor.py:293-303`).
- `GuardEngine._lookup()` emits `GUARD_BRANCH_MISSING` whenever the requested target state is in `PROMOTED_STATES` and the local branch does not exist (`tasks_ai/guard_engine.py:50` and `tasks_ai/guard_engine.py:621-632`).
- Historical `BACKLOG`, `READY`, `DONE`, `ARCHIVED`, and `REJECTED` records can legitimately outlive their local branch after cleanup or rejection. Requiring the `TESTING` branch for each produces false missing-branch findings.
- The current pipeline includes `PR` and `PROVISIONING`, but `PROMOTED_STATES` currently ends at `DONE`/`ARCHIVED`; the state contract is stale (`tasks_ai/constants.py:100-105`, `tasks_ai/guard_engine.py:50`).
- Completed task 320 established that guard findings are report-only and doctor must delegate to the guard as the single source of truth. Doctor must not weaken guard checks or invent a second branch-existence implementation.

### State matrix

- Require a local task branch for active work: `PROGRESSING`, `TESTING`, `REVIEW`, `STAGING`, `PR`, and `PROVISIONING`.
- Do not require it for historical/non-work states: `BACKLOG`, `READY`, `DONE`, `ARCHIVED`, `REJECTED`, and `BLOCKED` unless the pipeline contract explicitly changes that rule.
- The pipeline's promotion boundary into `TESTING` already requires the task branch. `PR` and `PROVISIONING` must be reflected in the shared promoted-state contract rather than hard-coded only in doctor.

### Performance evidence

- `get_worktree_path()` runs `git worktree list --porcelain` through `_task_worktrees()` for every task (`tasks_ai/worktree_manager.py:83-87` and `tasks_ai/worktree_manager.py:30-81`).
- Doctor therefore repeats the same Git enumeration once per record.
- In addition, `engine.scan()` refreshes once, but each subsequent `engine.verdict()` calls `refresh()` again (`tasks_ai/guard_engine.py:562-567` and `tasks_ai/guard_engine.py:331+`). Filtering historical records reduces these calls, but the remaining implementation should avoid one full guard refresh per active task if the goal is bounded diagnostics.
- The recovered patch caches worktree paths once, which is valid, but does not address the repeated `verdict()` refresh. The final implementation should reuse one refreshed guard snapshot/bulk lookup while preserving the guard as the source of truth.

### Required change and test boundary

- Define the active branch-required state set in the shared state/guard contract and use it consistently.
- Enumerate registered worktrees once per doctor invocation.
- Reuse one refreshed guard snapshot or one bulk guard query for per-task branch verdicts.
- Test that a missing branch is reported for each active state, not reported for historical states, and that worktree discovery is called once.

## Historical and safety constraints

- Numeric review patch storage is evidence and must not be deleted or renamed by this fix.
- Existing task records and metadata must not be rewritten merely to satisfy diagnostics.
- Doctor without `--fix` remains read-only; structural guard findings remain report-only.
- Cleanup must not use forced worktree removal for ordinary cleanup and must not delete a dirty checked-out worktree.
- Cleanup and reconcile dry runs must not archive, delete branches, remove worktrees, or mutate task records.
- The recovered `AGENTS.md` hunk is unrelated and must not be imported.
- The recovered cleanup hunk is evidence, not a safe final implementation, because it removes the ineffective status check without adding truthful removal-result handling and still lets `remove_task_worktree()` report false success.

## Recommended focused test locations

- Add list artifact coverage alongside the existing doctor artifact test or in a focused task-board diagnostics test.
- Add reconciliation ancestry cases to the focused reconciliation coverage.
- Add cleanup safety/call-count cases near the existing cleanup coverage in `tests/test_robustness.py`.
- Add doctor active-state and single-enumeration cases near `tests/test_doctor_guard_anomalies.py` / `tests/test_doctor_review_patch_storage.py`.
- Update `tests/release_matrix.json` only if the focused test file changes the declared public-workflow or safety-guarantee mapping.
