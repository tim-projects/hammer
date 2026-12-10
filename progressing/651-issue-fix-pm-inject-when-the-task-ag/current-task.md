---
Task: 651-issue-fix-pm-inject-when-the-task-ag
---

PM incident 2026-12-10: Two supported dashboard launch attempts for task 651 returned INJECT_FAILED: no agent window for task 651. pm-status returned STATUS_FAILED for the same reason. No agent started and no task work was performed. Raw tmux/manual window creation was not used. Attempted standard recovery move PROGRESSING -> READY, but the pipeline returned FORBIDDEN_TRANSITION. Dashboard/factory infrastructure escalation required.