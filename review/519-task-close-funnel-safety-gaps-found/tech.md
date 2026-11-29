Follow-up to task 517, based on a post-DONE risk review of `main` at `f9ade386`.

Confirmed gaps:

1. **Final audit-integrity lookup uses two patch-directory conventions.** `tasks_ai/approval.py:8` resolves patches by numeric task id (`.tasks/review/<id>/patches`), while `tasks_ai/pipeline.py:396-408` and `:440-454` derive the full task folder name. Task 517 had six real patches under `.tasks/review/517/patches`, but the DONE gate logged `Skipping audit integrity check for empty task 517` because the alternate path did not exist. The task had been reviewed and verified, but the automatic final integrity check was bypassed.

2. **Rejected-push rollback still uses `git reset --hard`.** Task 517's ancestor guard preserves unpushed commits, but uncommitted working-tree changes on the target can still be erased when a later push is rejected. Shared target branches must not merge over dirty state.

3. **The production in-flight marker can become stale after an uncatchable termination.** `tasks_ai/pipeline_hooks.py:379-416` uses an `O_EXCL` marker and removes it in `finally`. `SIGKILL`, container termination, or power loss bypasses cleanup, leaving future DONE promotions blocked until manual removal. The marker also lives below `.tasks/.ops`, where it can leave task-store residue.

4. **The DONE staging diagnostic checks an obsolete global ref.** `tasks_ai/pipeline.py:212-223` compares the task's original branch with global `staging`. Current pipeline stages use per-task refs and then `provisioning`. Task 517 was fully contained in `517-STAGING`, `517-PR`, `provisioning`, `main`, and `origin/main`, but the warning still said promotion might be incomplete because only global `staging` missed the task.

5. **The unavailable-Git merge-lock fallback does not preserve cross-worktree exclusion.** `tasks_ai/utils.py:34-52` now avoids the file-typed `.git` crash by falling back to the repository root. In a linked worktree, that creates a different lock from the main checkout, so concurrent operations are not excluded while Git is unavailable.

Required design direction: centralize review patch-path resolution; reject merges into dirty shared targets; replace the production marker with a non-blocking advisory lock in the task store's Git common directory; compare the task branch against current per-task/provisioning refs rather than global `staging`; and resolve a linked worktree's common Git directory from its `.git` pointer/`commondir` file when the Git executable is unavailable.
