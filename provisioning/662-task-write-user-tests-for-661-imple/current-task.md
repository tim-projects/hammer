---
Task: 662-task-write-user-tests-for-661-imple
---

Completed task 662's paired user coverage in commit 070bf2f9. The tests exercise the public workflow-routing contract through the isolated --dev CLI and verify that every public type has a distinct persisted workflow, read surfaces agree, and invalid routing metadata fails closed without changing the record.