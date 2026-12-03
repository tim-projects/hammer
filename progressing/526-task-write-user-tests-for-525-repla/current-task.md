---
Task: 526-task-write-user-tests-for-525-repla
---

- Progress: Blocker 561 is DONE and its reviewed-patch preservation fix is on main. Recovery demoted 526 PROVISIONING -> PR -> PROGRESSING and cleared stale artifacts. Fresh REVIEW then exposed existing task 529: the legacy synthetic audit fallback generated 11 task-store-record patches because 526 code is already merged. Task 526 is now linked to blocker 529; no synthetic patches will be reviewed or approved.
- Findings: Approval metadata uses ApSha256 and no ApMd5; review receipts bind sha256 and bytes; audit artifacts use patch_sha256; patch tampering blocks verify, regression coverage, and PR promotion.
- Mitigations: No runtime code changed. Existing unrelated order-dependent setup flake documented in progress notes.
