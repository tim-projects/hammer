RESEARCH REPORT: Weekly review of Hammer Agent sessions

Decision summary
-----------------
Use the existing Hammer Agent semantic session JSONL files as the primary corpus for a weekly agent-based workflow review. The session data is sufficient for a strong first implementation focused on recurring workflows, correction loops, tool-use patterns, context pressure, model/provider cost and latency comparisons, interruptions, and actionable process improvements.

Do not change the session format yet. Do not make global HTTP tracing a prerequisite. A small pilot should first demonstrate that an agent can extract useful recurring workflow findings from the current corpus. Only add metadata to the session format if the pilot identifies a specific missing fact that blocks the analysis.

Current corpus evidence
-----------------------
A read-only metadata inventory on 2026-12-02 found:

- 158 session JSONL files across the session store;
- approximately 138,728,993 bytes (about 139 MB) of session data;
- 890 user-message records;
- 5,620 assistant-message records;
- 13,814 reasoning records;
- 33,693 tool-call records;
- 33,693 tool-result records;
- 28,767 turn-boundary records;
- 28,705 turn-usage records;
- 936 completed user-turn timing records;
- 27 undo records;
- 3 selection-change records;
- 156 session headers;
- zero unparseable JSONL lines in the sampled corpus.

Conversation content was not inspected for this report; only record types and counts were examined.

What session files contain
--------------------------
Session files are append-only JSONL. The first line is a session header, followed by conversation items and control records. The supported format is documented in docs/sessions.md and implemented by src/session.c.

Session header fields include:
- format and Hammer Agent version;
- session UUID and UTC creation timestamp;
- working directory;
- provider, model, effort, preset, and optional task ID;
- model label when it differs from the model ID;
- git branch, commit, and subject at session start;
- forked_from when applicable.

Control records include:
- selection changes for provider/model/effort/preset;
- undo records specifying the number of typed prompts that remain live;
- user_turn records containing completed user-turn elapsed time.

Conversation items include:
- user messages;
- assistant messages;
- reasoning state/text where exposed;
- tool calls with call_id, tool name, and raw JSON arguments;
- tool results with call_id and output;
- turn boundaries;
- turn usage with token counts, cache counts, elapsed time, cost/provenance details, served model, route, and response ID.

Item provenance distinguishes ordinary content from compact seeds, continuations, interrupted content, skipped or refused calls, summarized tool output, task notes, and compaction usage.

How resume works and why it matters to this analysis
-----------------------------------------------------
Resume does not restore terminal bytes or the previous screen layout. It reconstructs semantic conversation state:

session file
  -> session_load_all() in src/session.c
  -> agent_session_adopt() in src/agent_core.c
  -> history_render() in src/history.c
  -> display

The in-memory agent_session items exist regardless of whether disk recording is enabled. A weekly analyzer should use the same semantic reconstruction rules as resume.

Required reconstruction rules
-----------------------------
1. Scan all project buckets under the session root, not only the current working directory's bucket.
2. Parse one JSON record per line and tolerate one incomplete final line after a crash.
3. Apply undo records in order so abandoned branches are not counted as successful live workflows.
4. Pair tool calls and results by call_id, not adjacency; parallel calls may be stored as calls followed by multiple results.
5. Preserve item origin so interrupted, skipped, refused, summarized, task-note, and compaction records are classified correctly.
6. Respect output_hidden_tail so model-only annotations are not reported as user-visible output.
7. Treat session files as versioned input: ignore unknown record types and unknown item fields.

What the current data supports well
-----------------------------------
The session corpus is sufficient for a strong first workflow/process-mining implementation because it preserves the semantic sequence:

user request
  -> assistant text/reasoning
  -> tool call
  -> tool result
  -> correction or recovery
  -> additional tool call
  -> final assistant response

It supports these analyses:

- recurring task and workflow families;
- repeated read/edit/test or retry loops;
- user corrections and assistant/tool recovery patterns;
- unnecessary or inconsistent tool use;
- workflow latency and token/cost comparisons by model/provider;
- context pressure, compaction, and undo behavior;
- interrupted, skipped, refused, or failed work;
- proposed workflow, prompt, tool, and model-selection improvements with evidence counts.

The prior research confirmed that session output is appended at turn/tool-batch seams through session_log_append(), and that a resumed session loads the same semantic item model. This is the right durable corpus for weekly analysis.

Where session data is weaker
----------------------------
The session file is a resumable conversation state, not a complete run log. It does not contain every diagnostic event.

Missing or incomplete information includes:
- individual HTTP requests and responses;
- complete HTTP error bodies, including every retried 429 body;
- each transport retry attempt;
- raw SSE events;
- transport errors that produce no conversation item;
- authoritative closing outcome records for ordinary interactive runs (the one-shot --json stream has a result record, but session files do not generally have the same final outcome record);
- individual tool execution durations;
- complete raw tool stdout beyond the configured model-facing output cap;
- system prompt and advertised tool schemas for each session;
- local slash-command interactions that are not model conversation items;
- terminal/UI events;
- opaque provider reasoning when the provider does not expose reasoning text.

Consequences:
- exact per-tool latency analysis is only partial;
- task success must often be inferred from the ensuing conversation;
- prompt/system-prompt optimization needs additional context;
- transport/provider reliability analysis needs targeted traces;
- raw output analysis is limited to the capped/summarized user-visible content available in the session.

Transcript and trace assessment
------------------------------
Transcript:
- Mirrors the model-facing conversation and includes the current system prompt and tool schemas.
- Is truncated at process startup, so one fixed path does not form a durable multi-session corpus.
- Is secondary to session JSONL for weekly workflow mining.

Trace:
- Captures HTTP requests, response statuses, and parsed SSE events with timestamps.
- Credentials in known auth headers and registered credential values are redacted.
- The configured trace path is opened with truncation at each process startup; one fixed path retains only the latest process, not a weekly corpus.
- Requests and SSE payloads may contain much more private content than the session corpus.
- It should not be enabled globally for routine weekly review.

If transport analysis becomes necessary, capture traces only for selected sessions using unique rotated paths, bounded retention, and an explicit privacy policy. The weekly session review should remain useful without traces.

Recommended weekly review design
--------------------------------
Input:
- Session root: $XDG_STATE_HOME/hammer-agent/sessions, default ~/.local/state/hammer-agent/sessions.
- Explicit interval and optional project scope.
- A persisted per-file byte/record offset for resumable, idempotent processing.

Processing:
1. Discover all project buckets and session files.
2. Parse records and apply control records in order.
3. Reconstruct each session's live conversation, including undo semantics.
4. Pair calls/results by call_id.
5. Classify records by provenance and workflow phase.
6. Derive bounded workflow signatures and aggregate repeated patterns.
7. Join usage, elapsed-time, cost, provider/model, and project dimensions.
8. Redact or minimize sensitive values in report-facing summaries.

Output:
- A stable Markdown report containing:
  - date range and project scope;
  - corpus coverage and exclusions;
  - methodology and limitations;
  - recurring workflow families with evidence counts;
  - repeated correction/tool loops;
  - context/compaction/undo patterns;
  - interruptions/refusals/failures;
  - latency/token/cost comparisons;
  - uncertainty notes;
  - prioritized workflow, prompt, tool, and model/provider recommendations.

The report should make claims traceable to aggregate evidence while minimizing raw private content. Raw session records should remain the local source of truth.

Operational constraints
-----------------------
- Default session retention is 30 inactive days. Set session_retention_days=0 or archive a weekly snapshot before pruning if long-term analysis is required.
- Resumed sessions can span multiple days. Select weekly data by modification time or persisted per-file offsets, not only header timestamp.
- A naive reader that ignores undo records will report abandoned workflows as successful.
- Session content may contain credentials, proprietary source, private prompts, file contents, command output, and reasoning. Default to local processing and redact or minimize sensitive values in generated summaries.
- The existing corpus is large enough for a useful pilot without changing collection behavior.

Relationship to terminal resize/redraw research
-------------------------------------------------
This research supports keeping the session format stable for now:

- Completed turns can be redrawn from in-memory session items using the existing history rendering path.
- An immediate redraw during an active response still needs a small in-memory buffer for uncommitted assistant text.
- No broader persistent session format is required for the resize feature.
- The same semantic session data can power the weekly workflow analyzer.

The two use cases are compatible: session data is the durable corpus, while the in-memory buffer is transient live-state recovery.

Pilot recommendation
--------------------
Before adding any session fields or scheduling a recurring job, build the analyzer and run it against the existing corpus. Evaluate whether it identifies recurring workflows, repeated correction loops, and actionable improvements with credible evidence counts. If it does, retain the current session format and build the weekly agent workflow around it. If it does not, identify the smallest missing outcome or timing field rather than adding a complete diagnostic run log.
