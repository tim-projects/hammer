---
Task: 727-issue-make-interrupted-task-moves-cr
---

Authoritative BUG-18 report reviewed. Root cause fixed in tasks_ai/commands/move.py via tasks_ai/move_recovery.py. Recovery commits a published destination and removes the source, or restores source and removes staging for an unpublished move. Task history is retained in the published copy. Existing caught enter-hook failure still restores the source. Known unrelated baseline issue: tests/test_move_state_consistency.py::test_duplicate_readers_prefer_matching_metadata_state already fails on main because tasks list does not deduplicate manually copied records. Validation blocker: configured secondary lint tool unref is not installed.