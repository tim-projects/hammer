---
Task: 717-issue-audit-one-worktree-per-task-li
---

PM ownership: read-only cross-project lifecycle and disk audit, committed as ce76be1f. A report-only correction is in progress to standardize the requested design at `.task-worktrees/<id-worktree>/`, `<repo.build_root>/<project>/<id-worktree>/`, and default `repo.build_root: /tmp/`, while distinguishing requested behavior from current implementation. No production mutation is part of this task.