---
Task: 517-task-harden-the-funnel-merge-path-a
---

Implemented the four funnel hardening fixes:
- Guarded rejected-push rollback with `merge-base --is-ancestor`; unpushed local commits now survive and trigger the expected-target conflict on retry.
- Added the already-merged production-check fast path and an atomic shared in-flight marker with explicit `PROD_CHECK_IN_FLIGHT` messaging and cleanup on every exit.
- Removed the lock fallback's `makedirs`; unavailable git now uses the repository root without touching a file-typed `.git`.
- Added regression coverage in `tests/test_prod_ready_check.py` and `tests/test_merge_lock_guard.py`.

Validation: focused pytest passed (26 tests); `./hammer check all` passed lint, test, typecheck, and format.
