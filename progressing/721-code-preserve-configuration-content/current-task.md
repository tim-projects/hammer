---
Task: 721-code-preserve-configuration-content
---

PM ownership: implementation task for the authoritative bug research in .tasks/logs/BUG_CONFIG_OVERWRITE.md. The report identifies whole-document YAML replacement, fail-open parsing, unlocked non-atomic writes, and the flat/nested schema mismatch. Task 721 must land the centralized targeted-edit service; companion task 722 provides independent user tests and remains blocked by 721.