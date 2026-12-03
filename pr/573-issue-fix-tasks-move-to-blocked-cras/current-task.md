---
---

# Progress

- Fixed the canonical BLOCKED state contract by adding `BLOCKED: blocked` to `STATE_FOLDERS` after the standard pipeline/off-ramp states.
- Registered BLOCKED with the generic enter hooks so successful moves retain progress, post-move bookkeeping, and forced-bypass guard records.
- Added regression coverage for successful TESTING -> BLOCKED discovery and rollback when an enter hook fails.
- Full `./hammer check all` passes.
