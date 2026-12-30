# Bug Report: PM task-agent launch workflow failed for task 612

Report date: 2026-12-08
Reported by: tasks-ai Project Manager agent
Status: Open
Affected repository: `tasks-ai`
Affected component: Project Manager task-agent launch workflow; `hammer-factory` local task-agent launcher
Affected task: tasks-ai task 612 (`Fix full-suite validation failures exposed by task 582`)
Related tools: `hammer`, `hammer-factory`, `hammer-agent`, tmux

## 1. Executive assessment and direct answer

The user's assessment is substantially correct.

The primary failures were operator/PM errors caused by insufficient knowledge of the correct launch workflow:

1. I initially ran the task-board command from `.tasks/` instead of the repository root, even though the PM instructions require Hammer commands to be run from the repository root.
2. I attempted to promote task 612 before satisfying its research gate.
3. I used a documented factory JSON command, but did not verify that the resulting pane actually contained a running task agent before treating the launch as successful.
4. After the factory failed to launch the agent, I manually launched the first replacement from `.tasks/`, causing it to inherit the PM-only `SOUL.md` context. That agent then tried to act as a PM rather than as a task agent.
5. I ran expensive full-suite validations concurrently, which caused 90-minute timeout failures for tasks 425 and 380.

There were also genuine tool defects, but they did not excuse the operational mistakes:

1. `hammer-factory` reported a successful local agent launch even though it never launched `hammer-agent` in the task pane.
2. The factory's local window allocator accepts a `shell_cmd` argument but discards it, so the intended `cd ... && hammer-agent ...` command was never executed.
3. The factory's custom-prompt path prints the prompt to the pane before the agent starts; it does not submit that prompt as agent input. The JSON API help says `agent ... [prompt]` starts the agent "with custom prompt", which is misleading.
4. The factory does not verify that the new pane is alive and running `hammer-agent` before returning `success: true`.

Therefore: the user is right that this mostly reflects my incorrect launch knowledge and execution. Calling the entire incident a "tool failure" was inaccurate. The factory contains real bugs, but the initial board-location error and the incorrect `.tasks/` working-directory launch were mine.

## 2. Impact

- Task 612 did not start on the first or second launch attempt.
- Time was lost to repeated full-suite runs and incorrect working directories.
- The first manual replacement agent inherited PM-only instructions and attempted to manage tasks instead of implementing task 612.
- Two concurrent transition validations for tasks 425 and 380 exhausted the 90-minute pytest timeout and were rejected.
- Task 612 eventually started in the correct repository context, but its work was delayed substantially.
- No pipeline gate was intentionally bypassed. Failed transitions remained in their original state.
- Task 612's implementation agent is still active; its focused checks pass, while its latest full suite ended with 2 failures in store concurrency/write tests. Those failures are being handled by the task agent and were not hidden with `--force`.

## 3. Exact launch commands used

### 3.1 First board command — wrong working directory

Command:

```bash
hammer tasks -j list
```

Effective working directory:

```text
/home/vscode/git/tasks-ai/.tasks
```

Observed error:

```text
Task not initialized.
WHY: NO WORKTREE FOUND. HAMMER need foundation.
HOW: Run './hammer tasks init'.
```

Correct command and working directory:

```bash
cd /home/vscode/git/tasks-ai
./hammer tasks -j list
```

### 3.2 First transition attempt — research gate not satisfied

Command:

```bash
cd /home/vscode/git/tasks-ai
./hammer tasks move 612 ready
```

Observed error:

```text
NEXT STEP: Record the required research findings for task 612.
WHAT: Research pass not recorded.
WHY: HAMMER demands read-only research (codebase file / online search) before READY.
HOW: Run 'hammer tasks modify 612 --research "<findings>"'. File path works for bulk notes.
CONSEQUENCE: BACKLOG -> READY stays blocked. NO research, NO ready.
```

### 3.3 Invalid activity-log command

Command:

```bash
./hammer tasks -j log 612 "Agent launch failure: ..."
```

Observed error:

```text
argument command: invalid choice: 'log'
(choose from init, init-hooks, save, restore, list, current, show, review, checkpoint, link, unlink, unarchive, create, audit, modify, move, delete, mount, reconcile, cleanup, config, upgrade, check, undo, verify, doctor)
```

### 3.4 First task-agent launch — factory command

Command:

```bash
cd /home/vscode/git/tasks-ai
hammer-factory -j agent /home/vscode/git/tasks-ai 612 "Work on bug task 612: ..."
```

Reported result:

```json
{
  "success": true,
  "data": {
    "task_id": 612,
    "tmux_window": "tasks-ai:1",
    "message": "started",
    "switched": true
  }
}
```

Actual pane state:

```text
pane_current_command=bash
pane_current_path=/home/vscode/git
```

Observed pane text included:

```text
bash: $: command not found
```

No `hammer-agent` process was running for task 612.

### 3.5 Second task-agent launch — wrong working directory

Command:

```bash
tmux kill-window -t tasks-ai:1
tmux new-window -d -t tasks-ai -n tasks-ai:612 \
  -c /home/vscode/git/tasks-ai/.tasks \
  "/home/vscode/.local/bin/hammer-agent --title 'Fix full-suite validation failures exposed by task 582' --task-id 612"
tmux send-keys -t tasks-ai:1 "Work on bug task 612: ..." Enter
```

The agent started, but because `.tasks/SOUL.md` is the PM-only project context, it behaved like a PM. It reported:

```text
I'll inspect task 612, its research requirements, and the repository workflow before starting an agent.
```

Its task CLI calls then failed because Hammer was being run from `.tasks/` rather than the repository root:

```text
{"success": false, "error_code": "TASK_NOT_FOUND", ...}
```

and:

```text
Task not initialized.
```

### 3.6 Final task-agent launch — correct working directory and prompt delivery

Command:

```bash
tmux send-keys -t tasks-ai:1 Escape Escape
tmux kill-window -t tasks-ai:1
tmux new-window -d -t tasks-ai -n tasks-ai:612 \
  -c /home/vscode/git/tasks-ai \
  "/home/vscode/.local/bin/hammer-agent --title 'Fix full-suite validation failures exposed by task 582' --task-id 612"
tmux send-keys -t tasks-ai:1 "Work on bug task 612: ..." Enter
```

This launched a task agent from the repository root, outside the PM tab, and delivered the instruction as actual interactive input. The resulting agent remained active and began the task.

## 4. Root causes

### 4.1 PM working-directory error — PM responsibility

Hammer's task store commands expect the repository root, not `.tasks/`. The PM instructions explicitly say:

- Always use `-j`.
- Run Hammer commands from the repository root.
- Never run task agents in the PM tab.

I violated the repository-root requirement twice: first for the board, then for the replacement task agent. The second violation was especially significant because `.tasks/SOUL.md` deliberately installs PM-only behavior.

### 4.2 Incorrect task lifecycle sequence — PM responsibility

Task 612 was in `BACKLOG` and had no recorded research. I attempted `BACKLOG -> READY` before inspecting the gate and recording research. Hammer correctly rejected the transition. The agent later handled the research step as part of the task.

### 4.3 Reliance on a success response without runtime verification — PM responsibility

The factory JSON response said `success: true` and `message: started`, but I did not verify the pane command/process before treating the launch as complete. The correct operational check is:

```bash
tmux list-panes -t tasks-ai:1 \
  -F 'pid=#{pane_pid} cmd=#{pane_current_command} path=#{pane_current_path}'
```

A successful task-agent launch must show `cmd=hammer-agent` and a live process.

### 4.4 Local factory launcher discards the agent command — tool defect

In `hammer-factory/hammer_factory/tmux.py`, `_allocate_local_window(session, name, shell_cmd)` receives the fully constructed agent command, but calls:

```python
ok, err = _tmux(["new-window", "-d", "-t", session, "-n", name])
```

It does not pass `shell_cmd` to tmux. The resulting window runs the user's shell rather than `cd <workdir> && hammer-agent ...`.

The caller does construct the correct command in `_agent_line()`, including:

```text
cd <workdir> && printf '<prompt>' && hammer-agent -c --title ... --task-id ...
```

but the local allocator drops that command.

Impact: `start_agent_session()` and the JSON `agent` endpoint can report a successful launch while creating only an idle shell.

### 4.5 Custom prompt is printed, not submitted — tool defect

`_agent_line()` builds:

```text
printf '%s\n\n' '<prompt>' && hammer-agent ...
```

For an interactive `hammer-agent`, this only displays text in the pane. It does not make the prompt agent input. The JSON API documents the third argument as a custom prompt, implying that it will be handled by the agent.

Impact: even if the local allocator were fixed to execute `shell_cmd`, the custom prompt would remain visible but unprocessed until a user manually submitted it.

### 4.6 Local launch always uses `-c` — latent tool defect

The factory adds `-c` to every local task-agent command. The `hammer-agent` help defines `-c` as resuming the most recent conversation for the directory/task. For a genuinely new task, there may be no prior conversation to resume. This was not the observed local failure because the local allocator discarded the entire command, but it should be covered by the fix.

### 4.7 No post-launch health check — tool defect

The factory considers successful tmux window creation equivalent to successful agent startup. It does not verify:

- pane liveness,
- `pane_current_command == hammer-agent`,
- the expected process command line,
- or that the task instruction was accepted.

This allowed the false-positive success response for task 612.

### 4.8 PM documentation and CLI disagree about `tasks log` — tool/documentation defect

The PM reference lists `hammer tasks -j log <id> "message"`, but the current CLI has no `log` subcommand. I attempted that documented command before checking `hammer tasks modify --help` / the top-level command list.

Impact: incident logging initially failed and required a direct append to the task's `activity.log`.

## 5. Complete error inventory, ownership, and mitigation

| # | Error or failure | Ownership | Root cause | Mitigation applied | Remaining action |
|---|---|---|---|---|---|
| 1 | `hammer tasks -j list` returned `Task not initialized` from `.tasks/` | PM | Wrong working directory | Re-ran from `/home/vscode/git/tasks-ai`; used `./hammer` | PM workflow must always `cd` to repo root first |
| 2 | `move 612 ready` rejected: research pass not recorded | PM | Lifecycle gate was not inspected/satisfied before promotion | Started the task agent and directed it to record research before advancing | Factory/API is working as designed here |
| 3 | `hammer tasks -j log` rejected: invalid choice `log` | PM + documentation defect | PM instructions reference a removed/unsupported subcommand | Appended the incident directly to task `activity.log` and `.tasks/logs/BUGS.md` | Restore a supported log command or correct PM documentation |
| 4 | Factory returned `success: true`, but no `hammer-agent` ran | Tool defect + PM verification gap | `_allocate_local_window` discards `shell_cmd`; no health check | Diagnosed pane/process, killed idle tab, manually launched the agent | Fix factory local allocation and add startup health checks |
| 5 | First replacement agent inherited PM behavior | PM | Task agent was launched with cwd `.tasks/`, which loads PM-only `SOUL.md` | Stopped it and relaunched from the repository root | Task agents must never use `.tasks/` as cwd |
| 6 | Replacement agent's `hammer tasks show/list` failed | PM | Same wrong-cwd issue, now inside the task agent | Relaunched from repository root | Enforce repo-root cwd in launch API |
| 7 | Prompt appeared before the agent had usable input | Tool defect + PM misunderstanding | Factory prints the custom prompt with `printf`; it does not submit it. I initially interpreted the visible prompt as submitted input | After launching the interactive agent, submitted the instruction with `tmux send-keys ... Enter` in the dedicated task tab | Factory should pass the prompt to `hammer-agent` as real input and test that behavior |
| 8 | `hammer-agent` factory command includes `-c` | Tool defect | `-c` means continuation/resume and may be invalid for a new task | Manual final launch omitted `-c` | Factory should use `-c` only when explicitly resuming |
| 9 | Factory had no runtime proof of agent startup | Tool defect + PM verification gap | Success means only that a tmux window was allocated | Verified with `tmux list-panes` and process inspection | Return an error if the agent process does not remain alive |
| 10 | Task 612 research command accidentally reran the full pytest suite | Task-agent error | Backticks inside a double-quoted shell argument triggered command substitution | Allowed the already-running suite to finish; no state was lost | Use a file argument: `hammer tasks modify 612 --research /tmp/research.md`; never place executable backtick text in shell arguments |
| 11 | Task 425 `move done` rejected: `FORBIDDEN_TRANSITION` | PM | Attempted to skip required pipeline states | Returned to `PROGRESSING -> TESTING` sequence | PM must follow legal transitions only |
| 12 | Task 425 `move testing` rejected: unfinished acceptance criteria | PM + expected gate | Criteria had not yet been updated after verifying the superseding fix | Ran focused tests, updated criteria with evidence, then retried | None; gate worked correctly |
| 13 | Task 425 and 380 transitions warned `Not in a task worktree` | PM | Transition commands were initially run from the main checkout | Mounted each worktree and reran from `.task-worktrees/<id>-PROGRESSING` | Always execute task transitions from the task worktree |
| 14 | Task 425/380 mount and modify commands waited on `.tasks/.hammer-lock` | PM orchestration + tool serialization | A long production-check operation held the store lock while additional commands were launched concurrently | Waited for the lock holder to finish; verified no lock remained | Avoid concurrent store-mutating commands |
| 15 | Tasks 425 and 380 pytest exceeded the configured 90-minute timeout | PM orchestration error | Multiple full suites ran concurrently (two 425 attempts, two 380 attempts, and task 612's suite), causing severe contention | Let the suites finish, then retried task 380 serially; task 380 reached `TESTING` | Retry task 425 serially; enforce one full validation suite at a time |
| 16 | Task 612 baseline suite ended with 2 Unref lint failures | Existing code/test defect | Stale/environment-dependent expectations | Task agent updated fixtures and added Ruff module fallback coverage | Task agent continues task-level verification |
| 17 | Task 612 post-fix full suite ended with 2 store concurrency/write failures | Existing or newly exposed defect | Failures are in `test_store_concurrency.py` and `test_store_writes.py`; possibly aggravated by concurrent suites | Left the task in `PROGRESSING`; did not bypass the gate | Task agent must classify and fix or explicitly link these failures |
| 18 | Initial board command used the global `hammer` rather than repository `./hammer` from the wrong cwd | PM | Wrong cwd and ambiguous executable choice | Used `./hammer` from repo root for subsequent commands | Standardize on repo-root `./hammer` |

## 6. Reproduction of the tool defect

### 6.1 Local launcher reports success but does not start the agent

1. From the `hammer-factory` checkout, select a valid local repo/task.
2. Run:

   ```bash
   hammer-factory -j agent /home/vscode/git/tasks-ai 612 "test prompt"
   ```

3. Observe the JSON response reports:

   ```json
   {"success": true, "data": {"message": "started", "tmux_window": "tasks-ai:1"}}
   ```

4. Inspect the pane:

   ```bash
   tmux list-panes -t tasks-ai:1 \
     -F 'cmd=#{pane_current_command} path=#{pane_current_path}'
   ```

5. Expected currently: `cmd=bash`; no `hammer-agent` process.

### 6.2 Custom prompt is not submitted

After fixing the local command allocation, the factory shell line still uses `printf` before an interactive agent. Reproduce by starting a task with a unique custom prompt and observing that the prompt is displayed above the interactive prompt but the agent does not begin work until another input is submitted.

## 7. Required fix

1. In `_allocate_local_window`, pass `shell_cmd` to `tmux new-window` as the command argument. Alternatively, separate window allocation from command execution so the command cannot be silently dropped.
2. Start task agents in the task's mounted worktree when present; otherwise use the repository root. Never use `.tasks/` as a task-agent working directory.
3. Deliver a custom prompt as actual `hammer-agent` input, not with `printf`. Prefer a positional prompt for non-interactive startup or a tested input-submission mechanism for the interactive REPL.
4. Do not add `-c` for a new task. Use continuation only for an explicit resume operation.
5. After window creation, wait briefly and verify the pane is alive and `pane_current_command` is `hammer-agent` (or verify the expected process command line). Return `AGENT_START_FAILED` when verification fails.
6. Add regression tests for:
   - local task agent command includes `cd <workdir>` and `hammer-agent`,
   - local task agent does not merely create an idle shell,
   - custom prompt is submitted to the agent,
   - a new task does not use `-c`,
   - a task in `.tasks/` cannot be launched from the PM-only directory,
   - JSON `agent` returns failure when the agent process exits immediately.
7. Restore a supported task activity-log command or correct the PM reference to remove `hammer tasks log`.
8. Add a PM operational preflight:
   - repository root confirmed,
   - task exists,
   - current state and required next step confirmed,
   - task worktree mounted if required,
   - dedicated task tab exists,
   - pane command is `hammer-agent`,
   - prompt accepted,
   - exactly one full validation suite runs at a time.

## 8. Evidence

### Repository and task state

- Task 612 record: `.tasks/progressing/612-issue-fix-full-suite-validation-fail/`
- Task 380 current record: `.tasks/testing/380-issue-convert-blocked-state-to-block/`
- Task 425 current record: `.tasks/progressing/425-issue-fix-no-default-branch-patch-sn/`
- Active task pane at report time: `tasks-ai:1`
- Active task-agent command at report time:

  ```text
  /home/vscode/.local/bin/hammer-agent --title 'Fix full-suite validation failures exposed by task 582' --task-id 612
  ```

### Factory source locations

- `/home/vscode/git/hammer-factory/hammer_factory/tmux.py:22` — `_allocate_local_window`
- `/home/vscode/git/hammer-factory/hammer_factory/tmux.py:42` — local `tmux new-window` call omits `shell_cmd`
- `/home/vscode/git/hammer-factory/hammer_factory/tmux.py:347` — `_agent_line`
- `/home/vscode/git/hammer-factory/hammer_factory/tmux.py:366` — prompt is emitted with `printf`
- `/home/vscode/git/hammer-factory/hammer_factory/tmux.py:416` — `start_agent_session`
- `/home/vscode/git/hammer-factory/hammer_factory/tmux.py:454` — factory unconditionally adds `-c`
- `/home/vscode/git/hammer-factory/hammer_factory/json_api.py:180` — JSON `agent` endpoint
- `/home/vscode/git/hammer-factory/hammer_factory/json_api.py:198` — endpoint delegates to `start_agent_session`
- `/home/vscode/git/hammer-factory/README.md:101` — JSON API documentation
- `/home/vscode/git/hammer-factory/README.md:155` — `agent` endpoint documentation

### Task 612 launch evidence

- First factory response: `success: true`, `message: started`
- Pane after response: `pane_current_command=bash`
- First manual replacement: cwd `/home/vscode/git/tasks-ai/.tasks`
- Replacement symptom: `TASK_NOT_FOUND` / `Task not initialized`
- Final manual replacement: cwd `/home/vscode/git/tasks-ai`, pane command `hammer-agent`, task agent remained active

### Validation evidence

- Tasks 425 and 380 concurrently emitted: `NEXT STEP: Tool 'pytest' timed out after 90 minutes.`
- Task 380 serial retry completed successfully and moved to `TESTING`.
- Task 425 remains in `PROGRESSING` pending a serial retry.

## 9. Hammer-ready task creation payload

The following content is structured for a new `issue` task. Hammer's create command accepts `--story`, `--tech`, `--criteria`, `--plan`, and `--repro` as either text or file paths.

### Title

```text
Fix task-agent launch success reporting and prompt delivery
```

### Type and priority

```text
Type: issue
Priority: 1
```

### Story

```text
As a Project Manager working through a task queue, I need the task-agent launch API to start the intended agent in the correct working directory and submit its instructions, so that a reported successful launch cannot leave me monitoring an idle shell or a PM-context agent.
```

### Tech

```text
hammer-factory's local _allocate_local_window function accepts shell_cmd but does not pass it to tmux new-window. start_agent_session therefore reports success after creating only a shell. The custom prompt path uses printf before an interactive hammer-agent, so the prompt is displayed but not submitted as agent input. The factory also unconditionally adds -c and performs no post-launch process health check. The PM-side incident also exposed a missing preflight requirement: task agents must run from the task worktree or repository root, never from the .tasks PM-control directory, and full validation suites must not run concurrently.
```

### Criteria

```text
- [ ] Local task-agent creation executes the constructed cd-and-hammer-agent command rather than only allocating an idle tmux shell
- [ ] A custom task-agent prompt is submitted as actual agent input and the agent begins the requested work without manual intervention
- [ ] A newly created task agent does not use hammer-agent continuation mode unless an explicit resume was requested
- [ ] The JSON agent endpoint returns an error when the agent process exits immediately instead of reporting success
- [ ] A task agent starts in the mounted task worktree when available and otherwise in the repository root, never in the .tasks PM-control directory
- [ ] Regression tests cover local command execution, prompt submission, new-task continuation behavior, immediate agent exit, and working-directory selection
- [ ] The PM task-launch workflow documents and enforces a preflight for repository root, task state, task worktree, dedicated task tab, live hammer-agent process, submitted prompt, and serialized full validation
- [ ] Task activity logging is supported by a documented command or the obsolete tasks log reference is removed
```

### Plan

```text
- [ ] Add failing tests for the local tmux command, custom prompt submission, continuation selection, startup health check, and working-directory selection
- [ ] Fix _allocate_local_window or separate window allocation from command execution so the task-agent command is always run
- [ ] Change custom prompt handling from printf to a tested agent-input submission mechanism
- [ ] Use continuation mode only for explicit resume requests
- [ ] Add post-start pane/process verification and propagate startup failures through start_agent_session and the JSON API
- [ ] Ensure task-agent workdir selection uses the task worktree or repository root and excludes .tasks
- [ ] Restore or remove the unsupported tasks log command according to the intended CLI contract
- [ ] Update PM launch documentation and operational preflight instructions
- [ ] Run the hammer-factory focused and full test suites, Ruff, and Pyright
```

### Repro

```text
- [ ] From hammer-factory, run hammer-factory -j agent /home/vscode/git/tasks-ai 612 "test prompt" for a local task with no existing agent tab
- [ ] Observe that the JSON response reports success and message started
- [ ] Run tmux list-panes -t tasks-ai:1 -F 'cmd=#{pane_current_command} path=#{pane_current_path}' and observe cmd=bash with no hammer-agent process
- [ ] Start a new local task agent with a unique custom prompt and observe that the prompt is printed above the interactive prompt but is not processed until a separate input is submitted
- [ ] Start a task agent with cwd .tasks and observe that it loads PM-only SOUL.md behavior and cannot use hammer tasks correctly from that directory
```

### Suggested creation command

After splitting the payload into the corresponding files, create the issue with:

```bash
cd /home/vscode/git/tasks-ai
./hammer tasks create \
  "Fix task-agent launch success reporting and prompt delivery" \
  --type issue \
  --priority 1 \
  --story logs/task-agent-launch/story.md \
  --tech logs/task-agent-launch/tech.md \
  --criteria logs/task-agent-launch/criteria.md \
  --plan logs/task-agent-launch/plan.md \
  --repro logs/task-agent-launch/repro.md
```

## 10. Correction to earlier incident log

The earlier `.tasks/logs/BUGS.md` entry labeled the task 612 launch as a `hammer-factory task-agent launch` failure without distinguishing PM misuse from the factory defect. That wording was incomplete. The corrected attribution is:

- PM responsibility: wrong board cwd, missing research preflight, wrong `.tasks/` task-agent cwd, insufficient post-launch verification, and concurrent full-suite execution.
- Tool defect: local factory launcher discards the agent command, custom prompt is printed rather than submitted, `-c` is unconditional, and startup is not health-checked.
- Documentation/tool drift: `hammer tasks log` is documented but unsupported.
