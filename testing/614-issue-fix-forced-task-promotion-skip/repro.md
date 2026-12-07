1. 1. Create a task, move to PROGRESSING
2. 2. Make some changes, commit
3. 3. Run: hammer tasks move <id> STAGING -f
4. 4. Observe task state advances but no <id>-TESTING or <id>-STAGING refs created
5. 5. Run: hammer tasks move <id> PR (without -f)
6. 6. Observe STAGE_REF_NOT_MERGED error