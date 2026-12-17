---
Task: 715-issue-hammer-bug-prod-check-worktree
---

- Progress: 2026-12-16 Task 715 implementation complete in worktree 715-PROGRESSING.

Changed:
- tasks_ai/pipeline_hooks.py: ProdReadyCheckHook now symlinks the source repository node_modules into the temporary check worktree, records the setup in hook logs, and adds the node_modules symlink rule to the repository's shared Git exclude when needed.
- tasks_ai/git_service.py: adds narrowly-scoped .tasks gitlink conflict resolution. A conflict is tolerated only when .tasks is the sole unmerged path and the pinned target-side entry is a 160000 gitlink; all source conflicts remain fail-closed. The final provisioning->default merge uses the same scoped tolerance and preserves a dirty nested .tasks checkout.
- tests/test_prod_ready_check.py: regression coverage for dependency isolation, .tasks modify/delete conflict resolution, preservation of the nested task-store checkout, and fail-closed source conflicts.
- verification_proof.log: real scratch prod-check proof showing the dependency symlink, conflict resolution, genuine check.py execution, and final pinned pointer.

Verification:
- Focused prod-check suite: 21 passed.
- Adjacent worktree/merge suites: 16 passed.
- Combined focused/adjacent suite after final edits: 37 passed.
- ./hammer check format/test/typecheck/debug: PASS.
- ./hammer check lint: PASS when the repository's already-installed venv/bin/unref is exposed on PATH. The default shell PATH lacks unref; no check was skipped or weakened.
- Scratch real prod-check: PASS (SCRATCH_PROD_CHECK_PASS).
- Findings: 
- Mitigations: 
