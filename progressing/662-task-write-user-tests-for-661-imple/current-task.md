---
Task: 662-task-write-user-tests-for-661-imple
---

- Progress:
  - Added `tests/test_task_662_user_tests.py` with four independent CLI-facing tests.
  - Verified all eight public types persist distinct `Wf`/`Wv` routing and unknown types are rejected.
  - Verified conversion and list/show/status expose the same selected workflow.
  - Verified unknown, unsupported-version, mismatched, and partial workflow metadata block moves without mutation.
  - Verified doctor and cleanup report invalid workflow metadata.
  - Focused suite passed: 4 tests.
  - Commit: `070bf2f9` (`Add user tests for workflow routing`).
