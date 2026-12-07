1. 1. Create a task, move to PROGRESSING, make changes, commit
2. 2. Move through pipeline to STAGING normally
3. 3. Instead of using hammer tasks move <id> DONE, run: git checkout main && git cherry-pick <task-commit>
4. 4. Observe: commit lands on main bypassing all pipeline gates (audit, regression check, PR approval)
5. 5. Run: hammer tasks move <id> DONE - should fail or show inconsistency