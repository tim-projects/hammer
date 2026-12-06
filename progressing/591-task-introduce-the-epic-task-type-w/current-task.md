---
Task: 591-task-introduce-the-epic-task-type-w
---

- Progress: Corrected epic conversion metadata preservation and strengthened parent assertions; focused epic-type suite passes (5 passed).
- Findings: The CLI --tests-passed store_true default was False, so every modify call wrote Tp=false; default=None prevents unrelated metadata changes. The parent test also parsed CompletedProcess instead of stdout.
- Mitigations: Verified with python3 -m pytest -q tests/test_epic_task_type.py: 5 passed in 149.66s.
