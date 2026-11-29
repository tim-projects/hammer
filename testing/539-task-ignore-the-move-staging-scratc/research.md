Read-only pass, 2026-11-29, against main `8e3054c6`. Sources: tasks_ai/commands/move.py
(staging transaction :230-247, success removal :283-289, failure removal :285-288,
leftover reuse :245-247), tasks_ai/constants.py (TASKS_GITIGNORE_TEMPLATE :34-55,
MANAGED_LINES :57-72 — `/.ops/` present at :70, absent from the template),
tasks_ai/cli.py (_ensure_tasks_store_gitignore :727-747, preserve-by-dropping at :735-740,
callers :795/:842/:927), tasks_ai/pipeline_hooks.py (CleanWorkspaceHook :661-688,
`-e .tasks` exclude), tests/test_tasks_gitignore.py (real-repo + check-ignore pattern),
and the `.tasks` store: `git ls-files | grep -c '^\.ops/'` = 0, `.ops/staging` empty.

Findings:
- The move transaction already removes the scratch on both paths, so no cleanup code is
  needed; the only defect is that the ignore rule cannot survive reconciliation.
- Because `/.ops/` is in MANAGED_LINES, the fix is template-only: the reconciled file is
  rebuilt from the template on any store write, so every repo self-heals.
- `!*.md` cannot re-include under an excluded directory (git rule), so `.ops/**/*.md`
  record copies stay ignored.
- test_tasks_gitignore.py already builds a real repo and uses `check-ignore --no-index`,
  so the new assertion needs no new harness.