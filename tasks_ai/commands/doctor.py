import os
import shutil

from ..constants import BRANCH_REQUIRED_TRANSITIONS, STATE_FOLDERS
from ..file_manager import FM
from ..guard_engine import GuardUnavailable
from ..pipeline_hooks import get_guard_engine
from ..utils import (
    commit_task_paths,
    derive_task_folder,
    derive_task_id,
    parse_filename,
    worktree_path_matches,
)
from ..version import RECORD_VERSION, record_version
from ..workflows import WorkflowError, workflow_for_metadata

# Every guard anomaly is structural: none are repaired by doctor.
REPAIRABLE_GUARD_CODES = frozenset()
LEGACY_TASK_ORIGIN = {"Type": "task", "Workflow": "generic-task-workflow"}
LEGACY_CODE_ORIGIN = {"Type": "code", "Workflow": "code-delivery-workflow"}


def is_valid_legacy_origin(metadata):
    """Return whether the exact compatibility marker matches final code metadata."""
    marker = metadata.get("LegacyOrigin")
    if marker is None:
        return True
    return (
        metadata.get("Ty") == "code"
        and metadata.get("Wf") == "code-workflow"
        and metadata.get("Wv") == 1
        and marker in (LEGACY_TASK_ORIGIN, LEGACY_CODE_ORIGIN)
    )


def is_historical_task_origin(metadata):
    """Return whether metadata proves a preserved legacy task folder."""
    return (
        metadata.get("Ty") == "code"
        and metadata.get("Wf") == "code-workflow"
        and metadata.get("Wv") == 1
        and metadata.get("LegacyOrigin") == LEGACY_TASK_ORIGIN
    )


def extract_id_from_string(s):
    """Extract numeric ID from string if it starts with digits followed by hyphen"""
    if not s or not isinstance(s, str):
        return None
    if "-" in s:
        parts = s.split("-", 1)
        if parts[0].isdigit():
            return int(parts[0])
    return None


def run(cli, fix=False):
    """Execution logic for 'tasks doctor'."""
    bugs = []
    fix_id = None
    if isinstance(fix, str):
        fix_id = int(fix)

    # Reject legacy records before doctor can rewrite any record in the store.
    for state, folder in STATE_FOLDERS.items():
        state_path = os.path.join(cli.tasks_path, folder)
        if not os.path.isdir(state_path):
            continue
        for item in os.listdir(state_path):
            if item == ".gitkeep":
                continue
            item_path = os.path.join(state_path, item)
            if not os.path.isdir(item_path):
                continue
            if state == "REVIEW" and item.isdigit():
                continue
            task = FM.load(item_path)
            found_version = record_version(task.metadata)
            if found_version != RECORD_VERSION:
                cli.error(
                    "RECORD_VERSION_UNSUPPORTED",
                    task_id=item,
                    found=found_version if found_version is not None else "missing",
                    current_version=RECORD_VERSION,
                )
            correct_id = task.metadata.get("Id")
            task_type = task.metadata.get("Ty") or "task"
            title = task.metadata.get("Ti", "")
            expected_br = derive_task_id(correct_id, task_type, title)
            expected_dir = derive_task_folder(correct_id, task_type, title)
            branch = task.metadata.get("Br")
            if branch == expected_dir and expected_dir != expected_br:
                cli.error(
                    "LEGACY_RECORD_UNSUPPORTED",
                    task_id=item,
                    branch=branch,
                    expected_branch=expected_br,
                )

    # Check each state folder for inconsistencies
    guard_tasks = []
    worktree_paths = {
        str(entry["task_id"]): entry.get("path")
        for entry in cli.git.worktrees.list_worktrees()
    }
    for state, folder in STATE_FOLDERS.items():
        state_path = os.path.join(cli.tasks_path, folder)
        if not os.path.exists(state_path):
            continue

        for item in os.listdir(state_path):
            if item == ".gitkeep":
                continue

            item_path = os.path.join(state_path, item)
            if not os.path.isdir(item_path):
                continue
            if state == "REVIEW" and item.isdigit():
                continue

            # Load task
            task = FM.load(item_path)

            # Get IDs from different sources
            dir_id = extract_id_from_string(item)
            metadata_id = task.metadata.get("Id")
            branch_id = None
            branch_from_metadata = task.metadata.get("Br")

            if branch_from_metadata and isinstance(branch_from_metadata, str):
                branch_id = extract_id_from_string(branch_from_metadata)

            # Determine what the correct ID should be
            correct_id = None

            if metadata_id and str(metadata_id).isdigit():
                correct_id = int(metadata_id)
            elif branch_id is not None:
                correct_id = branch_id
            elif dir_id is not None:
                correct_id = dir_id

            if correct_id is None:
                continue

            guard_tasks.append((correct_id, branch_from_metadata, state))

            # If fix_id is provided, only process that task
            if fix_id is not None and correct_id != fix_id:
                continue

            # Check for inconsistencies
            inconsistencies = []

            if not is_valid_legacy_origin(task.metadata):
                inconsistencies.append(
                    ("LegacyOrigin", task.metadata.get("LegacyOrigin"), "exact marker")
                )

            # Check metadata.Id
            if not (
                metadata_id
                and str(metadata_id).isdigit()
                and int(metadata_id) == correct_id
            ):
                inconsistencies.append(("metadata.Id", metadata_id, correct_id))

            # Check metadata.Br
            expected_br = None
            # Try to construct expected branch from task metadata
            title_for_branch = task.metadata.get("Ti", "")
            if not title_for_branch:
                # Try to get title from directory name if metadata is missing
                if "-" in item and len(item.split("-", 2)) >= 3:
                    title_for_branch = "-".join(item.split("-", 2)[2:])
                else:
                    title_for_branch = "unknown"

            folder_type, _ = parse_filename(item)
            task_type = task.metadata.get("Ty", folder_type)

            expected_br = derive_task_id(correct_id, task_type, title_for_branch)
            expected_dir = derive_task_folder(correct_id, task_type, title_for_branch)
            if task_type != folder_type:
                if is_historical_task_origin(task.metadata):
                    expected_dir = item
                else:
                    inconsistencies.append(
                        ("metadata/folder type", task_type, folder_type)
                    )
                    expected_dir = derive_task_folder(
                        correct_id, folder_type, title_for_branch
                    )

            if not (
                branch_from_metadata
                and isinstance(branch_from_metadata, str)
                and branch_from_metadata == expected_br
            ):
                inconsistencies.append(
                    ("metadata.Br", branch_from_metadata, expected_br)
                )

            # Check state mismatch: metadata state should match folder
            metadata_state = task.metadata.get("St")
            if metadata_state and metadata_state != state:
                inconsistencies.append(
                    (
                        "state-mismatch",
                        f"metadata.St={metadata_state}",
                        f"folder={state}",
                    )
                )

            # Check directory name
            if item != expected_dir:
                inconsistencies.append(("directory name", item, expected_dir))

            try:
                workflow_for_metadata(task.metadata)
            except WorkflowError as error:
                inconsistencies.append(("workflow metadata", str(error), "valid Wf/Wv"))

            # The worktree directory must be the branch name, so no agent has to
            # guess which spelling resolves the task's path.
            wt_path = worktree_paths.get(str(correct_id))
            expected_worktree_branch = expected_br
            if wt_path and not worktree_path_matches(
                wt_path, cli.git.worktrees.worktrees_base, expected_worktree_branch
            ):
                inconsistencies.append(
                    (
                        "worktree path",
                        wt_path,
                        os.path.join(
                            cli.git.worktrees.worktrees_base, expected_worktree_branch
                        ),
                    )
                )

        # Shared pipeline targets own dedicated worktrees named after the
        # branch: provisioning and the default branch must never drift from
        # their directory name, checked-out branch, or reported path.
        default_branch = cli.git.get_default_branch()
        shared_branches = {b for b in ("provisioning", default_branch) if b}
        for entry in cli.git.worktrees.managed_worktrees():
            branch = entry.get("branch")
            path = entry.get("path")
            if (
                branch in shared_branches
                and path
                and not worktree_path_matches(
                    path, cli.git.worktrees.worktrees_base, branch
                )
            ):
                bugs.append(
                    {
                        "id": f"shared-worktree-{branch}",
                        "title": f"Shared worktree branch mismatch: {branch}",
                        "repro": "Run 'hammer tasks doctor' to see shared worktree mismatches",
                        "expected": f"worktree directory for {branch} is '{branch}'",
                        "actual": f"worktree directory is '{os.path.basename(path or '')}'",
                    }
                )

            # If there are inconsistencies and fix is enabled, repair them
            if inconsistencies and fix:
                # Determine the correct directory name
                correct_dir_name = expected_dir

                # Determine target state folder based on metadata state or current folder
                target_state = task.metadata.get("St", state)
                target_folder = STATE_FOLDERS.get(target_state, state)
                target_path = os.path.join(
                    cli.tasks_path, target_folder, correct_dir_name
                )

                # Only move if directory name is wrong or state folder is wrong
                if item != correct_dir_name or state != target_state:
                    # Ensure target doesn't already exist
                    if not os.path.exists(target_path):
                        # Move the directory to the correct state folder
                        shutil.move(item_path, target_path)
                        item_path = target_path  # Update path for subsequent operations

                        # Log the move
                        cli.log(
                            f"Moved task directory: {item} [{state}] -> {correct_dir_name} [{target_state}]"
                        )
                    else:
                        cli.log(
                            f"Cannot move {item} to {target_path}: target already exists"
                        )
                        # Skip fixing if target exists to avoid data loss
                        inconsistencies = [
                            (
                                "state-mismatch",
                                f"{item} in {state}",
                                f"{correct_dir_name} in {target_state}",
                            )
                        ]

                # Fix metadata.Id if wrong
                id_changed = False
                if not (
                    metadata_id
                    and str(metadata_id).isdigit()
                    and int(metadata_id) == correct_id
                ):
                    task.metadata["Id"] = correct_id
                    id_changed = True

                # Fix metadata.Br if wrong (independent of Id fix)
                if not (
                    branch_from_metadata
                    and isinstance(branch_from_metadata, str)
                    and branch_from_metadata == expected_br
                ):
                    task.metadata["Br"] = expected_br
                    id_changed = True

                # Fix state mismatch if needed
                if metadata_state and metadata_state != target_state:
                    task.metadata["St"] = target_state
                    id_changed = True

                if id_changed:
                    # Save the fixed metadata
                    FM.dump(task, item_path)
                    cli.log(
                        f"Fixed metadata for task {item_path}: Id={correct_id}, Br={expected_br}, St={target_state}"
                    )

                # If we moved the directory, we need to reload the task for git operations
                if item != correct_dir_name or state != target_state:
                    task = FM.load(item_path)

                # Git operations to record the fixes. Scoped to this task's
                # old and new paths: the store-wide add this replaces committed
                # every other agent's pending work as 'Doctor: fixed...'.
                commit_task_paths(
                    cli,
                    item_path,
                    f"Doctor: fixed task inconsistencies for {correct_dir_name}",
                    os.path.join(state_path, item),
                )

            # Report bugs (whether fixed or not)
            if inconsistencies:
                for field, actual, expected in inconsistencies:
                    bugs.append(
                        {
                            "id": f"{state}-{item}-{field}",
                            "title": f"Task {field} mismatch: {item}",
                            "repro": "Run 'hammer tasks list' to see task ID/branch mismatches",
                            "expected": f"{field} should be '{expected}'",
                            "actual": f"{field} is '{actual}'",
                        }
                    )

    # Guard anomalies are structural: the correct winner is ambiguous, so
    # doctor reports them but never repairs them. Only active states require
    # the task branch to survive cleanup.
    try:
        engine = get_guard_engine(cli)
        verdict_requests = [
            (
                task_id,
                branch,
                state,
                BRANCH_REQUIRED_TRANSITIONS[state],
            )
            for task_id, branch, state in guard_tasks
            if state in BRANCH_REQUIRED_TRANSITIONS and branch
        ]
        guard_findings = engine.report_with_verdicts(verdict_requests)
    except GuardUnavailable as exc:
        guard_findings = [
            {
                "code": "GUARD_UNAVAILABLE",
                "task_id": None,
                "detail": str(exc),
            }
        ]

    if fix_id is not None:
        guard_findings = [
            finding
            for finding in guard_findings
            if finding.get("task_id") in (None, fix_id)
        ]

    for finding in guard_findings:
        code = finding["code"]
        if code in REPAIRABLE_GUARD_CODES:
            continue
        task_id = finding.get("task_id")
        detail = finding.get("detail", "")
        hint = cli.messages.get_hint(code, task_id=task_id, branch="", to_state="")
        bugs.append(
            {
                "id": code,
                "title": code.replace("_", " ").title(),
                "code": code,
                "task_id": task_id,
                "detail": detail,
                "hint": hint,
                "repairable": False,
                "repro": "Run 'hammer tasks doctor' to see the blocking guard anomaly",
                "expected": "The guard engine reports no structural anomaly",
                "actual": detail,
            }
        )

    if bugs:
        cli.log(f"Found {len(bugs)} issues:")
        for b in bugs:
            if "code" in b:
                cli.log(f"- {b['code']} [{b['task_id']}]: {b['detail']}")
                cli.log(f"  {b['hint']}")
            else:
                cli.log(f"- {b['title']} ({b['id']})")
        if fix:
            cli.log("Issues have been fixed.")
    else:
        cli.log("No issues found.")

    cli.finish({"bugs": bugs})
