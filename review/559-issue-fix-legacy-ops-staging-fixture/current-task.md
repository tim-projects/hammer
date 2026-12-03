---
---

- Progress: Task 559 reached PR after passing TESTING, REVIEW, verification, regression check, and STAGING. Both current PR patches were reviewed and remain limited to the scoped store-write staging split and legacy ignored-path fixture. PR-to-PROVISIONING is blocked only by the required explicit human approval; --force cannot bypass this gate.
  - Reproduced the focused failure: `python3 -m unittest tests.test_store_writes.TestCheckpointStoreWrites.test_move_clears_legacy_ops_copy -v`.
  - Confirmed the fixture must model the documented legacy store-wide force-add by changing `git add -- .ops/staging` to `git add -f -- .ops/staging` in `tests/test_store_writes.py`.
  - The fixture now stages successfully, exposing a production failure in `tasks_ai/utils.py:commit_task_paths`: plain `git add -- .ops/staging` rejects the store's ignored `/.ops/` path with `STORE_WRITE_FAIL`.
  - Confirmed the shared scoped staging helper is the root-cause location; a move-only workaround would leave other scoped store writes broken.

- Findings: The store intentionally ignores /.ops/. Plain git add rejects that path, while git add -u stages a tracked legacy ignored deletion without force-adding unrelated ignored content. The shared commit_task_paths helper was the root-cause location.
  - The store `.gitignore` intentionally contains `/.ops/`.
  - Git cannot add an untracked ignored `.ops/staging` path without `-f`.
  - Git can stage deletion of an already tracked but ignored legacy `.ops` path with `git add -u -- <path>`.
  - A global `git add -f` is unsafe because it could force-add unrelated ignored content in the shared store.
  - The safe mitigation is to split staging: stage tracked updates/deletions with `git add -u -- <scoped specs>`, then stage new/untracked non-ignored paths with normal `git add -- <scoped specs>`.
  - The focused test currently fails during the production move after the fixture change; the full suite has not yet been run against a production fix.

- Mitigations: Staging remains scoped to explicit task paths. Tracked paths use git add -u; only existing non-ignored paths use normal git add. The fixture uses explicit git add -f only to reproduce legacy history; production never force-adds ignored paths globally.
  - Keep staging scoped to the task paths already passed to `commit_task_paths`.
  - Do not use store-wide `git add --all` or unconditional `git add -f`.
  - Use `git add -u` only for tracked content under the scoped paths so legacy ignored `.ops` deletions are committed without force-adding unrelated ignored files.
  - Preserve the fixture's explicit `-f` because it intentionally reproduces the legacy `git add -f .` history.

- Remaining validation:
  - Implement the scoped staging split in `tasks_ai/utils.py`.
  - Re-run the focused legacy `.ops` cleanup test.
  - Run the full `tests.test_store_writes` suite.
  - Run project validation, review the complete diff, and confirm every task criterion before promotion.
