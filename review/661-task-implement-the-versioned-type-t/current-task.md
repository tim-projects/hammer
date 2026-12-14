---
Task: 661-task-implement-the-versioned-type-t
---

Completed the shared workflow-registry foundation in commit 56edaa38. Registry defines exactly eight versioned workflows with stages, transitions, artifacts, gates, roles, completion semantics, and cleanup behavior. Metadata-authoritative routing rejects unknown, partial, and mismatched Wf/Wv values before mutation. Public consumers now expose or validate workflow identity/version.