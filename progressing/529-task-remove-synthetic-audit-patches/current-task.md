---
Task: 529-task-remove-synthetic-audit-patches
---

- Progress: Removed the central task-store scan, force-add, walking, and fabricated-patch fallback from tasks_ai/audit.py. Empty branch diffs now remain an explicit zero-patch state through audit, review, verify, and regression-check; non-empty diffs still require exact file patches. Focused patch-scope suite: 3 passed. Audit/review integration suite: 34 passed. Eight affected empty-diff robustness cases: 8 passed. Project ./hammer check all passed: lint, test, typecheck, format, debug.
- Findings: The root cause was tasks_ai/audit.py falling back to task-store commits when the canonical branch diff was empty, then fabricating diff headers. Removing the fallback restores already-merged tasks to the existing empty-task fast track.
- Mitigations: Missing patches still fail when PatchFiles is non-empty; SHA-256 freshness, byte count, tamper, approval, and audit checks remain unchanged.
