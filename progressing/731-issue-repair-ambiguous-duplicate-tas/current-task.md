---
Task: 731-issue-repair-ambiguous-duplicate-tas
---

PM ownership under the authoritative BUG-18 report. Sequence after task 727's crash-atomic move publication: task 731 provides the supported safe repair for residue left by historical/crash transitions, while task 729 generalizes filesystem-aware guard cache freshness. Companion task 732 remains dependency-gated until 731 lands.