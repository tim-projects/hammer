# Task 692 — independent verification of task 691

**Verdict: discrepancies found.** Task 691's core metadata predicates, snapshot classifications, workflow identities, and migration safety contract are substantially correct. Its evidence is not complete or current enough to be accepted unchanged as a repository-wide migration inventory.

Validated against current `main` at `ff1538fe33998884014853d6d9e26d7d88380f70`. Task 691 records source revision `b5e742f73605192e37d6645384351dab0c618c68`.

## Confirmed correct

- The 581-row snapshot has 581 unique IDs and paths. Its recorded classifications reproduce exactly: 319 legacy-task candidates, 2 obsolete-code candidates, 188 missing-type records, and 72 other-type records without workflow metadata.
- The legacy-task candidate set splits exactly into 317 records with both workflow fields absent and 2 records with `generic-task-workflow@1`.
- All 581 snapshot records use `Br=<id>-PROGRESSING`. The current ledger also has no partial, unknown, mismatched, or branch-pattern-invalid task/code record.
- The metadata-only candidate predicates and fail-closed table are mutually coherent. Folder, title, and branch values are not used to infer workflow.
- The required final identities are correctly identified: `task-workflow@1` for new time-management tasks and `code-workflow@1` for code records.
- The migration contract correctly requires dry-run-first, metadata-only, fail-closed, atomic, rollback-capable, Git-non-interfering behavior with branch, worktree, relationship, content, and artifact preservation.
- Current production still contains exactly `generic-task-workflow` at `tasks_ai/workflows.py:99` and `code-delivery-workflow` at `tasks_ai/workflows.py:112`. Public documentation contains neither obsolete literal.

## Actionable discrepancies

### D01 — one published reference is out of range

`audit/task-691/impact-matrix.md:122` cites `tasks_ai/hooks.py:10-34`, but that file has 33 lines. This contradicts `audit/task-691/verification.json:7-10`, which reports 96 references checked and zero out of range.

**Fix:** change the range to `10-33` and recompute the verification result.

### D02 — a referenced audit artifact does not exist

`audit/task-691/impact-matrix.md:374` and `:387` state that the full create-call-site list is preserved in `audit/task-691/create-call-sites.txt`. The file is absent from the task-691 audit directory and from `main`.

**Fix:** publish the artifact or remove both claims.

### D03 — source scope and affected documentation references are stale

The matrix declares source revision `b5e742f7` at `audit/task-691/impact-matrix.md:4`, while current `main` is `ff1538fe`. Later documentation changes shifted the content cited by matrix row H08 (`audit/task-691/impact-matrix.md:135`): the equivalent current troubleshooting ranges are `171-198` and `307-329`, not `159-186` and `295-317`.

**Fix:** refresh the source revision and affected references, or label the artifact explicitly as a frozen `b5e742f7` snapshot.

### D04 — current board totals and candidate counts are stale

Task 691's board rows `J01-J03` (`audit/task-691/impact-matrix.md:165-170`) and `audit/task-691/verification.json:12-22` correctly describe the frozen snapshot, but not the supplied current ledger.

| Measure | Task 691 snapshot | Current supplied ledger |
|---|---:|---:|
| Physical records | 581 | 587 |
| CLI-visible non-archived records | 429 | 435 |
| Legacy-task candidates | 319 | 322 |
| Obsolete-code candidates | 2 | 3 |

New current-ledger records are IDs 696, 698, and 700 (exact legacy-task candidates) and 699 (exact obsolete-code candidate). IDs 695 and 697 are issue records with their unrelated issue workflow. The 581 original records retain their classifications; only IDs 691, 692, and 693 have changed metadata hashes because they changed state.

**Fix:** regenerate the candidate ledger before migration. Do not use the snapshot totals as current totals.

### D05 — material production dependencies are omitted

The matrix claims every relevant production path is inventoried, but omits material consumers of global code-state assumptions and code-only artifacts:

- `tasks_ai/git_service.py:343-352` — global `PIPELINE_STAGES` computes the next logical state.
- `tasks_ai/utils.py:600-688` — global `STATE_FOLDERS` drives physical moves and blocker-path lookup.
- `tasks_ai/task_id_allocator.py:11-29` — global `STATE_FOLDERS` determines the ID high-water mark.
- `tasks_ai/guard_engine.py:266-310` — global `STATE_FOLDERS` filters remote and local task records.
- `tasks_ai/audit.py:8-175` — code-only patch generation and audit hashing.
- `tasks_ai/review_paths.py:7-31` — canonical code-only review artifact locations.
- `tasks_ai/cli_engine.py:91-99` and `tasks_ai/__init__.py:1` — exported CLI resolution path over global `STATE_FOLDERS`.
- Additional `tasks_ai/cli.py` state-folder consumers at `516-546`, `563-613`, `806-949`, `1132-1170`, `1222-1229`, `1410-1417`, and `1459-1475`.

These need exact workflow dispositions for the new task-specific physical states and code-only artifact policy.

**Fix:** add the omitted rows before treating the matrix as repository-complete.

### D06 — protected-file hashes need separate scopes

`audit/task-691/impact-matrix.md:137` and `audit/task-691/verification.json:44-49` publish `694199e8799982368964380749114f7ddb85f06e15b0d83c7f999387956d2f85` for `AGENTS.md`. That hash matches current `main`, but the protected root file now has SHA-256 `e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e`. The protected root was not changed by task 692.

**Fix:** publish separate `main` content and protected-root hashes so the root user edit is not reported as a main-branch mismatch.

## Focused validation

- `python3 -m unittest tests.test_workflow_registry tests.test_task_662_user_tests` — **PASS**, 11 tests in 156.618 seconds.
- `python3 -m unittest tests.test_task_684_user_tests` — **PASS**, 5 tests.
- `git diff --check` — **PASS**.

Full-repository validation was intentionally not started because validation is serialized and the PM has deferred it.

## Blockers

No blocker prevents downstream work from using the corrected predicates. Before migration, task 691's evidence should be refreshed for D01-D06, especially the current candidate ledger and omitted production references.
