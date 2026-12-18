---
Task: 729-issue-invalidate-guard-cache-on-task
---

PM ownership under the authoritative BUG-18 report. Task 727 is sequenced first because it removes the duplicate-state root cause; task 731 then provides the supported safe repair for historical residue; task 729 generalizes filesystem-aware guard cache freshness. Companion task 730 remains dependency-gated until 729 lands.