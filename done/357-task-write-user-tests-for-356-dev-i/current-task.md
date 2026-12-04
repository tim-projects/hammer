---
Task: 357-task-write-user-tests-for-356-dev-i
---

- Progress: Added explicit git rev-parse assertions for fresh dev init and refusal preserving a valid git store. Focused TestDevInitOnAFreshStore: 4 passed. Full ./hammer check all: lint, test, typecheck, format, and debug all passed.
- Findings: Task 356 already shipped the production fix and baseline regression tests in d2e72011; task 357 strengthens the literal git repository and no-half-store acceptance checks without duplicating implementation.
- Mitigations: No production behavior change; task scope is limited to user-facing regression coverage.
