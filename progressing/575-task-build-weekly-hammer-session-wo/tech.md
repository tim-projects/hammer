Implement a weekly session-review workflow for Hammer Agent sessions.

Primary corpus:
- $XDG_STATE_HOME/hammer-agent/sessions/<encoded-cwd>/*.jsonl (default ~/.local/state/hammer-agent/sessions/...).
- Each JSONL line is either a control record (`type`) or a conversation item (`kind`).
- Reconstruct the live conversation by applying `undo` records in order.
- Pair tool calls and results by `call_id`, not adjacency.
- Preserve item provenance (`origin`) so interrupted, skipped, refused, summarized, task-note, and compaction records are classified correctly.
- Analyze ordered semantic sequences across all project buckets, while retaining project/cwd, provider, model, effort, preset, git metadata, usage, cost, and elapsed-time dimensions.

Expected analysis dimensions:
- recurring task/workflow families;
- repeated read/edit/test or retry loops;
- user corrections and assistant/tool recovery patterns;
- unnecessary or inconsistent tool use;
- context pressure, compaction, undo, and abandoned branches;
- latency, token usage, and estimated cost by workflow/model/provider;
- interrupted, skipped, refused, or failed work;
- proposed workflow, prompt, tool, and model-selection improvements with evidence counts.

Privacy and scope:
- Treat sessions as sensitive: they can contain credentials, proprietary source, private prompts, file contents, command output, and reasoning.
- Default to local processing and redact or minimize sensitive values in generated summaries.
- Do not require global HTTP tracing. Session JSONL is the primary corpus.
- Treat transcripts as secondary because they are truncated on each startup and do not form a durable multi-session corpus.
- If transport/provider failure analysis is needed, support targeted, rotated trace capture separately rather than enabling one global trace path.

Operational requirements:
- Select a weekly interval robustly, including sessions resumed across days; use per-file offsets or modification time rather than header timestamp alone.
- Make the interval and project scope explicit.
- Produce a stable Markdown report with methodology, corpus coverage, recurring patterns, evidence counts, uncertainty, and prioritized recommendations.
- Make the workflow safe to rerun without duplicating previously reviewed records.
- Provide a clear command or entry point for an agent to run the weekly review.
- Avoid changing Hammer Agent's session format unless the pilot demonstrates a specific missing field that blocks the review.
