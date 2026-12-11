#!/usr/bin/env python3
"""Generate a privacy-conscious weekly review of Hammer Agent session JSONL files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

STATE_VERSION = 2
ITEM_KINDS = {
    "user",
    "assistant",
    "tool_call",
    "tool_result",
    "reasoning",
    "turn_boundary",
    "turn_usage",
}
KNOWN_ORIGINS = {
    "compact_seed",
    "continuation",
    "interrupted",
    "skipped",
    "refused",
    "summarized",
    "task_note",
    "compaction",
}
PROMPT_CATEGORIES = {
    "fix": ("fix", "bug", "issue", "repair", "resolve"),
    "test": ("test", "pytest", "unit test", "integration test"),
    "review": ("review", "audit", "inspect"),
    "implement": ("implement", "add ", "create ", "build ", "feature"),
    "debug": ("debug", "investigate", "diagnose"),
    "document": ("document", "docs", "readme"),
    "deploy": ("deploy", "release", "publish"),
    "analyze": ("analyze", "compare", "research"),
}
CORRECTION_WORDS = re.compile(
    r"\b(?:no,|not that|wrong|still (?:failing|broken|not)|again|instead|incorrect|failed|broken|revert|undo)\b"
)
WORKFLOW_CATEGORIES = {
    "bash": "shell",
    "read": "inspect",
    "edit": "modify",
    "write": "modify",
    "task_wait": "wait",
}
USAGE_KEYS = (
    "input",
    "output",
    "cached",
    "elapsed_ms",
    "cost_total",
    "cost",
    "cost_estimated",
)


@dataclass(frozen=True)
class JsonlRecord:
    position: int
    end: int
    data: dict[str, Any]

    @property
    def record_type(self) -> str | None:
        value = self.data.get("type")
        return value if isinstance(value, str) else None

    @property
    def kind(self) -> str | None:
        value = self.data.get("kind")
        return value if isinstance(value, str) else None

    @property
    def origin(self) -> str | None:
        value = self.data.get("origin")
        return value if isinstance(value, str) else None


@dataclass
class ParsedSession:
    path: Path
    bucket: str
    records: list[JsonlRecord] = field(default_factory=list)
    live_positions: set[int] = field(default_factory=set)
    retired_positions: set[int] = field(default_factory=set)
    header: dict[str, Any] = field(default_factory=dict)
    selection: dict[str, Any] = field(default_factory=dict)
    malformed_lines: int = 0
    unknown_records: int = 0
    valid_end: int = 0


@dataclass
class ToolEvent:
    session_key: str
    call_position: int | None
    result_position: int | None
    tool_name: str
    result_origin: str | None
    hidden_tail: int
    paired: bool

    @property
    def event_position(self) -> int:
        return (
            self.result_position
            if self.result_position is not None
            else self.call_position or 0
        )


@dataclass
class ReviewResult:
    report: str
    output_path: Path
    state_path: Path
    selected_files: int
    new_records: int


def sha256_text(value: str, length: int = 12) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:length]


def safe_project_label(cwd: str, bucket: str) -> str:
    base = Path(cwd).name if cwd else bucket.rsplit(".", 1)[0].split(".")[-1]
    base = re.sub(r"[^A-Za-z0-9_.-]+", "-", base).strip("-") or "project"
    return f"{base} ({sha256_text(cwd or bucket, 8)})"


def safe_scope_label(value: str) -> str:
    return safe_project_label(value, value)


def file_state_key(path: Path) -> str:
    return sha256_text(str(path.resolve()), 32)


def classify_prompt(text: str) -> tuple[str, bool]:
    lowered = text.lower()
    category = "other"
    for name, markers in PROMPT_CATEGORIES.items():
        if any(marker in lowered for marker in markers):
            category = name
            break
    return category, bool(CORRECTION_WORDS.search(lowered))


def parse_jsonl(path: Path, bucket: str) -> ParsedSession:
    parsed = ParsedSession(path=path, bucket=bucket)
    with path.open("rb") as handle:
        while True:
            position = handle.tell()
            raw = handle.readline()
            if not raw:
                break
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                parsed.malformed_lines += 1
                continue
            if not isinstance(data, dict):
                parsed.unknown_records += 1
                continue
            record = JsonlRecord(position, handle.tell(), data)
            parsed.records.append(record)
            parsed.valid_end = record.end
    reconstruct_session(parsed)
    return parsed


def typed_prompt(record: JsonlRecord) -> bool:
    return record.kind == "user" and record.origin is None


def user_turn_cut(records: list[JsonlRecord], keep_user_turns: int) -> int:
    prompts_seen = 0
    for index, record in enumerate(records):
        if not typed_prompt(record):
            continue
        if prompts_seen == keep_user_turns:
            if index > 0 and records[index - 1].kind == "turn_boundary":
                return index - 1
            return index
        prompts_seen += 1
    return len(records)


def reconstruct_session(parsed: ParsedSession) -> None:
    live: list[JsonlRecord] = []
    header: dict[str, Any] = {}
    selection: dict[str, Any] = {}
    for record in parsed.records:
        record_type = record.record_type
        if record_type == "session":
            header = record.data
            selection.update(
                {
                    key: record.data[key]
                    for key in ("provider", "model", "effort", "preset")
                    if key in record.data
                }
            )
            continue
        if record_type == "selection":
            selection.update(
                {
                    key: record.data[key]
                    for key in ("provider", "model", "effort", "preset")
                    if key in record.data
                }
            )
            continue
        if record_type == "undo":
            keep = record.data.get("keep_user_turns")
            if isinstance(keep, int) and keep >= 0:
                cut = user_turn_cut(live, keep)
                parsed.retired_positions.update(item.position for item in live[cut:])
                live = live[:cut]
            continue
        if record_type == "user_turn":
            continue
        if record.kind in ITEM_KINDS:
            live.append(record)
        else:
            parsed.unknown_records += 1
    parsed.header = header
    parsed.selection = selection
    parsed.live_positions = {record.position for record in live}


def pair_tool_events(session_key: str, records: list[JsonlRecord]) -> list[ToolEvent]:
    calls: dict[str, list[JsonlRecord]] = defaultdict(list)
    results: dict[str, list[JsonlRecord]] = defaultdict(list)
    for record in records:
        call_id = record.data.get("call_id")
        if not isinstance(call_id, str) or not call_id:
            continue
        if record.kind == "tool_call":
            calls[call_id].append(record)
        elif record.kind == "tool_result":
            results[call_id].append(record)

    events: list[ToolEvent] = []
    for call_id in sorted(set(calls) | set(results)):
        call_records = calls.get(call_id, [])
        result_records = results.get(call_id, [])
        paired_count = min(len(call_records), len(result_records))
        for index in range(paired_count):
            call = call_records[index]
            result = result_records[index]
            tool_name = call.data.get("tool_name")
            events.append(
                ToolEvent(
                    session_key=session_key,
                    call_position=call.position,
                    result_position=result.position,
                    tool_name=tool_name if isinstance(tool_name, str) else "unknown",
                    result_origin=result.origin,
                    hidden_tail=int(result.data.get("output_hidden_tail") or 0),
                    paired=True,
                )
            )
        for call in call_records[paired_count:]:
            tool_name = call.data.get("tool_name")
            events.append(
                ToolEvent(
                    session_key=session_key,
                    call_position=call.position,
                    result_position=None,
                    tool_name=tool_name if isinstance(tool_name, str) else "unknown",
                    result_origin=None,
                    hidden_tail=0,
                    paired=False,
                )
            )
        for result in result_records[paired_count:]:
            events.append(
                ToolEvent(
                    session_key=session_key,
                    call_position=None,
                    result_position=result.position,
                    tool_name="unknown",
                    result_origin=result.origin,
                    hidden_tail=int(result.data.get("output_hidden_tail") or 0),
                    paired=False,
                )
            )
    return sorted(events, key=lambda event: event.event_position)


def workflow_category(tool_name: str) -> str:
    return WORKFLOW_CATEGORIES.get(tool_name, tool_name or "unknown")


def bounded_workflow_signature(events: list[ToolEvent]) -> str:
    phases: list[str] = []
    for event in events:
        category = workflow_category(event.tool_name)
        if not phases or phases[-1] != category:
            phases.append(category)
    if len(phases) > 6:
        phases = [*phases[:5], "…"]
    return " → ".join(phases)


def sanitized_record(record: JsonlRecord) -> dict[str, Any]:
    if record.kind in ITEM_KINDS:
        result: dict[str, Any] = {
            "kind": "item",
            "item_kind": record.kind,
            "position": record.position,
        }
        origin = record.origin
        if origin:
            result["origin"] = origin
        if record.data.get("inherited") is True:
            result["inherited"] = True
        call_id = record.data.get("call_id")
        if isinstance(call_id, str) and call_id:
            result["call_key"] = sha256_text(call_id)
        tool_name = record.data.get("tool_name")
        if isinstance(tool_name, str) and tool_name:
            result["tool_name"] = tool_name
        if record.kind == "user":
            text = record.data.get("text")
            text = text if isinstance(text, str) else ""
            category, correction = classify_prompt(text)
            result["prompt_category"] = category
            result["correction"] = correction
            result["text_length"] = len(text)
        if record.kind == "tool_call":
            arguments = record.data.get("arguments")
            result["argument_length"] = (
                len(arguments) if isinstance(arguments, str) else 0
            )
        if record.kind == "tool_result":
            output = record.data.get("output")
            result["output_length"] = len(output) if isinstance(output, str) else 0
            hidden_tail = record.data.get("output_hidden_tail")
            result["hidden_tail"] = (
                int(hidden_tail) if isinstance(hidden_tail, int) else 0
            )
        if record.kind == "turn_usage":
            usage = record.data.get("usage")
            usage = usage if isinstance(usage, dict) else {}
            result["usage"] = {
                key: usage[key]
                for key in USAGE_KEYS
                if key in usage and isinstance(usage[key], (bool, int, float, str))
            }
            for key in ("provider", "model"):
                value = record.data.get(key)
                if isinstance(value, str) and value:
                    result[key] = value
        return result

    result = {"kind": "control", "position": record.position}
    record_type = record.record_type
    if record_type:
        result["control_type"] = record_type
    if record_type == "undo":
        keep = record.data.get("keep_user_turns")
        result["keep_user_turns"] = keep if isinstance(keep, int) else 0
    elif record_type == "user_turn":
        elapsed = record.data.get("elapsed_ms")
        result["elapsed_ms"] = elapsed if isinstance(elapsed, int) else 0
    elif record_type == "selection":
        for key in ("provider", "model", "effort", "preset"):
            value = record.data.get(key)
            if isinstance(value, str) and value:
                result[key] = value
    elif record_type == "session":
        for key in ("provider", "model", "effort", "preset"):
            value = record.data.get(key)
            if isinstance(value, str) and value:
                result[key] = value
        task_id = record.data.get("task_id")
        if isinstance(task_id, int):
            result["task_id"] = task_id
    return result


def session_key_for(path: Path, header: dict[str, Any]) -> str:
    session_id = header.get("id")
    identity = (
        session_id
        if isinstance(session_id, str) and session_id
        else str(path.resolve())
    )
    return sha256_text(identity, 16)


def default_session_root() -> Path:
    state_home = os.environ.get("XDG_STATE_HOME")
    base = Path(state_home) if state_home else Path.home() / ".local" / "state"
    return base / "hammer-agent" / "sessions"


def week_bounds(value: str | None, now: datetime | None = None) -> tuple[date, date]:
    current = now or datetime.now(timezone.utc)
    if value:
        try:
            selected = date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(
                f"invalid week date {value!r}; expected YYYY-MM-DD"
            ) from exc
    else:
        today = current.date()
        selected = today - timedelta(days=today.weekday() + 7)
    start = selected - timedelta(days=selected.weekday())
    return start, start + timedelta(days=7)


def format_duration(milliseconds: int) -> str:
    seconds = milliseconds / 1000
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{int(minutes)}m {seconds:.0f}s"
    hours, minutes = divmod(minutes, 60)
    return f"{int(hours)}h {int(minutes)}m"


def format_number(value: float) -> str:
    if isinstance(value, float):
        return f"{value:,.2f}"
    return f"{value:,}"


def project_matches(requested: Iterable[str], cwd: str, bucket: str) -> bool:
    values = list(requested)
    if not values:
        return True
    cwd_path = Path(cwd) if cwd else None
    candidates = {cwd, bucket}
    if cwd_path:
        candidates.add(cwd_path.name)
    return any(value in candidates for value in values)


def read_header(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            first = handle.readline()
        data = json.loads(first.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict) or data.get("type") != "session":
        return {}
    return data


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"version": STATE_VERSION, "files": {}, "sessions": {}, "intervals": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read review state {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"review state must be a JSON object: {path}")
    version = data.get("version")
    if version == 1:
        data["files"] = {
            sha256_text(str(Path(path).resolve()), 32): value
            for path, value in data.get("files", {}).items()
        }
        data["version"] = STATE_VERSION
    elif version != STATE_VERSION:
        raise ValueError(f"unsupported review state in {path}")
    data.setdefault("files", {})
    data.setdefault("sessions", {})
    data.setdefault("intervals", {})
    return data


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    os.chmod(temporary, stat.S_IRUSR | stat.S_IWUSR)
    temporary.replace(path)


def remove_session_records(state: dict[str, Any], session_key: str) -> None:
    state["sessions"].pop(session_key, None)
    intervals = state.get("intervals", {})
    for interval in intervals.values():
        interval[:] = [
            entry
            for entry in interval
            if not (
                isinstance(entry, list) and len(entry) == 2 and entry[0] == session_key
            )
        ]


def state_entry(session_key: str, position: int) -> list[Any]:
    return [session_key, position]


def interval_records(
    state: dict[str, Any], interval_key: str
) -> dict[str, dict[int, dict[str, Any]]]:
    result: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
    entries = state.get("intervals", {}).get(interval_key, [])
    sessions = state.get("sessions", {})
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 2:
            continue
        session_key, position = entry
        if not isinstance(session_key, str) or not isinstance(position, int):
            continue
        record = sessions.get(session_key, {}).get("records", {}).get(str(position))
        if isinstance(record, dict):
            result[session_key][position] = record
    return result


def usage_number(record: dict[str, Any], key: str) -> int | float:
    usage = record.get("usage", {})
    if not isinstance(usage, dict):
        return 0
    value = usage.get(key)
    return value if isinstance(value, (int, float)) else 0


def evidence_line(anchor: str, label: str, details: str) -> str:
    return f'<a id="{anchor}"></a>\n- **{label}** — {details}'


def generate_report(
    state: dict[str, Any],
    interval_key: str,
    start: date,
    end: date,
    selected_files: int,
    discovered_files: int,
    discovered_buckets: int,
    selected_buckets: set[str],
    scope_label: str,
) -> str:
    records_by_session = interval_records(state, interval_key)
    session_states = state.get("sessions", {})
    all_records_by_session: dict[str, dict[int, dict[str, Any]]] = {}
    for session_key, session_state in session_states.items():
        stored = session_state.get("records", {})
        if not isinstance(stored, dict):
            continue
        converted = {
            int(position): record
            for position, record in stored.items()
            if isinstance(record, dict) and str(position).isdigit()
        }
        all_records_by_session[session_key] = converted

    provenance = Counter({origin: 0 for origin in KNOWN_ORIGINS})
    prompt_counts: Counter[str] = Counter()
    correction_counts: Counter[str] = Counter()
    tool_counts: Counter[str] = Counter()
    tool_paired: Counter[str] = Counter()
    tool_unmatched: Counter[str] = Counter()
    tool_loops: Counter[str] = Counter()
    workflows: Counter[str] = Counter()
    loop_evidence: Counter[str] = Counter()
    usage_by_model: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "requests": 0,
            "input": 0,
            "output": 0,
            "cached": 0,
            "elapsed": 0,
            "cost": 0.0,
            "estimated": 0,
        }
    )
    total_input = 0
    total_output = 0
    total_cached = 0
    total_usage_elapsed = 0
    total_cost = 0.0
    estimated_cost_records = 0
    max_context = 0
    user_turn_elapsed = 0
    user_turn_count = 0
    undo_count = 0
    inherited_count = 0
    hidden_tail_bytes = 0
    interval_events: list[ToolEvent] = []

    for session_key, records in records_by_session.items():
        global_records = all_records_by_session.get(session_key, {})
        event_records = [
            JsonlRecord(
                position,
                position,
                {
                    **record,
                    "kind": record.get("item_kind"),
                    "call_id": record.get("call_key"),
                },
            )
            for position, record in global_records.items()
            if record.get("kind") == "item"
        ]
        events = pair_tool_events(session_key, event_records)
        prompts = sorted(
            (
                position
                for position, record in records.items()
                if record.get("item_kind") == "user" and not record.get("origin")
            )
        )
        for record in records.values():
            origin = record.get("origin")
            if origin in provenance:
                provenance[origin] += 1
            if record.get("inherited"):
                inherited_count += 1
            if record.get("kind") == "item":
                item_kind = record.get("item_kind")
                if item_kind == "user" and not record.get("origin"):
                    category = str(record.get("prompt_category") or "other")
                    prompt_counts[category] += 1
                    if record.get("correction"):
                        correction_counts[category] += 1
                elif item_kind == "tool_result":
                    hidden_tail_bytes += int(record.get("hidden_tail") or 0)
                elif item_kind == "turn_usage":
                    provider = str(record.get("provider") or "unknown")
                    model = str(record.get("model") or "unknown")
                    metrics = usage_by_model[(provider, model)]
                    metrics["requests"] += 1
                    metrics["input"] += usage_number(record, "input")
                    metrics["output"] += usage_number(record, "output")
                    metrics["cached"] += usage_number(record, "cached")
                    metrics["elapsed"] += usage_number(record, "elapsed_ms")
                    cost = usage_number(record, "cost_total") or usage_number(
                        record, "cost"
                    )
                    metrics["cost"] += float(cost)
                    total_cost += float(cost)
                    if record.get("origin") == "compaction":
                        continue
                    total_input += int(usage_number(record, "input"))
                    total_output += int(usage_number(record, "output"))
                    total_cached += int(usage_number(record, "cached"))
                    total_usage_elapsed += int(usage_number(record, "elapsed_ms"))
                    max_context = max(max_context, int(usage_number(record, "input")))
                    usage = record.get("usage", {})
                    if isinstance(usage, dict) and usage.get("cost_estimated") is True:
                        estimated_cost_records += 1
                        metrics["estimated"] += 1
            elif record.get("kind") == "control":
                control_type = record.get("control_type")
                if control_type == "undo":
                    undo_count += 1
                elif control_type == "user_turn":
                    user_turn_count += 1
                    user_turn_elapsed += int(record.get("elapsed_ms") or 0)

        session_events = [event for event in events if event.event_position in records]
        interval_events.extend(session_events)
        turn_events: dict[int | None, list[ToolEvent]] = defaultdict(list)
        prompt_positions = [
            position
            for position, record in global_records.items()
            if record.get("item_kind") == "user" and not record.get("origin")
        ]
        for event in session_events:
            preceding = [
                position
                for position in prompt_positions
                if position < event.event_position
            ]
            turn_events[max(preceding) if preceding else None].append(event)
            tool_counts[event.tool_name] += 1
            if event.paired:
                tool_paired[event.tool_name] += 1
            else:
                tool_unmatched[event.tool_name] += 1
        for prompt_position, turn in turn_events.items():
            sequence = bounded_workflow_signature(turn)
            if sequence:
                workflows[sequence] += 1
            names = Counter(event.tool_name for event in turn)
            repeated = {name: count for name, count in names.items() if count >= 2}
            for name, count in repeated.items():
                tool_loops[name] += 1
                loop_evidence[f"{name} → {name}"] += count - 1
            if prompt_position in prompts:
                prompt = records[prompt_position]
                if prompt.get("correction") and turn:
                    category = str(prompt.get("prompt_category") or "other")
                    loop_evidence[f"correction:{category}"] += len(turn)

    paired_events = sum(1 for event in interval_events if event.paired)
    unmatched_events = len(interval_events) - paired_events
    sessions_in_interval = len(records_by_session)
    interval_record_count = sum(len(records) for records in records_by_session.values())

    lines = [
        "# Weekly Hammer Agent session review",
        "",
        "## Scope and corpus coverage",
        "",
        f"- Review interval: **{start.isoformat()} through {(end - timedelta(days=1)).isoformat()}** (UTC, end exclusive).",
        f"- Project scope: **{scope_label}**.",
        (
            f"- Corpus coverage: {discovered_files} JSONL files in {discovered_buckets} project buckets discovered; "
            f"{selected_files} files in {len(selected_buckets)} buckets matched the interval and scope."
        ),
        f"- Records reviewed: {interval_record_count} minimized records across {sessions_in_interval} sessions.",
        f"- Tool pairing: {paired_events} call/result pairs and {unmatched_events} unmatched call or result events.",
        "",
        "## Methodology",
        "",
        (
            "All processing is local. The analyzer discovers every project bucket, selects files by modification time, "
            "replays control and conversation records, and applies undo records before analysis. Workflow signatures "
            "use bounded inspect/shell/modify/wait phases rather than raw command sequences. Tool calls and results "
            "are paired by `call_id`, including parallel calls whose results are not adjacent. Per-file byte offsets make "
            "later weekly runs resumable without replaying consumed records. Reports contain counts, categories, and hashed "
            "evidence labels; raw prompts, arguments, output, reasoning, credentials, and full paths are not emitted."
        ),
        "",
        "## Recurring workflows",
        "",
    ]
    recurring_workflows = [
        (signature, count) for signature, count in workflows.most_common() if count >= 2
    ]
    one_off_workflows = sum(1 for count in workflows.values() if count == 1)
    if recurring_workflows:
        lines.append(
            "Workflow signatures are bounded inspect/shell/modify/wait phases within one live typed user turn. "
            f"Signatures seen once are grouped as {one_off_workflows} one-off path(s)."
        )
        lines.append("")
        for index, (signature, count) in enumerate(recurring_workflows, start=1):
            anchor = f"w{index}"
            label = f"W{index} — `{signature}`"
            lines.append(evidence_line(anchor, label, f"{count} turn(s)."))
            lines.append("")
    else:
        lines.extend(
            ["No recurring tool workflow had enough evidence in this interval.", ""]
        )

    lines.extend(["## Prompt families and corrections", ""])
    if prompt_counts:
        lines.append(
            "Prompt families are coarse keyword categories; no prompt text is retained in the report or state."
        )
        lines.append("")
        for index, (category, count) in enumerate(prompt_counts.most_common(), start=1):
            corrections = correction_counts[category]
            anchor = f"q{index}"
            label = f"Q{index} — {category}"
            lines.append(
                evidence_line(
                    anchor,
                    label,
                    f"{count} prompt(s), {corrections} correction-like prompt(s).",
                )
            )
            lines.append("")
    else:
        lines.extend(["No typed prompts were recorded in this interval.", ""])

    lines.extend(["## Tool use and repeated loops", ""])
    if tool_counts:
        lines.append(
            "A repeated loop is the same tool used at least twice in one live typed user turn."
        )
        lines.append("")
        for index, (tool_name, count) in enumerate(tool_counts.most_common(), start=1):
            anchor = f"t{index}"
            label = f"T{index} — `{tool_name}`"
            paired = tool_paired[tool_name]
            unmatched = tool_unmatched[tool_name]
            loops = tool_loops[tool_name]
            lines.append(
                evidence_line(
                    anchor,
                    label,
                    f"{count} event(s), {paired} paired, {unmatched} unmatched, {loops} repeated-tool turn(s).",
                )
            )
            lines.append("")
        if loop_evidence:
            for index, (signature, count) in enumerate(
                loop_evidence.most_common(), start=1
            ):
                anchor = f"l{index}"
                label = f"L{index} — `{signature}`"
                detail = (
                    "tool event(s) after correction-like prompt(s)."
                    if signature.startswith("correction:")
                    else "repeated event(s)."
                )
                lines.append(evidence_line(anchor, label, f"{count} {detail}"))
                lines.append("")
    else:
        lines.extend(["No tool events were recorded in this interval.", ""])

    lines.extend(["## Context pressure, compaction, and undo", ""])
    lines.append(
        f"- Maximum recorded non-compaction input context: {format_number(max_context)} tokens."
    )
    lines.append(
        f"- Aggregate input tokens: {format_number(total_input)}; output tokens: {format_number(total_output)}; cached tokens: {format_number(total_cached)}."
    )
    lines.append(
        f"- Compaction requests: {provenance['compaction']}; compact seeds: {provenance['compact_seed']}; undo records: {undo_count}."
    )
    lines.append(
        f"- Hidden tool-output tails: {format_number(hidden_tail_bytes)} bytes; content was not inspected or reported."
    )
    lines.append(f"- Inherited fork records: {inherited_count}.")
    lines.append("")

    lines.extend(["## Interruptions, refusals, and record provenance", ""])
    lines.append("| Evidence | Origin | Live records |")
    lines.append("| --- | --- | ---: |")
    for index, origin in enumerate(sorted(KNOWN_ORIGINS), start=1):
        lines.append(f"| X{index} | `{origin}` | {provenance[origin]:,} |")
    lines.append("")

    lines.extend(["## Latency, tokens, and estimated cost", ""])
    lines.append(
        f"- Completed user turns: {user_turn_count:,}; recorded elapsed time: {format_duration(user_turn_elapsed)}."
    )
    lines.append(
        f"- Provider request elapsed time: {format_duration(total_usage_elapsed)}."
    )
    if total_cost or estimated_cost_records:
        lines.append(
            f"- Estimated recorded cost: ${total_cost:.4f} ({estimated_cost_records:,} provider response(s) marked estimated)."
        )
    else:
        lines.append("- Estimated cost: not recorded in the selected session records.")
    lines.append("")

    lines.extend(["## Model and provider comparison", ""])
    if usage_by_model:
        lines.append(
            "| Evidence | Provider | Model | Requests | Input tokens | Output tokens | Elapsed | Cost |"
        )
        lines.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |")
        for index, ((provider, model), metrics) in enumerate(
            sorted(
                usage_by_model.items(), key=lambda item: (-item[1]["requests"], item[0])
            ),
            start=1,
        ):
            lines.append(
                f"| M{index} | `{provider}` | `{model}` | {metrics['requests']:,} | "
                f"{metrics['input']:,} | {metrics['output']:,} | "
                f"{format_duration(int(metrics['elapsed']))} | ${metrics['cost']:.4f} |"
            )
        lines.append("")
    else:
        lines.extend(
            ["No provider usage records were available for model comparison.", ""]
        )

    lines.extend(["## Prioritized recommendations", ""])
    recommendations: list[str] = []
    if recurring_workflows:
        signature, count = recurring_workflows[0]
        workflow_index = 1
        recommendations.append(
            f"1. **Workflow:** standardize the highest-frequency `{signature}` path "
            f"([W{workflow_index}](#w{workflow_index}), {count} turns)."
        )
    else:
        recommendations.append(
            "1. **Workflow:** collect more typed turns before standardizing a workflow path."
        )
    if prompt_counts:
        category, count = prompt_counts.most_common(1)[0]
        corrections = correction_counts[category]
        prompt_index = list(prompt_counts.most_common()).index((category, count)) + 1
        recommendations.append(
            f"2. **Prompt:** refine the `{category}` task prompt and add explicit acceptance criteria "
            f"([Q{prompt_index}](#q{prompt_index}), {count} prompts; {corrections} correction-like)."
        )
    else:
        recommendations.append(
            "2. **Prompt:** collect more prompt evidence before changing prompt templates."
        )
    if tool_counts:
        tool_name, count = tool_counts.most_common(1)[0]
        tool_index = list(tool_counts.most_common()).index((tool_name, count)) + 1
        loop_count = tool_loops[tool_name]
        recommendations.append(
            f"3. **Tool:** review the `{tool_name}` call path and its {loop_count} repeated-tool turn(s) "
            f"([T{tool_index}](#t{tool_index}), {count} events)."
        )
    else:
        recommendations.append(
            "3. **Tool:** collect a larger tool-event sample before changing tool behavior."
        )
    if usage_by_model:
        ranked_models = sorted(
            usage_by_model.items(), key=lambda item: (-item[1]["requests"], item[0])
        )
        (provider, model), _ = ranked_models[0]
        model_index = 1
        if len(ranked_models) == 1:
            recommendations.append(
                f"4. **Model/provider:** collect comparative provider/model evidence before changing the default; "
                f"only `{provider}` / `{model}` was recorded ([M{model_index}](#m{model_index}))."
            )
        else:
            recommendations.append(
                f"4. **Model/provider:** benchmark the most-used `{provider}` / `{model}` path against "
                f"the alternatives before changing the default ([M{model_index}](#m{model_index}))."
            )
    else:
        recommendations.append(
            "4. **Model/provider:** collect usage records before changing model defaults."
        )
    if provenance["compaction"] or provenance["compact_seed"]:
        recommendations.append(
            f"5. **Context:** reduce compaction pressure by splitting long tasks or preserving a shorter checkpoint "
            f"({provenance['compaction']} compaction request(s), {provenance['compact_seed']} seed(s))."
        )
    if unmatched_events:
        recommendations.append(
            f"6. **Recovery:** investigate {unmatched_events} unmatched tool event(s) and interrupted/skipped runs."
        )
    lines.extend(recommendations)
    lines.append("")

    lines.extend(["## Limitations", ""])
    lines.append(
        "- JSONL records do not carry per-record timestamps. The first run attributes a modified file's unconsumed "
        "baseline to that file's modification week; later runs consume only appended bytes."
    )
    lines.append(
        "- Session files omit transport retries, individual tool durations, authoritative interactive outcomes, "
        "system prompts, and uncapped raw tool output."
    )
    lines.append(
        "- Workflow and correction labels are deterministic heuristics, not an evaluation of task correctness."
    )
    lines.append("")
    return "\n".join(lines)


def run_review(
    session_root: Path,
    state_path: Path,
    output_path: Path,
    start: date,
    end: date,
    projects: list[str] | None = None,
) -> ReviewResult:
    if not session_root.is_dir():
        raise ValueError(f"session root does not exist: {session_root}")
    state = load_state(state_path)
    files = sorted(session_root.rglob("*.jsonl"))
    buckets = {
        path.parent.relative_to(session_root).parts[0]
        for path in files
        if path.parent != session_root
    }
    start_timestamp = datetime.combine(start, time.min, timezone.utc).timestamp()
    end_timestamp = datetime.combine(end, time.min, timezone.utc).timestamp()
    selected_buckets: set[str] = set()
    selected_files = 0
    new_records = 0
    interval_key = start.isoformat()
    interval_entries = state.setdefault("intervals", {}).setdefault(interval_key, [])
    interval_entry_keys = {
        (entry[0], entry[1])
        for entry in interval_entries
        if isinstance(entry, list) and len(entry) == 2
    }

    for path in files:
        relative = path.relative_to(session_root)
        bucket = relative.parts[0] if relative.parts else "."
        try:
            file_stat = path.stat()
        except OSError:
            continue
        if not (start_timestamp <= file_stat.st_mtime < end_timestamp):
            continue
        header = read_header(path)
        cwd = str(header.get("cwd") or "")
        if not project_matches(projects or [], cwd, bucket):
            continue
        selected_files += 1
        selected_buckets.add(bucket)
        parsed = parse_jsonl(path, bucket)
        session_key = session_key_for(path, parsed.header)
        state_key = file_state_key(path)
        prior = state.get("files", {}).get(state_key, {})
        prior_offset = int(prior.get("offset") or 0)
        identity = [file_stat.st_dev, file_stat.st_ino]
        if prior.get("identity") != identity or parsed.valid_end < prior_offset:
            if prior.get("session_key"):
                remove_session_records(state, str(prior["session_key"]))
            prior_offset = 0
        session_state = state.setdefault("sessions", {}).setdefault(
            session_key,
            {"header": {}, "records": {}},
        )
        project_label = safe_project_label(cwd, bucket)
        session_state["header"] = {
            "label": sha256_text(session_key, 8),
            "project": project_label,
            "bucket": sha256_text(bucket, 8),
            "provider": parsed.header.get("provider"),
            "model": parsed.header.get("model"),
            "effort": parsed.header.get("effort"),
            "preset": parsed.header.get("preset"),
            "task_id": parsed.header.get("task_id"),
        }

        stored_records = session_state.setdefault("records", {})
        for record in parsed.records:
            if record.position < prior_offset:
                continue
            stored_records[str(record.position)] = sanitized_record(record)
            entry_key = (session_key, record.position)
            if entry_key not in interval_entry_keys:
                interval_entries.append(state_entry(session_key, record.position))
                interval_entry_keys.add(entry_key)
                new_records += 1

        for position, stored in list(stored_records.items()):
            if stored.get("kind") != "item":
                continue
            if int(position) not in parsed.live_positions:
                stored_records.pop(position, None)

        state["files"][state_key] = {
            "offset": parsed.valid_end,
            "identity": identity,
            "session_key": session_key,
            "mtime_ns": file_stat.st_mtime_ns,
        }

    scope_label = "all project buckets"
    if projects:
        scope_label = ", ".join(
            f"`{safe_scope_label(project)}`" for project in projects
        )
    report = generate_report(
        state,
        interval_key,
        start,
        end,
        selected_files,
        len(files),
        len(buckets),
        selected_buckets,
        scope_label,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    existing = output_path.read_text(encoding="utf-8") if output_path.exists() else None
    if existing != report:
        temporary = output_path.with_name(f".{output_path.name}.tmp")
        temporary.write_text(report, encoding="utf-8")
        os.chmod(temporary, stat.S_IRUSR | stat.S_IWUSR)
        temporary.replace(output_path)
    os.chmod(output_path, stat.S_IRUSR | stat.S_IWUSR)
    save_state(state_path, state)
    return ReviewResult(report, output_path, state_path, selected_files, new_records)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a weekly, privacy-conscious review of Hammer Agent session JSONL files."
    )
    parser.add_argument(
        "--week",
        help="Any date in the week (YYYY-MM-DD); defaults to the last complete UTC week.",
    )
    parser.add_argument(
        "--session-root",
        type=Path,
        default=default_session_root(),
        help="Hammer Agent session root (default: %(default)s).",
    )
    parser.add_argument(
        "--state-file",
        type=Path,
        help="Offset and minimized-evidence state path.",
    )
    parser.add_argument("--output", type=Path, help="Markdown report path.")
    parser.add_argument(
        "--project",
        action="append",
        default=[],
        help="Limit the scope to a cwd, bucket name, or project basename; repeatable.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        start, end = week_bounds(args.week)
        state_path = args.state_file
        if state_path is None:
            state_home = os.environ.get("XDG_STATE_HOME")
            base = Path(state_home) if state_home else Path.home() / ".local" / "state"
            state_path = base / "hammer-agent" / "reviews" / "weekly-review-state.json"
        output_path = args.output
        if output_path is None:
            output_path = state_path.parent / f"weekly-{start.isoformat()}.md"
        result = run_review(
            args.session_root,
            state_path,
            output_path,
            start,
            end,
            args.project,
        )
    except (OSError, TypeError, ValueError) as exc:
        print(f"weekly session review failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"weekly review written: {result.output_path} "
        f"({result.selected_files} file(s), {result.new_records} new record(s))"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
