---
Task: 704-task-write-user-tests-for-703-integ
---

REVIEW evidence: full repository gate passed all supported checks (lint, test, typecheck, format, debug). PROGRESSING -> TESTING passed the supported validation gate. TESTING -> REVIEW generated two current patches. Audit 704 refreshed the formal audit; both patches were read in full through tasks review 704 and marked reviewed. Review attestation recorded, verify 704 --proof passed, and modify 704 --regression-check passed. A test-discovered watcher path-contract defect was fixed and documented: tasks-ai now derives the snapshot directory from the absolute Git common directory exactly as hammer-agent does, retaining a root-hash fallback for non-git fixtures.