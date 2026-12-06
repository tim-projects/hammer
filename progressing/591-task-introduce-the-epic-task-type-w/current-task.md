---
Task: 591-task-introduce-the-epic-task-type-w
---

- Progress: Focused epic validation completed after the review corrections: pytest -q tests/test_epic_task_type.py passed 5 tests in 1723.01s. The task branch is clean; the corrected test edits are committed in fda569fa and b1d869c6, with prior implementation commit e92454df. Prior focused regression evidence (59 passed, 271 subtests passed) and full ./hammer check all (lint, test, typecheck, format, debug PASS) remain recorded.
- Findings: Epic creation uses metadata Ty=epic to allocate exactly one ID and write exactly one board record without a partner user-test task; task and issue creation retain paired behavior. Conversion preserves identity, relationships, directory, and history while changing only Ty, so metadata is authoritative for type reporting and workflow behavior. Branch guards and CLI validation accept epic.
- Mitigations: No implementation blocker remains. Focused epic tests are green and all task-owned changes are committed. Remaining work is the standard board promotion gates; any unexpected gate failure will be reported as the concrete blocker rather than bypassed.
