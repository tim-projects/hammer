---
Task: 591-task-introduce-the-epic-task-type-w
---

- Progress: Completed. Focused epic test file passed 5 tests in 1723.01s; full validation gate passed during PROGRESSING to TESTING after two earlier attempts timed out under concurrent unrelated suites. All 17 review patches were reviewed, audited, verified, regression-checked, and PR-approved. Promotion completed TESTING -> REVIEW -> STAGING -> PR -> PROVISIONING -> DONE, including the board-managed production merge to main.
- Findings: Epic is first-class metadata type Ty=epic: creation allocates one ID and writes one board record with no partner user-test task; normal task and issue creation retain pairing. Conversion preserves ID, metadata other than Ty, parent/blocker relationships, directory, and history. Metadata-authoritative reporting, workflow, doctor, branch guards, CLI choices, and README support the new type.
- Mitigations: No implementation blocker remains. The earlier TESTING gate failures were validation timeouts caused by concurrent full-suite load, not test or type errors; the isolated rerun passed. Task 591 is DONE and its code is merged to main through the normal board workflow.
