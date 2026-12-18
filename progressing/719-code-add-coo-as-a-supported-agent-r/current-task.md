---
Task: 719-code-add-coo-as-a-supported-agent-r
---

Repository-scoped dependencies (not implemented from task 719):

1. hammer-agent runtime, in its own authorized repository and dedicated worktree: extend exact role parsing/help to accept `coo`; map the role to `COO.md`; require a resolvable repository path; do not require a positive task id or dedicated task worktree; preserve pm/task/bugfix behavior; verify parser, prompt mapping, identity, help/error, backward compatibility, and rejection of unsupported roles before provider/model work.
2. hammer-factory prompt/launch, in its own authorized repository and dedicated worktree: track canonical `prompts/COO.md`; expose a launch/selection path passing `--agent coo` and directing runtime prompt discovery to the canonical prompt directory; do not require a task id or dedicated task worktree; verify prompt selection, repository-checkout operation, launch behavior, and existing PM/task/bugfix compatibility.

Task 719 made no edits to hammer-agent or hammer-factory and did not use either repository as working input. Validation infrastructure follow-up: task 733 tracks the missing configured `unref` secondary-lint executable.
