---
Task: 651-issue-fix-pm-inject-when-the-task-ag
---

PM 2026-12-10: User confirmed fix complete. Standard funnel is blocked at PR -> PROVISIONING because tasks-ai provisioning has tracked local changes. Continue by safely inspecting/reconciling only task-owned provisioning changes, then complete PROVISIONING/DONE without bypassing gates. Factory fix commit: hammer-factory/651-PROGRESSING e3e706d98e4afc7738c426f550d284d21a852afa. 652 must not start until 651 is DONE.