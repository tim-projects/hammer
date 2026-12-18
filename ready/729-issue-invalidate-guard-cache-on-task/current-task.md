---
Task: 729-issue-invalidate-guard-cache-on-task
---

PM ownership under the authoritative BUG-18 report. Task 727 is sequenced first because it removes the duplicate-state root cause; task 729 then makes guard freshness observe filesystem changes. Companion 730 remains dependency-gated until 729 lands.