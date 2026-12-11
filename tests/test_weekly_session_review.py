"""Tests for the weekly Hammer Agent session review analyzer."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "weekly_session_review.py"
SPEC = importlib.util.spec_from_file_location("weekly_session_review", SCRIPT)
assert SPEC and SPEC.loader
REVIEW = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = REVIEW
SPEC.loader.exec_module(REVIEW)


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


def set_mtime(path, day):
    timestamp = datetime.combine(day, datetime.min.time(), timezone.utc).timestamp()
    os.utime(path, (timestamp, timestamp))


class WeeklySessionReviewTest(unittest.TestCase):
    def test_jsonl_parsing_skips_bad_lines_and_unknown_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "session.jsonl"
            path.write_text(
                '{"type":"session","id":"s1","cwd":"/project"}\n'
                "not-json\n"
                '{"kind":"future_kind","value":1}\n'
                '{"kind":"user","text":"hello"}\n',
                encoding="utf-8",
            )

            parsed = REVIEW.parse_jsonl(path, "bucket")

            self.assertEqual(1, parsed.malformed_lines)
            self.assertEqual(1, parsed.unknown_records)
            self.assertEqual("s1", parsed.header["id"])
            self.assertEqual(3, len(parsed.records))

    def test_undo_retires_the_abandoned_prompt_branch(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "session.jsonl"
            write_jsonl(
                path,
                [
                    {"type": "session", "id": "s1"},
                    {"kind": "turn_boundary"},
                    {"kind": "user", "text": "keep"},
                    {"kind": "tool_call", "call_id": "c1", "tool_name": "read"},
                    {"kind": "tool_result", "call_id": "c1", "output": "ok"},
                    {"kind": "turn_boundary"},
                    {"kind": "user", "text": "abandon"},
                    {"kind": "assistant", "text": "draft"},
                    {"type": "undo", "keep_user_turns": 1},
                ],
            )

            parsed = REVIEW.parse_jsonl(path, "bucket")
            live_kinds = [
                record.kind
                for record in parsed.records
                if record.position in parsed.live_positions
            ]

            self.assertEqual(
                ["turn_boundary", "user", "tool_call", "tool_result"], live_kinds
            )
            self.assertEqual(3, len(parsed.retired_positions))

    def test_tool_calls_and_results_pair_by_call_id_not_adjacency(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "session.jsonl"
            write_jsonl(
                path,
                [
                    {"type": "session", "id": "s1"},
                    {"kind": "tool_call", "call_id": "c1", "tool_name": "read"},
                    {"kind": "tool_call", "call_id": "c2", "tool_name": "bash"},
                    {"kind": "tool_result", "call_id": "c2", "output": "two"},
                    {"kind": "tool_result", "call_id": "c1", "output": "one"},
                ],
            )

            parsed = REVIEW.parse_jsonl(path, "bucket")
            events = REVIEW.pair_tool_events("session", parsed.records)

            self.assertEqual(2, len(events))
            self.assertTrue(all(event.paired for event in events))
            self.assertEqual({"read", "bash"}, {event.tool_name for event in events})

    def test_week_bounds_normalizes_to_monday_and_defaults_to_last_week(self):
        start, end = REVIEW.week_bounds("2026-12-09")
        self.assertEqual(date(2026, 12, 7), start)
        self.assertEqual(date(2026, 12, 14), end)

        start, end = REVIEW.week_bounds(
            None, now=datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
        )
        self.assertEqual(date(2026, 11, 30), start)
        self.assertEqual(date(2026, 12, 7), end)

    def test_review_covers_buckets_generates_report_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sessions"
            state = Path(temporary) / "state.json"
            output = Path(temporary) / "report.md"
            for bucket, session_id in (("project-a", "s1"), ("project-b", "s2")):
                path = root / bucket / f"{session_id}.jsonl"
                write_jsonl(
                    path,
                    [
                        {
                            "type": "session",
                            "id": session_id,
                            "cwd": f"/private/{bucket}",
                            "provider": "provider",
                            "model": "model",
                        },
                        {"kind": "turn_boundary"},
                        {"kind": "user", "text": "fix the failing test"},
                        {"kind": "tool_call", "call_id": "c1", "tool_name": "read"},
                        {
                            "kind": "tool_result",
                            "call_id": "c1",
                            "output": "secret output",
                            "origin": "summarized",
                        },
                        {"kind": "tool_call", "call_id": "c2", "tool_name": "bash"},
                        {"kind": "tool_result", "call_id": "c2", "output": "passed"},
                        {
                            "kind": "turn_usage",
                            "provider": "provider",
                            "model": "model",
                            "usage": {
                                "input": 1000,
                                "output": 100,
                                "elapsed_ms": 2500,
                                "cost_total": 0.01,
                                "cost_estimated": True,
                                "response_id": "private-response-id",
                            },
                        },
                        {"type": "user_turn", "elapsed_ms": 3000},
                    ],
                )
                set_mtime(path, date(2026, 12, 8))

            first = REVIEW.run_review(
                root,
                state,
                output,
                date(2026, 12, 7),
                date(2026, 12, 14),
            )
            first_bytes = output.read_bytes()
            second = REVIEW.run_review(
                root,
                state,
                output,
                date(2026, 12, 7),
                date(2026, 12, 14),
            )

            report = first_bytes.decode()
            self.assertGreater(first.new_records, 0)
            self.assertEqual(0, second.new_records)
            self.assertEqual(first_bytes, output.read_bytes())
            self.assertIn("2026-12-07 through 2026-12-13", report)
            self.assertIn("2 JSONL files in 2 project buckets", report)
            self.assertIn("inspect → shell", report)
            self.assertIn("2 turn(s)", report)
            self.assertIn("`summarized`", report)
            self.assertIn("Prioritized recommendations", report)
            self.assertNotIn("secret output", report)
            self.assertNotIn("/private/project-a", report)
            self.assertNotIn("failing test", report)
            state_text = state.read_text(encoding="utf-8")
            self.assertNotIn("secret output", state_text)
            self.assertNotIn("private-response-id", state_text)
            self.assertNotIn(str(root), state_text)
            self.assertEqual(0o600, state.stat().st_mode & 0o777)
            self.assertEqual(0o600, output.stat().st_mode & 0o777)
            self.assertTrue(
                all(
                    int(entry.get("offset", 0)) > 0
                    for entry in json.loads(state_text)["files"].values()
                )
            )

    def test_project_scope_selects_only_the_exact_bucket(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sessions"
            for bucket in ("project-a", "project-a-extra"):
                path = root / bucket / "session.jsonl"
                write_jsonl(
                    path,
                    [
                        {"type": "session", "id": bucket, "cwd": f"/private/{bucket}"},
                        {"kind": "user", "text": bucket},
                    ],
                )
                set_mtime(path, date(2026, 12, 8))

            result = REVIEW.run_review(
                root,
                Path(temporary) / "state.json",
                Path(temporary) / "report.md",
                date(2026, 12, 7),
                date(2026, 12, 14),
                ["project-a"],
            )

            report = (Path(temporary) / "report.md").read_text(encoding="utf-8")
            self.assertEqual(1, result.selected_files)
            self.assertIn("1 files in 1 buckets matched", report)
            self.assertNotIn("project-a-extra", report)

    def test_version_one_state_migrates_without_losing_offsets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sessions"
            path = root / "project" / "session.jsonl"
            write_jsonl(
                path,
                [
                    {"type": "session", "id": "s1", "cwd": "/private/project"},
                    {"kind": "user", "text": "first"},
                ],
            )
            set_mtime(path, date(2026, 12, 8))
            state = Path(temporary) / "state.json"
            state.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "files": {
                            str(path.resolve()): {
                                "offset": path.stat().st_size,
                                "identity": [path.stat().st_dev, path.stat().st_ino],
                                "session_key": "legacy",
                                "mtime_ns": path.stat().st_mtime_ns,
                            }
                        },
                        "sessions": {},
                        "intervals": {},
                    }
                ),
                encoding="utf-8",
            )

            result = REVIEW.run_review(
                root,
                state,
                Path(temporary) / "report.md",
                date(2026, 12, 7),
                date(2026, 12, 14),
            )

            migrated = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(2, migrated["version"])
            self.assertEqual(0, result.new_records)
            self.assertNotIn(str(root), state.read_text(encoding="utf-8"))

    def test_partial_final_line_is_skipped_without_losing_prior_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sessions"
            path = root / "project" / "partial.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text(
                '{"type":"session","id":"s1","cwd":"/project"}\n'
                '{"kind":"user","text":"complete"}\n'
                '{"kind":"assistant","text":"partial',
                encoding="utf-8",
            )
            set_mtime(path, date(2026, 12, 8))

            parsed = REVIEW.parse_jsonl(path, "project")

            self.assertEqual(1, parsed.malformed_lines)
            self.assertEqual(2, len(parsed.records))
            self.assertEqual(parsed.records[-1].end, parsed.valid_end)

    def test_report_preserves_every_supported_origin(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sessions"
            path = root / "project" / "origins.jsonl"
            write_jsonl(
                path,
                [
                    {"type": "session", "id": "origins", "cwd": "/project"},
                    {"kind": "user", "text": "seed", "origin": "compact_seed"},
                    {
                        "kind": "assistant",
                        "text": "continued",
                        "origin": "continuation",
                    },
                    {"kind": "assistant", "text": "stopped", "origin": "interrupted"},
                    {"kind": "user", "text": "note", "origin": "task_note"},
                    {
                        "kind": "turn_usage",
                        "origin": "compaction",
                        "provider": "provider",
                        "model": "model",
                        "usage": {"input": 10, "output": 1},
                    },
                    {"kind": "tool_call", "call_id": "c1", "tool_name": "read"},
                    {
                        "kind": "tool_result",
                        "call_id": "c1",
                        "output": "summary",
                        "origin": "summarized",
                    },
                    {"kind": "tool_call", "call_id": "c2", "tool_name": "read"},
                    {
                        "kind": "tool_result",
                        "call_id": "c2",
                        "output": "skipped",
                        "origin": "skipped",
                    },
                    {"kind": "tool_call", "call_id": "c3", "tool_name": "read"},
                    {
                        "kind": "tool_result",
                        "call_id": "c3",
                        "output": "refused",
                        "origin": "refused",
                    },
                ],
            )
            set_mtime(path, date(2026, 12, 8))

            output = Path(temporary) / "report.md"
            REVIEW.run_review(
                root,
                Path(temporary) / "state.json",
                output,
                date(2026, 12, 7),
                date(2026, 12, 14),
            )
            report = output.read_text(encoding="utf-8")

            for origin in REVIEW.KNOWN_ORIGINS:
                self.assertRegex(report, rf"\| [^|]+ \| `{origin}` \| 1 \|")

    def test_resumed_file_across_days_is_selected_without_double_counting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "sessions"
            state = Path(temporary) / "state.json"
            path = root / "project" / "resumed.jsonl"
            initial = [
                {"type": "session", "id": "resumed", "cwd": "/project"},
                {"kind": "turn_boundary"},
                {"kind": "user", "text": "first"},
                {"kind": "tool_call", "call_id": "c1", "tool_name": "read"},
                {"kind": "tool_result", "call_id": "c1", "output": "one"},
            ]
            write_jsonl(path, initial)
            set_mtime(path, date(2026, 12, 8))

            first = REVIEW.run_review(
                root,
                state,
                Path(temporary) / "week-1.md",
                date(2026, 12, 7),
                date(2026, 12, 14),
            )
            self.assertEqual(len(initial), first.new_records)

            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"kind": "user", "text": "second"}) + "\n")
                handle.write(
                    json.dumps(
                        {
                            "kind": "tool_call",
                            "call_id": "c2",
                            "tool_name": "bash",
                        }
                    )
                    + "\n"
                )
                handle.write(
                    json.dumps(
                        {"kind": "tool_result", "call_id": "c2", "output": "two"}
                    )
                    + "\n"
                )
            set_mtime(path, date(2026, 12, 15))

            second = REVIEW.run_review(
                root,
                state,
                Path(temporary) / "week-2.md",
                date(2026, 12, 14),
                date(2026, 12, 21),
            )
            week_two = (Path(temporary) / "week-2.md").read_text(encoding="utf-8")

            self.assertEqual(3, second.new_records)
            self.assertIn("bash", week_two)
            self.assertNotIn("`read`", week_two)
            self.assertIn("`read`", (Path(temporary) / "week-1.md").read_text())


if __name__ == "__main__":
    unittest.main()
