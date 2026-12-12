# `hammer-agent --agent` role-selection contract

Status: confirmed by tasks-ai task 655 and implemented by hammer-agent task 7
(`7-PROGRESSING`, commit `0cf2be5`).

This is a cross-repository contract. The implementation belongs in the C
`hammer-agent` repository, not in `tasks-ai`. The baseline source references
below were inspected at `hammer-agent` commit `00f2381`; the task 7
implementation locations are recorded in section 8. Tasks-ai task 657 is a
blocked coordination placeholder; hammer-agent task 7 is the implementation
owner.

## 1. Baseline implementation before task 7

### CLI parser

- `hammer-agent/src/cli.c:29-76` defines the help entries.
- `hammer-agent/src/cli.c:172-342` parses and validates argv with
  `getopt_long`.
- `hammer-agent/src/cli.c:227` uses the short option string `hp:cv`; long-only
  options use values from `OPT_*` constants.
- `hammer-agent/src/cli.c:251-283` stores `--raw`, `--no-system`, `--bare`,
  `--title`, and `--task-id` in `struct cli_options` or
  `struct hammer_agent_opts`.
- `hammer-agent/src/cli.h:34-45` is the parsed-options structure that an
  `--agent` value must extend.
- `hammer-agent/src/main.c:190-205` parses arguments and resolves a session
  before a provider or model turn can start. Role-value validation must happen
  in this parse phase so an invalid role cannot start a model turn.
- `hammer-agent/src/main.c:220` applies run-level options before session and
  provider setup.

### Prompt assembly and context discovery

- `hammer-agent/src/agent_core.c:140-169` builds the system prompt as base
  prompt, configured `system_prompt_append`, then the environment/context
  suffix.
- `hammer-agent/src/agent_core.c:145-148` makes `--raw` suppress the whole
  system prompt.
- `hammer-agent/src/agent_core.c:150-152` resolves the configured append;
  `--no-system` suppresses only that append.
- `hammer-agent/src/agent_env.c:564-605` assembles the context suffix.
- `hammer-agent/src/agent_env.c:117-140` reports the current working directory,
  home, OS, shell, model, and nearest Git worktree root.
- `hammer-agent/src/agent_env.c:189-229` loads global and project `AGENTS.md`
  files. Project files are loaded root-to-cwd, so nearer files occur later.
- `hammer-agent/src/agent_env.c:231-245` loads `SOUL.md` from the nearest Git
  worktree root. It does **not** search arbitrary ancestor directories for
  `SOUL.md`.
- `hammer-agent/src/agent_env.c:584-595` orders context as global `AGENTS.md`,
  root `SOUL.md`, then project `AGENTS.md` root-to-cwd.
- `hammer-agent/src/agent_env.c:397-429` discovers skills after project context.
- `hammer-agent/src/main.c:144-147` implements `--bare` by disabling
  `AGENTS.md`/`SOUL.md`, skills, and subagent guidance. It retains the base
  prompt, environment, and tools.
- `hammer-agent/src/config.c:35-48` defines the context-disable settings used
  by those flags.

### Identity, titles, and sessions

- `hammer-agent/src/main.c:149-154` applies `--title` and `--task-id` as
  run-level configuration overrides.
- `hammer-agent/src/render/sticky_bar.c:33-41` renders `Task N:` and the
  title; these are display inputs, not model context.
- `hammer-agent/src/session.c:487-498` records the effective task id in a new
  session.
- `hammer-agent/src/session.c:630-650` writes session identity and Git state.
- `hammer-agent/src/cli.c:445-507` resolves `-c` and `--resume`; `--task-id`
  affects `-c` lookup only and does not alter session selection.
- `hammer-agent/src/main.c:59-84` restores provider/model/effort/preset from a
  resumed conversation.

## 2. CLI contract

### Syntax

```text
hammer-agent --agent <pm|task|bugfix> [OPTIONS]
```

`--agent=pm`, `--agent=task`, and `--agent=bugfix` are equivalent because the
C parser uses a required long-option argument. There is no short alias and no
bare positional role form.

The exact accepted values are the lowercase strings:

- `pm`
- `task`
- `bugfix`

Values are case-sensitive. `PM`, `task-agent`, `bug`, empty values, and all
other strings are invalid.

The help entry must be exactly:

```text
--agent <pm|task|bugfix>  Select role behavior and load its canonical prompt.
```

### Errors

A missing argument uses the existing `getopt_long` required-argument path and
must print:

```text
hammer-agent: option '--agent' requires an argument
Try 'hammer-agent --help' for usage.
```

An unknown value must print an actionable validation error before session,
provider, or model work:

```text
hammer-agent: --agent must be one of: pm, task, bugfix (got 'qa')
```

The value in parentheses is the exact value supplied by the user. An empty
value is shown as `''`. The exit status is nonzero.

If `--agent` is supplied more than once, the last occurrence wins. This
matches the existing last-occurrence behavior of other value flags and avoids
adding a new duplicate-flag rule.

## 3. Role prompt discovery

Role prompt filenames are fixed by role:

| Role | Canonical filename |
| --- | --- |
| `pm` | `PROJECTMANAGER.md` |
| `task` | `TASK_AGENT.md` |
| `bugfix` | `BUG_RESEARCHER.md` |

Discovery is deterministic:

1. If `HAMMER_AGENT_ROLE_PROMPT_DIR` is set and non-empty, use exactly
   `<dir>/<filename>`. If that file is missing or unreadable, fail; do not
   silently fall back to another source.
2. Otherwise, use `<repository-root>/prompts/<filename>`, where
   `<repository-root>` is resolved by the identity rules in section 5.
3. If neither source has the file, fail before a model turn with:

   ```text
   hammer-agent: role prompt not found: <resolved-path>
   ```

   The diagnostic must also state that `HAMMER_AGENT_ROLE_PROMPT_DIR` can
   select the directory containing the canonical prompt.

`HAMMER_AGENT_ROLE_PROMPT_DIR` is the deployment mechanism for prompts owned
by another repository. In particular, `hammer-factory` can point task and
bug-fix launches at its canonical `prompts/` directory without copying or
duplicating prompt text in `hammer-agent`.

The same 64 KiB file limit used for project context and configured prompt
files applies to role prompts. An oversized role prompt is an error, not a
silently truncated instruction file.

## 4. Prompt precedence and context flags

When `--agent` is omitted, behavior is byte-for-byte unchanged.

When `--agent` is present, the final model-facing system message has this
order:

1. configured base `system_prompt` (or the built-in base prompt);
2. configured `system_prompt_append`, unless `--no-system` is present;
3. environment, global `AGENTS.md`, project `AGENTS.md`, and skills, under the
   existing context rules;
4. the selected role prompt;
5. the role identity section described in section 5.

The selected role prompt is last so it wins conflicts with a configured append,
an ordinary `SOUL.md`, or `AGENTS.md`. When `--agent` is present, the ordinary
root `SOUL.md` is not loaded: it may contain a different role's persona. Role
prompts replace `SOUL.md`; they do not stack with it.

Flag precedence is:

| Flag | Effect with `--agent` |
| --- | --- |
| `--raw` | Highest precedence. Sends only user prompt text: no base prompt, role prompt, identity, environment, `AGENTS.md`, `SOUL.md`, skills, or tools. The role value is still parsed and validated, but its prompt is not loaded. |
| `--bare` | Keeps the base prompt, environment, tools, and the explicitly selected role prompt/identity. Omits `AGENTS.md`, ordinary `SOUL.md`, skills, and subagent guidance. |
| `--no-system` | Omits only configured `system_prompt_append`. The role prompt and identity remain. |

The explicit role is not project context, so `--bare --agent task` still loads
the task role prompt. `--raw` is stronger because its documented meaning is
“prompt text only.”

## 5. Role identity

The role prompt is followed by one `# Role Identity` section. It contains only
the values that are available:

- **Role:** the selected role.
- **Task ID:** the effective `task_id` override/configuration value, when it
  is greater than zero.
- **Title:** the effective `title` override/configuration value, when set.
- **Repository path:** the main repository root.
- **Task worktree:** the current linked-worktree root, for the `task` and
  `bugfix` roles.

The task role requires a positive task id. Without one, validation fails
before a model turn:

```text
hammer-agent: --agent task requires a task id (use --task-id=N)
```

The repository root is resolved from the Git common directory:

1. run `git rev-parse --path-format=absolute --git-common-dir` in the current
   directory;
2. the parent of that directory is the main repository root;
3. if the resulting worktree root basename is `.tasks`, its parent is the
   repository root (the task store is a separate Git worktree).

The current task worktree is `git rev-parse --show-toplevel`. If either
required Git identity cannot be resolved for `pm` or `task`, fail before a
model turn with an actionable diagnostic. Bug-fix runs may report a missing
worktree but retain the repository root, because a bug may be investigated
from the main checkout.

Role-specific identity requirements are:

- `pm`: repository path is required. Task id `0` remains the PM sentinel and
  is omitted from the identity section. The PM does not get a task worktree.
- `task`: positive task id, repository path, and task worktree are all
  required.
- `bugfix`: repository path is required. Bug id and bug-document path remain
  inputs in the initial user prompt, as they are today; `--task-id` is not
  repurposed as a bug id. The current worktree is included when available.

`--title` remains primarily a sticky-bar label, but with an explicit role it
is also repeated in role identity so the model can identify the assignment.
This does not change title rendering.

## 6. Existing option compatibility

- `--task-id=N` remains a non-negative integer. It continues to render the
  sticky-bar prefix and to select the session for `-c`. With `--agent task`, it
  is also the required model-visible task id.
- `--title=TEXT` continues to render the sticky title. With `--agent`, it is
  also included in role identity.
- `-c, --continue` remains mutually exclusive with `--resume` and continues to
  select the newest session in the current directory. With `--task-id=N`, it
  selects the newest session with that task id. Role selection does not alter
  session lookup.
- `--resume[=ID]` remains unchanged. The selected session still restores
  provider/model/effort/preset; it does not restore a role.
- `--agent` is a per-run setting and is not added to the session schema. A
  resumed run uses the role supplied on that invocation. If no role is
  supplied on resume, the existing cwd-based context behavior applies.
- Provider, model, effort, preset, prompt, JSON, non-interactive, no-session,
  no-code, help, and version behavior is unchanged.

## 7. Implementation ownership

The implementation owner is hammer-agent task 7, **Replace PM flag with generic
agent selection**, on branch `7-PROGRESSING`. Its implementation commit is
`0cf2be5` (`Add generic agent role selector`). Tasks-ai task 657 must remain
`BLOCKED` and must not duplicate or compete with that implementation; it is
only a coordination placeholder for the cross-board dependency.

Hammer-factory task 658 remains the owner of the canonical
`prompts/TASK_AGENT.md` content. Hammer-agent task 7 consumes that content
through `HAMMER_AGENT_ROLE_PROMPT_DIR`; it does not copy the prompt text.

## 8. Task 7 implementation mapping

Hammer-agent task 7 implements this contract at the following locations:

- `src/cli.c:64` documents `--agent <pm|task|bugfix>`.
- `src/cli.c:198`, `src/cli.c:230`, and `src/cli.c:317-321` implement the
  required argument, last-occurrence selection, and unknown-value error.
- `src/cli.h:43` stores the parsed role.
- `src/agent_role.h:7-19` defines the exact roles and prepared role context.
- `src/agent_role.c:18-45` maps roles to canonical prompt filenames and parses
  exact lowercase values.
- `src/agent_role.c:78-124` resolves the repository and linked task worktree.
- `src/agent_role.c:126-165` implements the explicit-directory then
  repository-local discovery order, 64 KiB limit, and actionable missing-file
  error.
- `src/agent_role.c:181-252` builds role identity and enforces task-role id
  and worktree requirements.
- `src/main.c:227-246` validates task identity before provider/model work and
  prepares the role context.
- `src/agent_core.c:141-177` places the role prompt and identity last and
  preserves raw/no-system behavior.
- `src/agent_env.c:564-599` suppresses ordinary `SOUL.md` when a role is
  selected while preserving `AGENTS.md` and skills behavior.
- `tests/test_agent_role.c`, `tests/test_cli.c`,
  `tests/test_agent_core.c`, `tests/test_agent_env.c`, and
  `tests/e2e/test_oneshot.py` cover parsing, discovery, identity, precedence,
  `SOUL.md` replacement, and rejection before a provider request.

The task 7 branch's recorded focused `make tests` and `make lint` evidence
states that both passed. Task 655 independently confirmed the contract-focused
`agent_role`, `cli`, `agent_core`, and `agent_env` tests plus the
`e2e/oneshot` scenario: 5 tests passed, 0 failed. The binary's help contains
the exact `--agent <pm|task|bugfix>` entry, and `--agent=qa` exits 1 before a
provider request with the confirmed error. Task 655 does not modify or
promote that C repository implementation; task 7 owns its own validation and
review.
