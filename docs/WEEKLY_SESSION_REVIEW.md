# Weekly Hammer Agent session review

The weekly review turns Hammer Agent's semantic session JSONL files into a local Markdown
report about recurring workflows, correction and tool loops, context pressure, interruptions,
refusals, latency, token use, cost, and model/provider selection.

The entry point is `scripts/weekly_session_review.py`. It uses only the Python standard
library.

## Run a review

From a Hammer checkout:

```sh
python3 scripts/weekly_session_review.py --week 2026-12-07
```

`--week` accepts any date in the week and normalizes it to a Monday-through-Sunday UTC
interval. With no date, the command selects the last complete UTC week.

The default corpus is:

```text
$XDG_STATE_HOME/hammer-agent/sessions/<encoded-cwd>/*.jsonl
```

If `XDG_STATE_HOME` is unset, the default is
`~/.local/state/hammer-agent/sessions`. Every project bucket is discovered; the review does
not limit analysis to the current repository.

Useful options:

```sh
python3 scripts/weekly_session_review.py \
  --week 2026-12-07 \
  --session-root /path/to/hammer-agent/sessions \
  --state-file /path/to/reviews/state.json \
  --output /path/to/reviews/weekly-2026-12-07.md \
  --project tasks-ai
```

`--project` is repeatable and accepts an exact `cwd`, an encoded bucket name, or a project
basename. The default scope is all project buckets.

The default state and report locations are:

```text
$XDG_STATE_HOME/hammer-agent/reviews/weekly-review-state.json
$XDG_STATE_HOME/hammer-agent/reviews/weekly-YYYY-MM-DD.md
```

State and reports are owner-readable and owner-writable (`0600`).

## What the analyzer does

1. Discovers JSONL files in every project bucket.
2. Selects files whose modification time falls in the requested UTC week. This includes a
   session created earlier and resumed during the week.
3. Reads one JSON record per line and tolerates malformed lines, including a partial final
   line left by a crash.
4. Applies `undo` records in order with Hammer Agent's typed-prompt semantics before live
   workflow analysis.
5. Pairs tool calls and results by `call_id`, not by adjacency. Parallel calls and results
   arriving in a different order remain paired.
6. Preserves and reports `compact_seed`, `continuation`, `interrupted`, `skipped`, `refused`,
   `summarized`, `task_note`, and `compaction` provenance.
7. Summarizes workflow signatures, prompt families, correction-like prompts, repeated tool
   loops, context pressure, compaction and undo behavior, elapsed time, tokens, recorded
   cost, and provider/model dimensions.
8. Produces evidence IDs and prioritizes workflow, prompt, tool, and model/provider
   recommendations linked to those IDs.

Per-file byte offsets are stored in the state file. Re-running the same week consumes only
newly appended bytes and does not duplicate records already included in its report. The
state stores minimized evidence and offsets, not raw prompts or tool output.

JSONL records do not have per-record timestamps. On a first review, an unconsumed file's
baseline is attributed to the week in which the file was last modified. Later reviews consume
only appended records, so a session resumed across days is not dropped or counted twice.

## Pilot behavior

The workflow is deliberately manual: running the command performs one local, explicit
interval review and does not install a scheduler, start a recurring process, contact a
provider, or modify session files. Repeated runs are safe because they consume only
newly appended bytes and rewrite the same interval report deterministically.

The initial pilot is reviewed as part of task 575 before this entry point is adopted as a
recurring maintainer workflow. Enabling scheduling is outside this scope and should be
considered separately only after the report remains useful and privacy-conscious across
several intervals.

## Privacy

Hammer Agent session files can contain credentials, proprietary source, private prompts,
file contents, command output, and model reasoning. Treat the session root and review state
as sensitive local data.

The analyzer is local-only and does not make network requests. By default, the report never
emits raw user or assistant text, tool arguments, tool output, reasoning, credentials, or full
working-directory paths. It emits aggregate counts, coarse prompt categories, tool names,
provider/model identifiers, and hashed project/session labels.

Do not publish or attach the raw session corpus or state file to an issue. Review generated
Markdown before sharing it.

## Targeted traces

Global HTTP tracing is neither required nor enabled by this workflow. Session JSONL is the
primary corpus.

If a specific transport failure needs more evidence, capture only the affected session with
a unique path and remove old traces on a bounded schedule. For example:

```sh
trace_dir="${XDG_STATE_HOME:-$HOME/.local/state}/hammer-agent/traces"
mkdir -p "$trace_dir"
trace_path="$trace_dir/trace-$(date -u +%Y%m%dT%H%M%SZ)-$$.jsonl"
HAMMER_AGENT_TRACE="$trace_path" hammer-agent --prompt "reproduce the selected failure"
find "$trace_dir" -type f -mtime +7 -delete
```

The unique timestamp and process ID prevent one run from truncating another trace. The
`find` command provides bounded retention. Traces can contain more private request and
response content than session JSONL, so apply the same local-only handling.

## Known limitations

The session corpus does not contain every HTTP attempt, transport error body, raw SSE event,
individual tool duration, authoritative interactive outcome, system prompt, or uncapped tool
output. Workflow and correction labels are deterministic heuristics, not proof that a task
succeeded or that a prompt was defective.
