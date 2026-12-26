BLAST RADIUS SCAN RESULTS: 14 blocker-reference mismatches found.
A blocker string in Bl fails to exactly match any on-disk task directory name.

Mismatches (task_id, task_dir, blocker_string, closest_existing_dir):
1. (521, '521-task-epic-remove-legacy-compatibili', '522-task-write-user-tests-for-521-epic', '522-task-write-end-to-end-user-tests-fo')  <- EPIC 521 blocked by truncated 522
2. (522, '522-task-write-end-to-end-user-tests-fo', '524-task-write-user-tests-for-523-defin', '524-task-write-user-tests-for-523-vnext')
3. (522, ..., '526-task-write-user-tests-for-525-repla', '526-task-write-user-tests-for-525-sha-2')
4. (522, ..., '528-task-write-user-tests-for-527-remov', '528-task-write-user-tests-for-527-runti')
5. (522, ..., '530-task-write-user-tests-for-529-remov', '530-task-write-user-tests-for-529-synth')
6. (522, ..., '532-task-write-user-tests-for-531-remov', '532-task-write-user-tests-for-531-canon')
7. (522, ..., '534-task-write-user-tests-for-533-remov', '534-task-write-user-tests-for-533-depre')
8. (522, ..., '536-task-write-user-tests-for-535-publi', '536-task-write-user-tests-for-535-vnext')
9. (522, ..., '538-task-write-user-tests-for-537-add-t', '538-task-write-user-tests-for-537-vnext')
10. (544, '544-task-write-user-tests-for-543-rejec', '543-task-reject-clearly-corrupted-task', '543-task-decide-keep-or-reject-for-the')
11. (431, '431-task-repair-stale-task-worktree-man', '590-task-write-user-tests-for-589-desig', '590-task-review-the-prioritized-epic-an')
12. (84, '84-task-fix-pre-existing-regression-te', '80-task-fix-promote-tool-workflow-gate', <no dir>)
13. (419, '419-task-guide-agents-through-patch-rev', '390-task-tasks-review-can-pass-against', <no dir>)
14. (419, ..., '392-task-patch-generation-goes-stale-ag', <no dir>)

Root cause: link.py stores b_name = f2_fname (on-disk dir name) into Bl. When a task dir is truncated (filename-length limit at create/move time), stored blocker strings no longer match any dir. find_task() exact non-numeric match returns None -> BLOCKER_INCOMPLETE.

Impact: epic 521, task 522, 544, 431, 84, 419 all blocked from PROGRESSING.

Recommended fix: make find_task resolve blocker refs by leading numeric ID prefix (bid + '-') instead of exact full-name match, OR store canonical blocker IDs at link time.
