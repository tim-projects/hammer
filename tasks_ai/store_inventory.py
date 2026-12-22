import json
import os
from dataclasses import dataclass, field

from .constants import STATE_FOLDERS
from .utils import parse_filename
from .workflows import WorkflowError, workflow_for_metadata


@dataclass
class StoreRecord:
    path: str
    file: str
    folder_state: str
    metadata: dict = field(default_factory=dict)
    metadata_present: bool = False
    metadata_valid: bool = False
    id: int | None = None
    title: str = "No Title"
    task_type: str = "task"
    priority: int = 9
    branch: str | None = None
    parent: int | None = None
    workflow: str | None = None
    workflow_version: int | None = None
    declared_state: str | None = None
    blocker_refs: list = field(default_factory=list)
    codes: list[str] = field(default_factory=list)

    @property
    def corrupt(self):
        return bool(
            not self.metadata_present
            or not self.metadata_valid
            or "MISSING_ID" in self.codes
            or "MISSING_BRANCH" in self.codes
        )


@dataclass
class StoreInventory:
    records: list[StoreRecord]
    issues: list[dict]


def _fallback_id(folder_name):
    prefix = folder_name.split("-", 1)[0]
    return int(prefix) if prefix.isdigit() else None


def _read_metadata(path):
    meta_path = os.path.join(path, "meta.json")
    if not os.path.isfile(meta_path):
        return {}, False, False, "MISSING_METADATA"
    try:
        with open(meta_path, encoding="utf-8") as handle:
            metadata = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}, True, False, "INVALID_METADATA"
    if not isinstance(metadata, dict):
        return {}, True, False, "INVALID_METADATA"
    return metadata, True, True, None


def inventory_store(tasks_path):
    """Classify local task records without reading their Markdown sections."""
    records = []
    for folder_state, folder in STATE_FOLDERS.items():
        state_path = os.path.join(tasks_path, folder)
        if not os.path.isdir(state_path):
            continue
        for folder_name in sorted(os.listdir(state_path)):
            if folder_name == ".gitkeep":
                continue
            path = os.path.join(state_path, folder_name)
            if not os.path.isdir(path):
                continue
            if folder_state == "REVIEW" and folder_name.isdigit():
                continue

            metadata, present, valid, metadata_code = _read_metadata(path)
            fallback_id = _fallback_id(folder_name)
            fallback_type, _ = parse_filename(folder_name)
            record = StoreRecord(
                path=path,
                file=folder_name,
                folder_state=folder_state,
                metadata=metadata,
                metadata_present=present,
                metadata_valid=valid,
                id=metadata.get("Id") if valid else fallback_id,
                title=metadata.get("Ti") or "No Title",
                task_type=(metadata.get("Ty") or fallback_type)
                if valid
                else fallback_type,
                priority=(metadata.get("Pr") if valid else None) or 9,
                branch=metadata.get("Br") if valid else None,
                parent=metadata.get("Pt") if valid else None,
                declared_state=metadata.get("St") if valid else None,
                blocker_refs=metadata.get("Bl") or [] if valid else [],
            )
            if not isinstance(record.blocker_refs, list):
                record.blocker_refs = []
            if valid:
                try:
                    workflow = workflow_for_metadata(metadata)
                except WorkflowError:
                    record.codes.append("INVALID_WORKFLOW")
                else:
                    record.workflow = workflow.identity
                    record.workflow_version = workflow.version
            if metadata_code:
                record.codes.append(metadata_code)
            if valid:
                if record.id is None:
                    record.id = fallback_id
                    record.codes.append("MISSING_ID")
                elif not isinstance(record.id, int):
                    record.codes.append("MISSING_ID")
                    record.id = fallback_id
                if not record.branch:
                    record.codes.append("MISSING_BRANCH")
                if record.declared_state and record.declared_state != folder_state:
                    record.codes.append("STATE_MISMATCH")
            if not record.branch and record.id is not None:
                record.branch = f"{record.id}-PROGRESSING"
            records.append(record)

    by_id = {}
    for record in records:
        if record.id is not None:
            by_id.setdefault(record.id, []).append(record)
    for duplicate_records in by_id.values():
        if len(duplicate_records) > 1:
            for record in duplicate_records:
                record.codes.append("DUPLICATE_ID")

    issues = []
    for record in records:
        for code in record.codes:
            issues.append(
                {
                    "id": record.id,
                    "path": f".tasks/{STATE_FOLDERS[record.folder_state]}/{record.file}",
                    "code": code,
                    "message": {
                        "MISSING_METADATA": "Task metadata is missing.",
                        "INVALID_METADATA": "Task metadata is unreadable or invalid.",
                        "MISSING_ID": "Task metadata has no canonical numeric ID.",
                        "MISSING_BRANCH": "Task metadata has no canonical branch.",
                        "STATE_MISMATCH": "Declared task state differs from its folder state.",
                        "DUPLICATE_ID": "Task ID is duplicated by another local record.",
                        "INVALID_WORKFLOW": "Task workflow identity or version is invalid.",
                    }[code],
                }
            )
    return StoreInventory(records=records, issues=issues)
