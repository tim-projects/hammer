1. 1. Add a canonical separate approval patch path.
2. 2. Route PR refresh and approval hash checks through that path.
3. 3. Add regression coverage proving approval does not mutate audited patches and stale approvals still fail.
4. 4. Run focused PR/audit tests and project validation.