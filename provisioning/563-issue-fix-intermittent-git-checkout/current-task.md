---
Task: 563-issue-fix-intermittent-git-checkout
---

- Progress: Root cause: the fixture disabled maintenance.auto only for clone, while later fetch/branch/checkout commands could start background maintenance that raced checkout --detach and locked HEAD. All fixture Git commands now use one maintenance-disabled environment and failures include command, exit code, stdout/stderr. Added tests/test_fixture_git.py to the pinned suite. Focused affected tests: 5 passed. Full ./hammer check all passed lint/test/typecheck/format/debug.
- Findings: The failure moved among tests while each passed alone, confirming fixture setup interference rather than product behavior.
- Mitigations: No tests were skipped and test isolation behavior is unchanged.
