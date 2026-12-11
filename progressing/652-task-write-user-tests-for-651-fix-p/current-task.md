---
Task: 652-task-write-user-tests-for-651-fix-p
---

Reconciled cross-repository evidence for task 652. The user-level tests are committed in sibling hammer-factory as 31b61978590f3e69ee4df27c077d1cb64f3d72b9 on branch 652-PROGRESSING, based on implementation commit e3e706d98e4afc7738c426f550d284d21a852afa on 651-PROGRESSING; the implementation commit is an ancestor of the tests commit. The tasks-ai task branch intentionally has no duplicate implementation or test artifact: the code/test diff remains in hammer-factory, while this canonical tasks-ai record is the cross-repository tracker evidence.

The isolated factory fixture uses a temporary Git repository with a real task record, fake Hammer JSON source, stub agent, and private tmux server. Coverage proves a missing window is created with task ID, title, worktree cwd, and prompt; a live window is reused without a second agent; concurrent injections create one agent without a window-index race; structured success/error behavior is preserved; and production task/repository state is unchanged.

Validation supplied with the implementation: focused 4 tests passed; full hammer-factory suite 220 passed, 1 skipped; Ruff, Pyright, and smoke passed. Tasks-ai validation is limited to focused tracker checks while task 586 retains the exclusive unrestricted full-suite slot.
