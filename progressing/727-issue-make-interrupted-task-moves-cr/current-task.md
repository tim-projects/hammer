---
Task: 727-issue-make-interrupted-task-moves-cr
---

PM ownership under the authoritative BUG-18 report. Sequence: implement crash-atomic move publication/recovery first, then release independent user tests in task 728, then task 731 for safe historical/crash residue repair followed by task 732, then task 729 for general filesystem-aware guard cache freshness followed by task 730. Task 725/726 owns the separate audit-hash defect.