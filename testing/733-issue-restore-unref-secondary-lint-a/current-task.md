---
Task: 733-issue-restore-unref-secondary-lint-a
---

PM ownership: local tasks-ai validation-environment blocker for task 723 production DONE retry, task 719 validation, and task 715 production-check validation. The source fixes are committed; configured repo.lint_secondary=unref must resolve in both fresh task worktrees and temporary production-check worktrees without disabling validation or requiring manual PATH edits. Companion 734 remains linked and waits for this implementation.