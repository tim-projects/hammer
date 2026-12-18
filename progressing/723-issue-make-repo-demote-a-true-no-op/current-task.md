---
Task: 723-issue-make-repo-demote-a-true-no-op
---

Root cause: cli.move returned no status, so cmd_demote continued into unconditional Rc clear and FM.dump after TasksCLI already reported the current state. Fix uses the canonical state returned by cli.find_task and returns before all demotion side effects. Scope limited to cmd_demote no-op defect; task 653 scope untouched. Validation initially lacked unref; installed documented unref 0.7.4 into ignored worktree venv via uv, then aggregate validation passed.