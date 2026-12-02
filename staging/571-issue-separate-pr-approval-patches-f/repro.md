1. 1. Promote a non-empty task through REVIEW, audit it, review every patch, and verify the proof.
2. 2. Move the task to PR and run `hammer tasks modify <id> --approve`.
3. 3. Observe that the shared `.tasks/review/<id>/patches` files are replaced with provisioning-relative diffs.
4. 4. Move the task through PROVISIONING to DONE and observe `AUDIT_MISMATCH` / stale audit artifacts.