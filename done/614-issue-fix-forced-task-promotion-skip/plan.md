1. 1. Modify move_logic() in commands/move.py to run stage ref creation even under --force
2. 2. Split _git_merge_transition into: (a) stage ref creation (always runs), (b) conflict checks (skipped with --force)
3. 3. Fix check_main_divergence() in git_service.py to use ancestry check instead of SHA equality
4. 4. Add test for forced promotion followed by non-forced promotion