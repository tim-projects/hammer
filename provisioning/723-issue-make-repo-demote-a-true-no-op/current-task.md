---
Task: 723-issue-make-repo-demote-a-true-no-op
---

PM ownership: source fix committed as 8ca466b3 and merged into provisioning. The first production check failed because unref was unavailable in the temporary production worktree, not because of task 723's code. Local blocker task 733 owns restoring supported unref resolution; task 723 must retry the supported DONE transition after 733 lands. Companion 724 remains linked for independent user tests.