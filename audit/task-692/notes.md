# Task 692 notes

## Findings

Task 691's core contract is substantially correct: its metadata-only predicates, fail-closed table, final workflow identities, snapshot classifications, and migration safety requirements reproduce independently.

The audit evidence is not complete or current enough to be accepted unchanged:

1. `audit/task-691/impact-matrix.md:122` cites `tasks_ai/hooks.py:10-34`, but that file ends at line 33, contradicting `audit/task-691/verification.json:7-10`.
2. `audit/task-691/create-call-sites.txt`, claimed at impact-matrix lines 374 and 387, does not exist.
3. The matrix is frozen at `b5e742f7`; current main is `ff1538fe`, and later documentation changes shifted cited troubleshooting lines.
4. The current supplied board ledger has 587 physical records, 435 non-archived records, 322 legacy-task candidates, and 3 obsolete-code candidates. IDs 696, 698, and 700 are newly exact legacy-task candidates; ID 699 is a newly exact obsolete-code candidate.
5. The matrix omits material production consumers including `tasks_ai/git_service.py:343-352`, `tasks_ai/utils.py:600-688`, `tasks_ai/task_id_allocator.py:11-29`, `tasks_ai/guard_engine.py:266-310`, `tasks_ai/audit.py`, `tasks_ai/review_paths.py`, `tasks_ai/cli_engine.py`, and additional `tasks_ai/cli.py` state-folder consumers.
6. Task 691's `AGENTS.md` hash matches main but not the separately protected root user edit. The root file remains byte-for-byte unchanged at the required SHA-256.

## Validation

- `python3 -m unittest tests.test_task_692_user_tests` — PASS, 7 tests.
- `python3 -m unittest tests.test_workflow_registry tests.test_task_662_user_tests` — PASS, 11 tests.
- `python3 -m unittest tests.test_task_684_user_tests` — PASS, 5 tests.
- `python3 -m ruff check tests/test_task_692_user_tests.py` — PASS.
- `python3 -m json.tool audit/task-692/verification.json` — PASS.
- `git diff --check` — PASS.

## Blockers

No blocker prevents downstream use of the verified predicates. Task 691's evidence should be refreshed for the six discrepancies, especially current candidate counts and omitted production references, before migration.

Full-repository validation remains deferred by the PM's serialized-validation instruction.
