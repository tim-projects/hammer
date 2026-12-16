#!/usr/bin/env python3
"""Migrate legacy Hammer task records without touching Git state."""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime as dt
import fcntl
import hashlib
import json
import os
import stat
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

SCRIPT_VERSION = "1.0.0"
BOARD_STATE_DIRS = (
    "backlog",
    "ready",
    "progressing",
    "testing",
    "review",
    "staging",
    "pr",
    "provisioning",
    "done",
    "archived",
    "rejected",
    "blocked",
)
# A board must expose its stable core state directories. Additional known
# state directories are scanned when present; empty Git-tracked dirs may not
# exist on a particular board.
REQUIRED_BOARD_STATE_DIRS = (
    "backlog",
    "ready",
    "progressing",
    "done",
    "archived",
    "rejected",
)
KNOWN_TYPES = frozenset(
    {"task", "code", "issue", "docs", "epic", "test", "cyber", "goal"}
)
WORKFLOW_OWNERS = {
    "task-workflow": "task",
    "code-workflow": "code",
    "generic-task-workflow": "task",
    "code-delivery-workflow": "code",
    "issue-resolution-workflow": "issue",
    "documentation-workflow": "docs",
    "epic-delivery-workflow": "epic",
    "test-delivery-workflow": "test",
    "cybersecurity-assessment-workflow": "cyber",
    "goal-achievement-workflow": "goal",
}
LEGACY_ORIGIN_TASK = {"Type": "task", "Workflow": "generic-task-workflow"}
LEGACY_ORIGIN_CODE = {"Type": "code", "Workflow": "code-delivery-workflow"}
APPLY_CONFIRMATION = "MIGRATE-LEGACY-TASKS"


class MigrationError(RuntimeError):
    """Raised when a migration cannot safely continue."""


@dataclasses.dataclass
class Record:
    state: str
    folder: str
    path: Path
    metadata_path: Path
    raw: bytes | None
    metadata: dict[str, Any] | None
    before_hash: str | None
    after_hash: str | None = None
    record_id: int | None = None
    disposition: str = ""
    classification: str = "malformed"
    reason: str | None = None
    action: str | None = None
    delta: dict[str, Any] | None = None

    @property
    def relative_path(self) -> str:
        return self.path.relative_to(self.path.parents[1]).as_posix()

    @property
    def relative_metadata_path(self) -> str:
        return self.metadata_path.relative_to(self.path.parents[1]).as_posix()


@dataclasses.dataclass
class Plan:
    board: Path
    records: list[Record]

    @property
    def candidates(self) -> list[Record]:
        return [record for record in self.records if record.disposition == "candidate"]

    @property
    def untouched(self) -> list[Record]:
        return [record for record in self.records if record.disposition == "untouched"]

    @property
    def rejected(self) -> list[Record]:
        return [record for record in self.records if record.disposition == "rejected"]

    def rows(self, disposition: str) -> list[dict[str, Any]]:
        selected = {
            "candidate": self.candidates,
            "untouched": self.untouched,
            "rejected": self.rejected,
        }[disposition]
        return [record_row(record) for record in sorted(selected, key=record_sort_key)]


def record_sort_key(record: Record) -> tuple[str, int]:
    return (record.relative_path, record.record_id or 0)


def record_row(record: Record) -> dict[str, Any]:
    row: dict[str, Any] = {
        "path": record.relative_path,
        "metadata_path": record.relative_metadata_path,
        "id": record.record_id,
        "disposition": record.disposition,
        "classification": record.classification,
        "before_sha256": record.before_hash,
    }
    if record.disposition == "candidate":
        row["after_sha256"] = record.after_hash
        row["delta"] = record.delta
    elif record.disposition == "untouched":
        row["after_sha256"] = record.before_hash
    else:
        row["reason"] = record.reason
        row["required_operator_action"] = record.action
    return row


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, indent=2, ensure_ascii=False).encode("utf-8")


def validate_board(board: Path) -> None:
    if not board.is_dir():
        raise MigrationError(f"board path is not a directory: {board}")
    missing = [
        name for name in REQUIRED_BOARD_STATE_DIRS if not (board / name).is_dir()
    ]
    if missing:
        raise MigrationError(
            "board is missing expected state directories: " + ", ".join(missing)
        )
    linked_states = [name for name in BOARD_STATE_DIRS if (board / name).is_symlink()]
    if linked_states:
        raise MigrationError(
            "board state directories must not be symlinks: " + ", ".join(linked_states)
        )


def read_record(state: str, path: Path) -> Record:
    metadata_path = path / "meta.json"
    raw: bytes | None = None
    metadata: dict[str, Any] | None = None
    before_hash: str | None = None
    reason: str | None = None
    try:
        raw = metadata_path.read_bytes()
        before_hash = sha256_bytes(raw)
        decoded = json.loads(raw.decode("utf-8"))
        if not isinstance(decoded, dict):
            raise TypeError("metadata root is not an object")
        metadata = decoded
    except (
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
    ) as error:
        reason = f"malformed metadata: {error}"
    record = Record(
        state=state,
        folder=path.name,
        path=path,
        metadata_path=metadata_path,
        raw=raw,
        metadata=metadata,
        before_hash=before_hash,
        reason=reason,
    )
    if metadata is not None:
        raw_id = metadata.get("Id")
        if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id > 0:
            record.record_id = raw_id
    return record


def discover_records(board: Path) -> list[Record]:
    records: list[Record] = []
    for state in BOARD_STATE_DIRS:
        state_path = board / state
        if not state_path.is_dir():
            continue
        for path in sorted(state_path.iterdir(), key=lambda item: item.name):
            if path.name == ".gitkeep":
                continue
            if path.is_symlink():
                record = Record(
                    state=state,
                    folder=path.name,
                    path=path,
                    metadata_path=path / "meta.json",
                    raw=None,
                    metadata=None,
                    before_hash=None,
                )
                reject(
                    record,
                    "symlink_record",
                    "record path is a symlink",
                    "Replace the symlink with a real record directory, then rerun.",
                )
                records.append(record)
                continue
            if not path.is_dir():
                continue
            if state == "review" and path.name.isdigit():
                continue
            records.append(read_record(state, path))
    return records


def marker_kind(marker: Any) -> str | None:
    if marker == LEGACY_ORIGIN_TASK:
        return "task"
    if marker == LEGACY_ORIGIN_CODE:
        return "code"
    return None


def transformed_metadata(record: Record) -> dict[str, Any]:
    metadata = dict(record.metadata or {})
    if record.classification == "legacy_task_candidate":
        metadata["Ty"] = "code"
        metadata["Wf"] = "code-workflow"
        metadata["Wv"] = 1
        metadata["LegacyOrigin"] = LEGACY_ORIGIN_TASK
    elif record.classification == "obsolete_code_workflow_candidate":
        metadata["Wf"] = "code-workflow"
        metadata["Wv"] = 1
        metadata["LegacyOrigin"] = LEGACY_ORIGIN_CODE
    else:
        raise MigrationError(
            f"unsupported candidate classification: {record.classification}"
        )
    return metadata


def reject(record: Record, classification: str, reason: str, action: str) -> None:
    record.disposition = "rejected"
    record.classification = classification
    record.reason = reason
    record.action = action


def is_version_one(version: Any) -> bool:
    return isinstance(version, int) and not isinstance(version, bool) and version == 1


def classify_record(record: Record) -> None:
    if record.disposition == "rejected":
        return
    metadata = record.metadata
    if metadata is None:
        reject(
            record,
            "malformed",
            record.reason or "metadata is unreadable",
            "Repair meta.json and run the migration again.",
        )
        return
    if record.record_id is None:
        reject(
            record,
            "missing_id",
            "metadata.Id is missing or invalid",
            "Restore one positive numeric metadata.Id, then run the migration again.",
        )
        return

    marker_present = "LegacyOrigin" in metadata
    if marker_present:
        kind = marker_kind(metadata.get("LegacyOrigin"))
        if kind is None:
            reject(
                record,
                "invalid_legacy_origin",
                "LegacyOrigin is not one of the exact approved markers",
                "Remove or correct the marker, then run the migration again.",
            )
            return
        final_code = (
            metadata.get("Ty") == "code"
            and metadata.get("Wf") == "code-workflow"
            and is_version_one(metadata.get("Wv"))
        )
        if not final_code:
            reject(
                record,
                "legacy_origin_mismatch",
                "LegacyOrigin is present on a record without final code metadata",
                "Use the exact marker only with Ty=code, Wf=code-workflow, Wv=1.",
            )
            return
        record.disposition = "untouched"
        record.classification = f"migrated_{kind}_origin"
        return

    task_type = metadata.get("Ty")
    if task_type is None:
        reject(
            record,
            "missing_type",
            "metadata.Ty is absent",
            "Set the record type explicitly; folder names are not migration inputs.",
        )
        return
    if not isinstance(task_type, str) or task_type not in KNOWN_TYPES:
        reject(
            record,
            "unsupported_type",
            f"metadata.Ty has unsupported value {task_type!r}",
            "Use one approved public task type.",
        )
        return

    workflow = metadata.get("Wf")
    version = metadata.get("Wv")
    if task_type in {"task", "code"}:
        if workflow is None and version is None:
            if task_type == "task":
                record.disposition = "candidate"
                record.classification = "legacy_task_candidate"
            else:
                reject(
                    record,
                    "partial",
                    "code workflow identity and version are both absent",
                    "Set Wf and Wv explicitly; do not infer a code workflow.",
                )
            return
        if workflow is None or version is None:
            reject(
                record,
                "partial",
                "workflow identity and version must both be present",
                "Set both Wf and Wv to an approved matching pair.",
            )
            return
        if not isinstance(workflow, str) or workflow not in WORKFLOW_OWNERS:
            reject(
                record,
                "unknown_identity",
                f"unknown workflow identity {workflow!r}",
                "Use an approved workflow identity.",
            )
            return
        if WORKFLOW_OWNERS[workflow] != task_type:
            reject(
                record,
                "type_workflow_mismatch",
                f"workflow {workflow} does not own type {task_type}",
                "Use a workflow identity owned by the record type.",
            )
            return
        if task_type == "task":
            if workflow == "generic-task-workflow":
                if not is_version_one(version):
                    reject(
                        record,
                        "mismatched_version",
                        "generic-task-workflow requires Wv=1",
                        "Set the obsolete task workflow version to 1, then migrate.",
                    )
                    return
                record.disposition = "candidate"
                record.classification = "legacy_task_candidate"
                return
            if workflow == "task-workflow":
                if not is_version_one(version):
                    reject(
                        record,
                        "unknown_version",
                        "task-workflow requires Wv=1",
                        "Set Wv=1, then run the migration again.",
                    )
                    return
                record.disposition = "untouched"
                record.classification = "new_task"
                return
            reject(
                record,
                "unknown_identity",
                f"unsupported task workflow identity {workflow!r}",
                "Use task-workflow or generic-task-workflow at version 1.",
            )
            return

        if workflow == "code-delivery-workflow":
            if not is_version_one(version):
                reject(
                    record,
                    "mismatched_version",
                    "code-delivery-workflow requires Wv=1",
                    "Set the obsolete code workflow version to 1, then migrate.",
                )
                return
            record.disposition = "candidate"
            record.classification = "obsolete_code_workflow_candidate"
            return
        if workflow == "code-workflow":
            if not is_version_one(version):
                reject(
                    record,
                    "unknown_version",
                    "code-workflow requires Wv=1",
                    "Set Wv=1, then run the migration again.",
                )
                return
            record.disposition = "untouched"
            record.classification = "final_code"
            return
        reject(
            record,
            "unknown_identity",
            f"unsupported code workflow identity {workflow!r}",
            "Use code-workflow or code-delivery-workflow at version 1.",
        )
        return

    record.disposition = "untouched"
    record.classification = "other_type"


def build_plan(board: Path) -> Plan:
    validate_board(board)
    records = discover_records(board)
    for record in records:
        classify_record(record)

    ids: dict[int, list[Record]] = {}
    for record in records:
        if record.record_id is not None:
            ids.setdefault(record.record_id, []).append(record)
    for duplicates in ids.values():
        if len(duplicates) > 1:
            for record in duplicates:
                reject(
                    record,
                    "duplicate_id",
                    f"metadata.Id {record.record_id} occurs in multiple records",
                    "Make every record ID unique, then run the migration again.",
                )

    for record in records:
        if record.disposition != "candidate":
            continue
        transformed = transformed_metadata(record)
        record.after_hash = sha256_bytes(json_bytes(transformed))
        record.delta = {
            key: {"before": record.metadata.get(key), "after": transformed[key]}
            for key in ("Ty", "Wf", "Wv", "LegacyOrigin")
            if record.metadata.get(key) != transformed[key]
        }
    return Plan(board=board, records=records)


def plan_document(plan: Plan, mode: str) -> dict[str, Any]:
    verified = mode == "apply"
    return {
        "script_version": SCRIPT_VERSION,
        "board": str(plan.board.resolve()),
        "mode": mode,
        "counts": {
            "candidate": len(plan.candidates),
            "untouched": len(plan.untouched),
            "rejected": len(plan.rejected),
        },
        "candidates": plan.rows("candidate"),
        "untouched": plan.rows("untouched"),
        "rejected": plan.rows("rejected"),
        "preservation_verified": verified,
        "preservation_checks": {
            "content_artifacts": verified,
            "relationships": verified,
            "branches": verified,
            "worktree_paths": verified,
        },
        "git_command_invoked": False,
        "git_state_inspected": False,
        "git_paths_mutated": False,
    }


def board_snapshot(board: Path) -> dict[str, Any]:
    files: dict[str, str] = {}
    directories: set[str] = set()
    for path in sorted(board.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(board).as_posix()
        if relative == ".hammer-lock":
            continue
        if path.is_symlink():
            files[relative] = "symlink:" + os.readlink(path)
        elif path.is_dir():
            directories.add(relative)
        elif path.is_file():
            files[relative] = sha256_file(path)
    return {"files": files, "directories": sorted(directories)}


def atomic_write(path: Path, data: bytes) -> None:
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o664
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        directory_descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    finally:
        temporary.unlink(missing_ok=True)


@contextlib.contextmanager
def board_lock(board: Path) -> Iterator[None]:
    lock_path = board / ".hammer-lock"
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o664)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def append_journal(journal: Path, event: dict[str, Any]) -> None:
    with journal.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def utc_run_id() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")


def create_backup(plan: Plan, backup_root: Path | None) -> tuple[Path, dict[str, Any]]:
    if backup_root is None:
        backup_root = plan.board.parent / f"{plan.board.name}.migration-backups"
    backup_root = backup_root.resolve()
    board = plan.board.resolve()
    if backup_root == board or board in backup_root.parents:
        raise MigrationError("backup root must be outside the live board")
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=f"run-{utc_run_id()}-", dir=backup_root))
    files = backup / "files"
    files.mkdir()
    journal = backup / "rollback-journal.jsonl"
    manifest_entries = []
    for index, record in enumerate(plan.candidates):
        append_journal(journal, {"step": "planned", "path": record.relative_path})
        backup_name = f"{index:04d}.meta.json"
        backup_path = files / backup_name
        backup_path.write_bytes(record.raw or b"")
        with backup_path.open("rb") as handle:
            os.fsync(handle.fileno())
        restored_hash = sha256_file(backup_path)
        if restored_hash != record.before_hash:
            raise MigrationError(
                f"backup hash verification failed: {record.relative_path}"
            )
        manifest_entries.append(
            {
                "path": record.relative_path,
                "metadata_path": record.relative_metadata_path,
                "backup_file": f"files/{backup_name}",
                "before_sha256": record.before_hash,
                "after_sha256": record.after_hash,
            }
        )
        append_journal(
            journal,
            {
                "step": "backed_up",
                "path": record.relative_path,
                "sha256": restored_hash,
            },
        )
    manifest = {
        "script_version": SCRIPT_VERSION,
        "board": str(plan.board.resolve()),
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": manifest_entries,
    }
    manifest_path = backup / "manifest.json"
    manifest_path.write_bytes(json_bytes(manifest))
    with manifest_path.open("rb") as handle:
        os.fsync(handle.fileno())
    return backup, manifest


def verify_preserved_metadata(record: Record, transformed: dict[str, Any]) -> None:
    original = record.metadata or {}
    allowed = {"Ty", "Wf", "Wv", "LegacyOrigin"}
    for key, value in original.items():
        if key in allowed:
            continue
        if transformed.get(key) != value:
            raise MigrationError(
                f"metadata preservation failed for {record.relative_path}: {key}"
            )


def rollback(
    backup: Path,
    manifest: dict[str, Any],
    journal: Path,
    paths: set[str] | None = None,
) -> None:
    for entry in manifest["files"]:
        if paths is not None and entry["path"] not in paths:
            continue
        backup_file = backup / entry["backup_file"]
        target = Path(manifest["board"]) / entry["metadata_path"]
        if (
            paths is not None
            and target.is_file()
            and sha256_file(target) == entry["before_sha256"]
        ):
            continue
        atomic_write(target, backup_file.read_bytes())
        restored_hash = sha256_file(target)
        if restored_hash != entry["before_sha256"]:
            raise MigrationError(f"rollback hash verification failed: {target}")
        append_journal(
            journal,
            {"step": "rolled_back", "path": entry["path"], "sha256": restored_hash},
        )


def plan_signature(plan: Plan) -> dict[str, tuple[str | None, str]]:
    return {
        record.relative_path: (record.before_hash, record.disposition)
        for record in plan.records
    }


def apply_plan(plan: Plan, backup_root: Path | None = None) -> dict[str, Any]:
    if not plan.candidates:
        return {
            **plan_document(plan, "apply"),
            "backup_path": None,
            "backup_manifest_sha256": None,
            "rollback_journal_path": None,
            "preservation_verified": True,
            "preservation_checks": {
                "content_artifacts": True,
                "relationships": True,
                "branches": True,
                "worktree_paths": True,
            },
            "git_command_invoked": False,
            "git_state_inspected": False,
            "git_paths_mutated": False,
        }

    with board_lock(plan.board):
        locked_plan = build_plan(plan.board)
        if plan_signature(plan) != plan_signature(locked_plan):
            raise MigrationError("board changed after planning; rerun the migration")
        plan = locked_plan
        before_snapshot = board_snapshot(plan.board)
        backup, manifest = create_backup(plan, backup_root)
        journal = backup / "rollback-journal.jsonl"
        manifest_hash = sha256_file(backup / "manifest.json")
        attempted: list[Record] = []
        try:
            for record in plan.candidates:
                transformed = transformed_metadata(record)
                verify_preserved_metadata(record, transformed)
                attempted.append(record)
                atomic_write(record.metadata_path, json_bytes(transformed))
                append_journal(
                    journal,
                    {
                        "step": "written",
                        "path": record.relative_path,
                        "sha256": record.after_hash,
                    },
                )
            for record in plan.candidates:
                observed = sha256_file(record.metadata_path)
                if observed != record.after_hash:
                    raise MigrationError(
                        f"post-write hash verification failed: {record.relative_path}"
                    )
                append_journal(
                    journal,
                    {
                        "step": "verified",
                        "path": record.relative_path,
                        "sha256": observed,
                    },
                )
            after_snapshot = board_snapshot(plan.board)
            changed_paths = {
                path
                for path in set(before_snapshot["files"]) | set(after_snapshot["files"])
                if before_snapshot["files"].get(path)
                != after_snapshot["files"].get(path)
            }
            allowed_paths = {
                record.relative_metadata_path for record in plan.candidates
            }
            if changed_paths != allowed_paths:
                raise MigrationError(
                    "unexpected board changes outside candidate metadata: "
                    + ", ".join(sorted(changed_paths - allowed_paths))
                )
            if before_snapshot["directories"] != after_snapshot["directories"]:
                raise MigrationError("record or state directory paths changed")
            append_journal(journal, {"step": "complete"})
        except BaseException as error:
            rollback(
                backup,
                manifest,
                journal,
                {record.relative_path for record in attempted},
            )
            append_journal(journal, {"step": "rolled_back", "result": "complete"})
            raise MigrationError(
                f"migration failed and was rolled back: {error}"
            ) from error

    return {
        **plan_document(plan, "apply"),
        "backup_path": str(backup.resolve()),
        "backup_manifest_sha256": manifest_hash,
        "rollback_journal_path": str(journal.resolve()),
        "preservation_verified": True,
        "preservation_checks": {
            "content_artifacts": True,
            "relationships": True,
            "branches": True,
            "worktree_paths": True,
        },
        "git_command_invoked": False,
        "git_state_inspected": False,
        "git_paths_mutated": False,
    }


def load_manifest(backup: Path) -> dict[str, Any]:
    manifest_path = backup / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise MigrationError(f"cannot read backup manifest: {error}") from error
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), list):
        raise MigrationError("backup manifest is invalid")
    return manifest


def manual_rollback(board: Path, backup: Path) -> dict[str, Any]:
    manifest = load_manifest(backup)
    if Path(manifest.get("board", "")).resolve() != board.resolve():
        raise MigrationError("backup manifest belongs to a different board")
    journal = backup / "rollback-journal.jsonl"
    with board_lock(board):
        for entry in manifest["files"]:
            target = board / entry["metadata_path"]
            current_hash = sha256_file(target) if target.is_file() else None
            if current_hash not in {entry["before_sha256"], entry["after_sha256"]}:
                raise MigrationError(
                    f"refusing to overwrite externally changed metadata: {target}"
                )
        rollback(backup, manifest, journal)
        append_journal(journal, {"step": "rolled_back", "result": "complete"})
    return {
        "script_version": SCRIPT_VERSION,
        "board": str(board.resolve()),
        "mode": "rollback",
        "restored": len(manifest["files"]),
        "backup_path": str(backup.resolve()),
        "rollback_journal_path": str(journal.resolve()),
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Dry-run-first migration for legacy Hammer task metadata."
    )
    parser.add_argument(
        "--board", required=True, type=Path, help="explicit board directory"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="apply the plan (requires --confirm)",
    )
    parser.add_argument(
        "--confirm",
        help=f"explicit apply authorization token: {APPLY_CONFIRMATION}",
    )
    parser.add_argument(
        "--rollback",
        type=Path,
        help="restore original metadata from a backup directory",
    )
    parser.add_argument(
        "--backup-root",
        type=Path,
        help="parent directory for apply backups",
    )
    args = parser.parse_args(argv)
    if args.apply and args.confirm != APPLY_CONFIRMATION:
        parser.error(f"--apply requires --confirm {APPLY_CONFIRMATION}")
    if args.apply and args.rollback:
        parser.error("--apply and --rollback are mutually exclusive")
    if args.rollback and args.backup_root:
        parser.error("--backup-root cannot be used with --rollback")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        board = args.board.resolve()
        if args.rollback:
            result = manual_rollback(board, args.rollback.resolve())
        else:
            plan = build_plan(board)
            result = (
                apply_plan(plan, args.backup_root)
                if args.apply
                else plan_document(plan, "dry-run")
            )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except MigrationError as error:
        print(f"migration error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("migration interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
