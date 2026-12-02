Observed while promoting task 563.

- `tasks_ai/review_paths.py:review_patch_dir` resolves to `.tasks/review/<id>/patches` and backs the human review, audit hash, receipts, and terminal integrity check.
- `tasks_ai/approval.py:approval_patch_dir` currently returns the same directory.
- `refresh_pr_patches()` replaces every patch in that directory with provisioning-relative PR diffs.
- `tasks modify <id> --approve` therefore changes the exact bytes covered by `.audit_hash` and `verification_proof.log` after review.
- `PROVISIONING -> DONE` correctly fails with `AUDIT_MISMATCH`; the pipeline must preserve both approvals and audit proofs, not bypass the mismatch.
- The fix is to give PR approval a separate canonical patch directory and add regression coverage proving approval refresh does not mutate audited review patches.
