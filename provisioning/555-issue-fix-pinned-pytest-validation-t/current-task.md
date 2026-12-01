---
Task: 555-issue-fix-pinned-pytest-validation-t
---

- Progress: Root cause: each HammerTestBase case created a dev store by copying the full central tasks repository history with --no-hardlinks; a measured dev init took 21.6s and the pinned list passed in 33m09s, over the 30m limit. Fixed local dev clones to share Git objects and shallow-clone the throwaway repo, and gave the dedicated test check the same 30m timeout already used by check all. Focused regression tests pass; hammer check test passes in 19m39s; hammer check all passes in 28m04s.
- Findings: 
- Mitigations: 
