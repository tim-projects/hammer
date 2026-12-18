# BUG-18: Tasks pipeline loses review integrity and leaves duplicate state records

**Status:** OPEN
**Reported:** 2026-12-13
**Observed repo:** hammer-factory task 672
**Owning component:** tasks-ai task pipeline and integrity guard

## Incident

Normal promotion through REVIEW, STAGING, PR, PROVISIONING, and DONE produced `INTEGRITY_MISMATCH`. The installed tasks CLI skipped the audit-hash update during `verify` when `RegressionCheck=PASSED`, while the terminal gate still required that hash. A crashed transition also left an empty duplicate state record containing `{}` beside the real record, and the guard cache continued reporting that removed duplicate until `hammer guard rebuild`. During the production check, a concurrent terminal attempt advanced main after the validated base was captured.

Task 672 could not complete without supported demotion, review, re-verification, and re-promotion. Repeated terminal attempts were required, and the guard temporarily rejected valid moves.

## Required investigation

Determine the current root cause and whether each defect still exists in the installed tasks-ai code and board implementation. Inspect the supported move, audit, review, verify, modify, guard-cache rebuild, and terminal promotion paths. Reproduce in a safe fixture or scratch environment; do not mutate live task records or branches.

Cover these questions:

1. Does `verify` always refresh the cryptographic audit hash after proof, review, or regression-check changes?
2. Are failed moves cleaned up atomically so an empty `{}` duplicate record cannot remain beside the canonical record?
3. Does the guard observe filesystem changes or require an explicit rebuild after a failed transition cleanup?
4. Are concurrent terminal gates serialized, or can one advance `main` after another captures its validated base?
5. Which repository and task currently own each remaining defect?
6. Are task 672, its relevant task-local refs, and the live board now consistent?

## Required output

Append to this same document:

- findings and exact file/command evidence;
- root cause for each still-present defect;
- impact and whether the historical task 672 incident is already resolved;
- the smallest recommended implementation and regression-test plan;
- **Resolution:** findings;
- **Resolved:** timestamp;
- **Status:** RESOLVED or OPEN.

Do not modify production code, task records, branches, remotes, or deployment state.

## Investigation findings — 2026-12-17

### Executive result

The historical task 672 incident is resolved at the task level, but BUG-18 is **not resolved in the installed `tasks-ai` implementation**. Three of the reported defects remain reproducible:

1. `verify` does not refresh `.audit_hash` when `RegressionCheck=PASSED`.
2. A hard stop during a state move can leave the task in both the source and destination state folders.
3. The guard cache does not notice filesystem-only task-store changes and requires `hammer guard rebuild` after such a change.

The concurrent terminal-gate race is fixed in the installed code. Task 672 itself and its task-local refs are now consistent, but the live `hammer-factory` board is not globally consistent because task 684 still has duplicate state records.

### Evidence and current behavior

#### 1. Audit hash refresh — still defective

**Installed implementation:**

- `/home/vscode/git/tasks-ai/tasks_ai/commands/verify.py:19-38` loads the task, sets `is_auto_passed = task.metadata.get("Rc") == "PASSED"`, writes the new proof, and calls `cli.pipeline.update_audit_hash(...)` only when `is_auto_passed` is false. For an auto-passed task it logs `DEBUG: Skipping audit hash update for auto-passed task ...`.
- `/home/vscode/git/tasks-ai/tasks_ai/pipeline.py:396-417` hashes `criteria.md`, `verification_proof.log`, `reviews.json` when present, and the audit file.
- `/home/vscode/git/tasks-ai/tasks_ai/pipeline.py:427-507` requires that same hash. Its only `Rc=PASSED` bypass is for a task with no patch changes (`pipeline.py:436-440`). A patched task with `Rc=PASSED` still reaches the hash comparison.

**Safe isolated reproduction:**

```text
PYTHONPATH=. python3 /tmp/repro_bug18_verify.py
DEBUG: Skipping audit hash update for auto-passed task 901
✅ Task 901 verified.
{
  "hash_before": "9b75bfa8b9ce5e6df0f3f23d544e5656eb32a7e0b93f102b671bf3c9590b5287",
  "hash_after":  "9b75bfa8b9ce5e6df0f3f23d544e5656eb32a7e0b93f102b671bf3c9590b5287",
  "proof": "new proof after review\n",
  "integrity_result": "INTEGRITY_MISMATCH"
}
```

**Root cause:** the shortcut equates “regression check already passed” with “no audit hash is needed.” These are different conditions. `Rc=PASSED` can describe a task with real patch changes, while only an empty patch set is exempt from terminal audit integrity.

**Impact:** a new proof, changed review receipt, or changed audit input can leave the stored hash stale and block a valid STAGING/DONE promotion with `INTEGRITY_MISMATCH`.

#### 2. Failed-move cleanup — still not crash atomic

**Installed implementation:**

- `/home/vscode/git/tasks-ai/tasks_ai/commands/move.py:276-347` stages the task, commits the destination, and only then removes the source. The cleanup handler removes the staging copy and restores source metadata, but it cannot undo a destination already committed.
- The destination commit and source deletion are separate filesystem operations. A process termination between them leaves both folders visible.
- `/home/vscode/git/tasks-ai/tasks_ai/guard_engine.py:478-490` reports multiple folders as `GUARD_STATE_DUPLICATE` when their metadata is inconsistent.

**Safe isolated reproduction:**

```text
PYTHONPATH=. python3 /tmp/repro_bug18_move.py
{
  "error": "KeyboardInterrupt: simulated hard stop at source cleanup",
  "paths": [
    {"state": "progressing", "metadata": {"Id": 903, "St": "PROGRESSING", "Br": "903-PROGRESSING"}},
    {"state": "testing",    "metadata": {"Id": 903, "St": "TESTING",    "Br": "903-PROGRESSING"}}
  ],
  "staging_exists": false
}
```

The focused normal-exception regression passes:

```text
pytest -q tests/test_move_state_consistency.py::TestMoveStateConsistency::test_failed_move_to_blocked_restores_source_record
1 passed
```

That test covers a caught enter-hook failure, not an uncatchable termination after destination commit. The current code is therefore exception-safe but not crash-atomic.

**Live recurrence:** the later incident recorded in `/home/vscode/git/hammer-factory/.tasks/logs/BUGS.md:499-515` (BUG-37) shows that task 684's failed TESTING transition still left both `.tasks/testing/684-test-end-to-end-test-pm-uses-watch` and the progressing record. A duplicate-ID scan now finds:

```text
684
  .tasks/testing/684-test-end-to-end-test-pm-uses-watch
  .tasks/archived/684-test-end-to-end-test-pm-uses-watch
```

The archived record is the later reconciled copy; the stale TESTING record remains. `hammer tasks doctor --fix 684` cannot choose safely between two state folders, as recorded in the BUG-37 follow-up.

**Impact:** the guard rejects valid moves, the board can show a task in a stale state, and automatic repair can leave ambiguous state with no supported cleanup path.

#### 3. Guard filesystem observation — still defective

**Installed implementation:**

- `/home/vscode/git/tasks-ai/tasks_ai/guard_engine.py:332-425` has a steady-state fast path. It returns the cached report when the Git ref signature, tasks ref object, and ref count are unchanged. Filesystem state is re-read only after that cache invalidation condition changes.
- `/home/vscode/git/tasks-ai/tasks_ai/guard_engine.py:641-648` shows that `rebuild()` deletes the cache before rescanning; ordinary `scan()` does not.

**Safe isolated reproduction:**

```text
PYTHONPATH=. python3 /tmp/repro_bug18_guard.py
{
  "before_duplicate": [],
  "duplicate_detected_after_ref_change": [
    {
      "code": "GUARD_STATE_DUPLICATE",
      "task_id": 902,
      "detail": "id 902 exists in 2 state folders: progressing/902-task-example, testing/902-task-example"
    }
  ],
  "after_duplicate_removed_without_ref_change": [
    {
      "code": "GUARD_STATE_DUPLICATE",
      "task_id": 902,
      "detail": "id 902 exists in 2 state folders: progressing/902-task-example, testing/902-task-example"
    }
  ],
  "after_explicit_rebuild": []
}
```

This exactly reproduces the historical direction: the removed filesystem duplicate remains in the cached report until an explicit rebuild.

**Root cause:** cache freshness is derived only from Git refs, while duplicate state is derived from `.tasks` filesystem directories and metadata. The cache therefore cannot distinguish an unchanged Git ref set from changed task-store contents.

**Impact:** valid moves can be rejected using deleted state, and operators must know to run `hammer guard rebuild` manually after filesystem cleanup.

#### 4. Concurrent terminal gates — historical race is fixed

**Installed implementation:**

- `/home/vscode/git/tasks-ai/tasks_ai/pipeline_hooks.py:483-515` uses a nonblocking `hammer-prod-check.lock`; a concurrent production check gets `PROD_CHECK_IN_FLIGHT` rather than running concurrently.
- `/home/vscode/git/tasks-ai/tasks_ai/pipeline_hooks.py:565-594` reacquires the repository merge lock, refetches the default branch, and verifies the validated base, local target, and provisioning SHA before merging.
- `/home/vscode/git/tasks-ai/tasks_ai/git_service.py:476-486,558-574` serializes the merge itself and checks `expected_source` and `expected_target` immediately before merging. A changed base or provisioning tip fails closed.

**Focused regression evidence:**

```text
pytest -q \
  tests/test_prod_ready_check.py::ProdReadyCheckTest::test_second_concurrent_done_check_fails_fast_and_releases_lock \
  tests/test_prod_ready_check.py::ProdReadyCheckTest::test_production_lock_is_released_when_owner_is_killed \
  tests/test_prod_ready_check.py::AtomicDoneTransitionTest::test_expected_hook_exit_leaves_task_in_provisioning
3 passed
```

Together with the failed-move regression, the focused run was `4 passed in 18.74s`. The terminal race is therefore resolved in the installed code; it is not a remaining implementation defect.

#### 5. Ownership of remaining defects

- **Audit hash defect:** owned by the `tasks-ai` repository, specifically `tasks_ai/commands/verify.py` and `tasks_ai/pipeline.py`. No active `tasks-ai` task was found that explicitly owns the `Rc=PASSED` hash-refresh case. The old tasks 239/240 and 441/442 review-gate work is historical and does not cover this path.
- **Crash-atomic move defect:** owned by `tasks-ai`, specifically `tasks_ai/commands/move.py`. Task 360 addressed a two-folder visibility window but did not make the destination commit and source deletion crash-atomic. Task 362 (`362-issue-store-readers-take-no-lock-and`, PROGRESSING) adds shared reader locking and prevents readers from observing an in-flight writer, but it does not remove a duplicate left after process death and is not merged into installed `origin/main`.
- **Guard cache defect:** owned by `tasks-ai`, specifically `tasks_ai/guard_engine.py`. Task 597/598 concern rebuilding a migrated guard cache and stale type assumptions, not filesystem-only invalidation. Task 321 backlog work proposes state-duplicate doctor repair and cache re-derivation, but is not an active implementation owner.
- **Live task-684 residue:** owned by `hammer-factory` task-state data and the `tasks-ai` repair/doctor path. BUG-37 records that `tasks reconcile` archived the canonical task but could not remove the stale TESTING folder. `hammer-factory` task 678 owns a separate task-local stage-ref repair (BUG-21), not this duplicate record.
- **Historical task 672 implementation:** owned by `hammer-factory` task 672 and already DONE.

#### 6. Task 672 and live-board consistency

Task 672's own record and refs are consistent:

```text
hammer tasks -j show 672
state: DONE
branch: 672-PROGRESSING
RegressionCheck: PASSED
Reviewed: true
```

All local and remote task-local refs point to the same source commit:

```text
672-PROGRESSING          0b89578230320e5bf6b3f72451609e7a4e3cf06b
672-STAGING              0b89578230320e5bf6b3f72451609e7a4e3cf06b
672-TESTING              0b89578230320e5bf6b3f72451609e7a4e3cf06b
672-PR                   0b89578230320e5bf6b3f72451609e7a4e3cf06b
origin/672-PROGRESSING   0b89578230320e5bf6b3f72451609e7a4e3cf06b
origin/672-STAGING       0b89578230320e5bf6b3f72451609e7a4e3cf06b
origin/672-TESTING       0b89578230320e5bf6b3f72451609e7a4e3cf06b
origin/672-PR            0b89578230320e5bf6b3f72451609e7a4e3cf06b
```

The source commit and both recorded main merges are ancestors of current `main`:

```text
git merge-base --is-ancestor 0b89578 main  # exit 0
git merge-base --is-ancestor 3774c0c main  # exit 0
git merge-base --is-ancestor ad12714 main  # exit 0
```

The stored task-672 audit hash also matches a fresh calculation over `criteria.md`, `verification_proof.log`, `reviews.json`, and `.tasks/review/672.audit`:

```text
expected 23534838cff02fe417c32b873709d7c76aa8f0595743b0330425b18c1834b9fe
stored   23534838cff02fe417c32b873709d7c76aa8f0595743b0330425b18c1834b9fe
```

The live `hammer-factory` board is **not** globally consistent. `hammer tasks list -j` currently exposes task 684 in TESTING while its later reconciled record is ARCHIVED. The dashboard obtains task columns from the installed `hammer tasks -j list` (`hammer_factory/tasks.py:55-106`), so the board is faithfully rendering the inconsistent store rather than creating a separate board-record defect.

### Smallest recommended implementation and regression plan

1. **Refresh hashes based on evidence, not `Rc`.** In `tasks_ai/commands/verify.py`, always refresh `.audit_hash` after writing a proof when audit artifacts exist. Keep the no-patch-task exemption tied to “no patch changes,” not `Rc=PASSED`. Ensure review receipt writes and regression-check changes that alter hashed inputs invalidate or refresh the hash before terminal promotion.
2. **Make move publication crash-safe.** In `tasks_ai/commands/move.py`, use a recoverable transaction marker or atomic directory exchange so a hard stop cannot publish the destination while retaining the source. On startup/reconcile, remove or complete an abandoned transaction deterministically. Do not treat a duplicate as repairable by guessing which folder is canonical.
3. **Invalidate guard cache on task-store changes.** In `tasks_ai/guard_engine.py`, include a filesystem fingerprint of the task store (for example state-folder entries plus metadata mtimes/sizes) in the refresh signature, or always re-derive local task state before verdicts. A removed duplicate must disappear without `hammer guard rebuild`.
4. **Add a supported duplicate-state repair.** Extend `tasks doctor --fix`/`tasks reconcile` to select the canonical record from metadata, folder state, task history, and Git evidence; quarantine or remove only a proven stale copy; then invalidate the guard cache.
5. **Regression tests.**
   - Patched task with `Rc=PASSED`: changing proof/review/audit input and running `verify` must update `.audit_hash`; terminal integrity must pass without demotion.
   - Simulated termination between destination commit and source cleanup: startup/reconcile must leave exactly one canonical folder and no guard finding.
   - Add/remove a duplicate task directory without changing Git refs: `guard scan`/verdict must immediately reflect the filesystem state; `guard rebuild` must not be required.
   - Two concurrent terminal gates with the same captured base: only one may advance `main`; the other must fail with an actionable stale-base/in-flight result.

### Test limitation

A broad related-suite command was started for the audit, move, production-check, and guard test modules, but it ran for more than 47 minutes, emitted two failure markers without completing its report, and was terminated on instruction. It is not used as conclusive evidence. The conclusive validation in this investigation is the isolated reproductions above plus the focused regression run (`4 passed in 18.74s`). No production code, task records, branches, remotes, or deployment state were modified.

**Resolution:** The historical task 672 incident is resolved: task 672 is DONE, its audit hash is valid, all task-local refs agree, and its source and merge commits are in current `main`. BUG-18 remains OPEN in `tasks-ai`: `verify` still skips audit-hash refresh for patched `Rc=PASSED` tasks, move publication is not crash-atomic, and the guard cache still requires explicit rebuild after filesystem-only changes. Concurrent terminal gates are now serialized and stale-base protected. The live board remains inconsistent because task 684 has a stale TESTING copy beside its ARCHIVED canonical record.

**Resolved:** 2026-12-17 23:43:35 UTC

**Status:** OPEN