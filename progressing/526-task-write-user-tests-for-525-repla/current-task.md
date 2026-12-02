---
Task: 526-task-write-user-tests-for-525-repla
---

- Progress: Added black-box coverage for public approval, review receipt, audit artifact, tamper rejection, legacy MD5 record rejection, and runtime MD5 absence. Focused changed-file suite: 33 passed, 1 unrelated order-dependent setup failure in tests/hammer_test_base.py; failing test passed alone. Project ./hammer check all passed: lint, test, typecheck, format, debug.
- Findings: Approval metadata uses ApSha256 and no ApMd5; review receipts bind sha256 and bytes; audit artifacts use patch_sha256; patch tampering blocks verify, regression coverage, and PR promotion.
- Mitigations: No runtime code changed. Existing unrelated order-dependent setup flake documented in progress notes.
