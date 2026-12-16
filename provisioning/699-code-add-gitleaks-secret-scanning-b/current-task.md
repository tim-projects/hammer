---
Task: 699-code-add-gitleaks-secret-scanning-b
---

Implemented Gitleaks 8.30.1 integration in commit 910b9348.

- Added shared scanner in `tasks_ai/gitleaks.py` with `~/tools/gitleaks/gitleaks` policy loading and `~` expansion.
- STAGING -> PR scans the exact task commit range `main..<task-ref>`.
- PROVISIONING -> DONE scans a detached snapshot of the accumulated `provisioning` tree before the main merge.
- Missing binary warns and skips scanning; scanner execution errors and detected secrets block promotion.
- All findings use `--redact=100`; only sanitized rule/file/line/fingerprint metadata is retained.
- Added `.gitleaks.toml`, repository policy in `pyproject.toml`, README/troubleshooting guidance, and 13 focused tests.

Focused validation: 49 tests + 13 subtests passed; all-transitions regression passed; Ruff and `git diff --check` passed. Full-repository validation was intentionally not started because task 701 owns the validation slot.
