1. 1. Review a task and record its task-only audit, review receipts, and regression check.
2. 2. Advance shared `provisioning` with an unrelated committed change.
3. 3. Move the task to PR and run `tasks modify <id> --approve`.
4. 4. Observe approval patches for the unrelated file and attempt PROVISIONING -> DONE.
5. 5. Observe `AUDIT_MISMATCH` because the approved canonical patch set differs from the REVIEW audit.