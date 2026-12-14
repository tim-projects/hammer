---
Task: 687-issue-worktree-creation-refuses-ever
---

Cross-repo companion: task 122 in /home/vscode/git/epic-sales-desk ("Stop tracking the .tasks store in git: remove the submodule gitlink from main and ignore it", READY, parent issue 120) performs the main-side cleanup (git rm --cached .tasks + /.tasks/ in .gitignore). 122 cannot start until this fix lands, because epic-sales-desk cannot create any worktree. Cross-repo blocker recorded here because hammer link only resolves tasks inside one store. Related auto-created test task on this board: 688 (write user tests for 687). Do not edit anything in /home/vscode/git/epic-sales-desk from this repo.