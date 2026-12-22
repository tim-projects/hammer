---
Task: 719-code-add-coo-as-a-supported-agent-r
---

PM ownership: tasks-ai-side role contract and executable prototype for the COO role. Cross-repository runtime ownership is recorded as separate dependencies; no task-719 agent may edit hammer-agent, hammer-factory, or any other board. Implementation commit 91bf7310 adds the coo role contract, COO.md prompt mapping, identity rules, focused tests, and documentation. Full validation is pending because repo.lint_secondary=unref was unavailable in the task worktree; local blocker task 733 owns that validation environment.