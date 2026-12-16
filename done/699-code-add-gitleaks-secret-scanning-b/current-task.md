---
Task: 699-code-add-gitleaks-secret-scanning-b
---

Implemented Gitleaks 8.30.1 integration in commit 910b9348 and reconciled with current main in merge commit ded11a54.

Final behavior:
- Repository policy uses `~/tools/gitleaks/gitleaks` and expands `~` before lookup.
- Missing binary emits a warning, skips scanning, and does not block promotion.
- Scanner execution errors remain actionable and block promotion.
- Detected secrets block promotion without retaining secret values.
- STAGING -> PR scans the exact task commit range `main..<task-ref>`.
- PROVISIONING -> DONE scans a detached snapshot of the accumulated `provisioning` tree before merging.
- Findings use `--redact=100`; only sanitized rule/file/line/fingerprint metadata is retained.

Validation and pipeline:
- Task-local full gate passed lint, 149 tests, pyright, format, and debug checks.
- All 10 current patches were audited, reviewed, verified, regression-checked, and approved.
- Production validation passed 149 tests plus lint, pyright, format, and debug checks.
- Final merge commit into main: `aec0c004fc934534a1baa1f79ddbf52275b37684`.
