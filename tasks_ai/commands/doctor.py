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

# Pipeline stage order: later stages hold the reconciled copy of a task, so a
# crash-residue duplicate in an intermediate folder loses to the terminal copy.
STATE_RANK = {
    name: index
    for index, name in enumerate(
        [
            "BACKLOG",
            "READY",
            "PROGRESSING",
            "TESTING",
            "REVIEW",
            "STAGING",
            "PR",
            "PROVISIONING",
            "DONE",
            "ARCHIVED",
            "REJECTED",
        ]
    )
}
# A record in a terminal folder is branch-backed history; it does not need a
# live stage ref to be accepted as the canonical record.
TERMINAL_FOLDERS = frozenset({"ARCHIVED", "DONE", "REJECTED"})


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


def _load_task_record(cli, item_path):
    """Load one task record folder, or None when it is not a task record.

    Review patch directories (e.g. review/684/) are skipped: they hold
    artifacts, not state records, and have no meta.json.
    """
    if not os.path.isfile(os.path.join(item_path, "meta.json")):
        return None
    try:
        return FM.load(item_path)
    except Exception:  # noqa: BLE001
        return None


def _task_record_mtime(path):
    """Newest mtime of the record folder and its history files."""
    mtimes = [os.path.getmtime(path)]
    for name in ("activity.log", "progress.md"):
        candidate = os.path.join(path, name)
        if os.path.isfile(candidate):
            mtimes.append(os.path.getmtime(candidate))
    return max(mtimes)


def _duplicate_groups(cli, fix_id=None):
    """Group task records appearing in more than one state folder by task id."""
    groups = {}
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
            task = _load_task_record(cli, item_path)
            if task is None:
                continue
            tid = task.metadata.get("Id")
            if not (tid and str(tid).isdigit()):
                continue
            tid = int(tid)
            if fix_id is not None and tid != fix_id:
                continue
            groups.setdefault(tid, []).append((state, item_path, task.metadata))
    return {
        tid: candidates for tid, candidates in groups.items() if len(candidates) > 1
    }


def _select_canonical(cli, candidates):
    """Return (canonical, stale, reason) or (None, [], reason) when ambiguous.

    Canonical requires agreement across metadata, folder state, history and Git
    evidence. Any doubt fails closed: neither record is deleted or rewritten.
    """
    # Only records whose declared state matches their physical folder are
    # trustworthy enough to be canonical.
    consistent = [c for c in candidates if c[2].get("St") == c[0]]
    if not consistent:
        return None, [], "no state-consistent record"

    # An actively managed record (registered worktree on its branch) beats an
    # unreferenced residue copy; otherwise consider every state-consistent copy.
    worktrees = cli.git.worktrees.list_worktrees()
    active = [
        c
        for c in consistent
        if any(w.get("branch") == c[2].get("Br") for w in worktrees)
    ]
    pool = active if active else consistent

    # Pick the reconciled copy: latest pipeline stage, then newest history.
    def sort_key(c):
        return (STATE_RANK.get(c[0], -1), _task_record_mtime(c[1]))

    best_key = max(sort_key(c) for c in pool)
    winners = [c for c in pool if sort_key(c) == best_key]
    if len(winners) > 1:
        return None, [], "ambiguous: tied stage and history evidence"
    canonical = winners[0]

    # Git evidence must support the provisional canonical: its branch exists,
    # or it already sits in a terminal folder.
    branch = canonical[2].get("Br")
    branch_supported = bool(branch and cli.git.branch_exists(branch))
    if not branch_supported and canonical[0] not in TERMINAL_FOLDERS:
        return None, [], "ambiguous: no git support for canonical record"

    stale = [c for c in candidates if c is not canonical]
    return (
        canonical,
        stale,
        "canonical selected by metadata, folder state, history and Git evidence",
    )


def _quarantine_stale_copy(cli, canonical, stale, tid):
    """Move a proven stale copy out of the state folders and record it in git.

    The stale record is preserved (copied to .tasks/quarantine/<state>/<folder>)
    so history, refs, patches and evidence are never lost; it is removed from
    the active board so the guard stops reporting the duplicate.
    """
    quarantine_base = os.path.join(cli.tasks_path, "quarantine")
    extra_paths = []
    for state, path, _metadata in stale:
        # Use the lowercase state folder name so the quarantine mirror matches
        # the guard's state-folder naming.
        state_folder = os.path.basename(os.path.dirname(path))
        quarantine_dir = os.path.join(quarantine_base, state_folder)
        os.makedirs(quarantine_dir, exist_ok=True)
        quarantine_path = os.path.join(quarantine_dir, os.path.basename(path))
        if os.path.lexists(quarantine_path):
            cli.error(
                "DUPLICATE_REPAIR_CONFLICT",
                task_id=tid,
                detail=f"quarantine path already exists: {quarantine_path}",
            )
        shutil.copytree(path, quarantine_path)
        shutil.rmtree(path)
        extra_paths.append(path)  # deleted original (tracked)
        extra_paths.append(quarantine_path)  # new quarantine copy
    message = f"Doctor: quarantined duplicate state record for task {tid}"
    commit_task_paths(cli, canonical[1], message, *extra_paths)
    cli.log(message)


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

    # Duplicate state records: the same task id in more than one state folder.
    # Select the canonical record from metadata, folder state, history and Git
    # evidence; ambiguous duplicates fail closed (nothing is deleted or
    # rewritten). A proven stale copy is quarantined (preserved in git) and the
    # guard cache is invalidated so the duplicate finding disappears without a
    # manual `hammer guard rebuild`.
    duplicate_repaired = False
    for tid, candidates in sorted(_duplicate_groups(cli, fix_id).items()):
        canonical, stale, reason = _select_canonical(cli, candidates)
        if canonical is None:
            bugs.append(
                {
                    "id": f"duplicate-{tid}",
                    "title": f"Ambiguous duplicate state record for task {tid}",
                    "task_id": tid,
                    "code": "GUARD_STATE_DUPLICATE",
                    "detail": reason
                    + "; "
                    + ", ".join(
                        f"{state}/{os.path.basename(path)}"
                        for state, path, _ in candidates
                    ),
                    "repairable": False,
                    "hint": "Run 'hammer tasks doctor --fix <id>' once metadata, "
                    "folder state, history and Git evidence agree.",
                    "repro": "Run 'hammer tasks doctor --fix <id>' once metadata, "
                    "folder state, history and Git evidence agree.",
                }
            )
            continue
        stale_names = ", ".join(
            f"{state}/{os.path.basename(path)}" for state, path, _ in stale
        )
        if fix:
            _quarantine_stale_copy(cli, canonical, stale, tid)
            duplicate_repaired = True
            cli.log(
                f"Repaired duplicate state record for task {tid}: canonical "
                f"{canonical[0]}/{os.path.basename(canonical[1])} ({reason}); "
                f"quarantined stale copy/ies: {stale_names}"
            )
        else:
            bugs.append(
                {
                    "id": f"duplicate-{tid}",
                    "title": f"Duplicate state record for task {tid}",
                    "task_id": tid,
                    "code": "GUARD_STATE_DUPLICATE",
                    "detail": f"{reason}; canonical "
                    f"{canonical[0]}/{os.path.basename(canonical[1])}; "
                    f"stale: {stale_names}",
                    "repairable": True,
                    "hint": f"Run 'hammer tasks doctor --fix {tid}'",
                    "repro": f"Run 'hammer tasks doctor --fix {tid}'",
                }
            )

    if duplicate_repaired:
        # Invalidate the guard cache so the removed duplicate stops being
        # reported without a manual `hammer guard rebuild`.
        try:
            engine = get_guard_engine(cli)
            engine.rebuild()
        except GuardUnavailable:
            pass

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
        stray = detail.split(": ", 1)[-1]
        if (
            fix
            and code == "GUARD_WORKTREE_UNREGISTERED"
            and fix_id is None
            and cli.git.worktrees.remove_unregistered_dir(stray)
        ):
            cli.log(f"Removed unregistered worktree directory: {stray}")
        elif (
            fix
            and code == "GUARD_WORKTREE_MISSING_WORKTREE"
            and (fix_id is None or str(task_id) == str(fix_id))
            and cli.git.worktrees.remove_task_worktree(
                task_id, force=False, delete_branch=False
            )
        ):
            cli.log(f"Removed stale worktree registration for task {task_id}")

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
