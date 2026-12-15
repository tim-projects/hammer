---
Task: 695-issue-support-merging-provisioning-i
---

- Progress: Implemented isolated-fixture reproduction for final PROVISIONING-to-DONE promotion with a dirty unrelated tracked file. Root cause was the blanket shared-target dirty guard in tasks_ai/git_service.py. Fix uses a temporary Git index for the provisioning merge, computes source-side incoming paths, fails closed on overlap before history changes, and preserves unrelated working-tree bytes plus staged/unstaged index state. Focused merge suites pass (35 tests); full validation pending.
- Findings: 
- Mitigations: 
