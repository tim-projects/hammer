1. To reproduce:
2. 1. Inspect task 522 metadata: .tasks/ready/522-*/meta.json -> Bl contains "524-task-write-user-tests-for-523-defin".
3. 2. Inspect .tasks/done/ for the 524 directory: actual name is "524-task-write-user-tests-for-523-vnext" (truncated).
4. 3. Call find_task("524-task-write-user-tests-for-523-defin") -> returns (None, None).
5. 4. Attempt ./hammer tasks -j move 522 PROGRESSING -> rejected with BLOCKER_INCOMPLETE / "Finish linked blocker 524... before entering PROGRESSING."
6. 5. Observe epic 521 (blocked by 522) remains stuck in READY.