---
Task: 526-task-write-user-tests-for-525-repla
---

- Progress: Blocker 529 is DONE and merged into main. Its removal of the synthetic task-store audit fallback restores an explicit zero-patch already-merged path. Retrying 526 from PROGRESSING on the fixed main; no synthetic or unrelated patches will be reviewed.
- Findings: Approval metadata uses ApSha256 and no ApMd5; review receipts bind sha256 and bytes; audit artifacts use patch_sha256; patch tampering blocks verify, regression coverage, and PR promotion.
- Mitigations: No runtime code changed. Existing unrelated order-dependent setup flake documented in progress notes.
