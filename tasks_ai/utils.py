import fcntl
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from typing import Any

from tasks_ai.cli_errors import TaskMetadataInvalid
from tasks_ai.file_manager import FM

"""Store-wide write lock for the shared .tasks repo.

The store is one git repo written by every worktree and every agent session.
Git protects only its own index, so two read-modify-write transactions racing
each other (id allocation, worktree creation, undo) lose data with no error.
flock is per-open-file and is released by the kernel when a holder dies, so a
crashed agent never leaves a stale lock behind.

Reentrancy: a transaction may call another store operation (commit_task_paths
is the choke point for most mutations). Nested acquisitions of the same lock
in one thread would deadlock, so a second request in the same thread passes
straight through.
"""

_local = threading.local()
_merge_local = threading.local()

LOCK_NAME = ".hammer-lock"
MERGE_LOCK_NAME = "hammer-merge.lock"
INDEX_LOCK_RETRIES = 6
INDEX_LOCK_RETRY_DELAY = 0.2


def git_common_dir(repo_root):
    """Return the repository's common Git directory without requiring Git."""
    try:
        common_dir = (
            subprocess.check_output(
                ["git", "rev-parse", "--git-common-dir"],
                cwd=repo_root,
                stderr=subprocess.DEVNULL,
            )
            .decode()
            .strip()
        )
        if common_dir:
            if not os.path.isabs(common_dir):
                common_dir = os.path.join(os.path.abspath(repo_root), common_dir)
            return os.path.normpath(common_dir)
    except (subprocess.CalledProcessError, OSError):
        pass

    dot_git = os.path.join(repo_root, ".git")
    if os.path.isdir(dot_git):
        return os.path.abspath(dot_git)
    if os.path.isfile(dot_git):
        try:
            with open(dot_git, encoding="utf-8") as handle:
                pointer = handle.read().strip()
            if pointer.startswith("gitdir:"):
                gitdir = os.path.abspath(
                    os.path.join(repo_root, pointer.split(":", 1)[1].strip())
                )
                common_file = os.path.join(gitdir, "commondir")
                if os.path.isfile(common_file):
                    with open(common_file, encoding="utf-8") as handle:
                        common = handle.read().strip()
                    return os.path.normpath(os.path.join(gitdir, common))
                return gitdir
        except OSError:
            pass
    return os.path.abspath(repo_root)


def task_store_lock_dir(tasks_path):
    """Return the lock directory owned by the task store itself."""
    dot_git = os.path.join(tasks_path, ".git")
    if os.path.exists(dot_git):
        return git_common_dir(tasks_path)
    return os.path.abspath(tasks_path)


def acquire_nonblocking_lock(path):
    """Acquire an advisory lock without waiting; return None when busy."""
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def release_lock(fd):
    """Release an advisory lock and close its descriptor."""
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _merge_lock_dir(repo_root):
    """Return the repository's common git directory for the shared merge lock."""
    return git_common_dir(repo_root)


@contextmanager
def merge_lock(repo_root):
    """Serialize shared repository merges across threads and processes."""
    if getattr(_merge_local, "depth", 0):
        _merge_local.depth += 1
        try:
            yield
        finally:
            _merge_local.depth -= 1
        return
    path = os.path.join(_merge_lock_dir(repo_root), MERGE_LOCK_NAME)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _merge_local.depth = 1
        try:
            yield
        finally:
            _merge_local.depth = 0
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


@contextmanager
def store_lock(cli):
    """Hold the store-wide write lock for the duration of the block."""
    if getattr(_local, "depth", 0):
        _local.depth += 1
        try:
            yield
        finally:
            _local.depth -= 1
        return
    path = os.path.join(cli.tasks_path, LOCK_NAME)
    # No truncate and never unlink: another agent may be blocked on this
    # same inode right now.
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _local.depth = 1
        try:
            yield
        finally:
            _local.depth = 0
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def require_task_metadata(task, field: str):
    """Return required canonical task metadata or fail explicitly."""
    value = task.metadata.get(field)
    if value is None or value == "":
        task_id = task.metadata.get("Id", "unknown")
        raise TaskMetadataInvalid(task_id, field)
    return value


def canonical_task_branch(task) -> str:
    """Return the task's canonical base branch, independent of active stage."""
    task_id = task.metadata.get("Id", "unknown")
    return f"{task_id}-PROGRESSING"


def derive_task_id(numeric_id, task_type: str, title: str) -> str:
    """Derive the task's worktree branch for its initial stage.

    Stage refs are task-local because git branches are shared by every worktree.
    """
    return f"{numeric_id}-PROGRESSING"


def derive_task_folder(numeric_id, task_type: str, title: str) -> str:
    """Derive the stable task folder name.

    The slug is capped at 30 characters; create and doctor both derive from here
    so doctor never repairs a name it disagrees with.
    """
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(title).lower()).strip("-") or "task"
    return f"{numeric_id}-{task_type}-{slug[:30]}".strip("-")


def audit_worktrees(worktrees, worktrees_base, expected_branches=None):
    """Where Git's worktree registry and the directory tree disagree.

    Hammer owns task worktree paths: each task worktree lives at exactly
    <worktrees_base>/<branch>. Git's registry is authoritative; directories
    under the base that Git does not own are drift.
    """
    findings = []
    expected_branches = expected_branches or {}
    live = set()
    for entry in worktrees:
        path = entry.get("path") or ""
        branch = entry.get("branch") or ""
        if not path:
            continue
        abs_path = os.path.abspath(path)
        live.add(abs_path)
        match = re.match(r"^(\d+)-", branch)
        if not match:
            continue
        task_id = match.group(1)
        local_store = os.path.join(abs_path, ".tasks")
        if os.path.isdir(local_store):
            findings.append(
                (
                    "GUARD_WORKTREE_LOCAL_STORE",
                    task_id,
                    f"worktree for task {task_id} contains a local store: {local_store}",
                )
            )
        expected_branch = expected_branches.get(task_id) or branch
        expected = os.path.join(worktrees_base, expected_branch)
        if abs_path != expected:
            findings.append(
                (
                    "GUARD_WORKTREE_PATH_DRIFT",
                    task_id,
                    f"worktree for task {task_id} is at '{abs_path}', expected '{expected}'",
                )
            )
    base = os.path.abspath(worktrees_base)
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            abs_path = os.path.join(base, name)
            if abs_path in live:
                continue
            if os.path.isdir(abs_path) and os.path.exists(
                os.path.join(abs_path, ".git")
            ):
                continue
            findings.append(
                (
                    "GUARD_WORKTREE_UNREGISTERED",
                    None,
                    f"directory under {base} is not a git worktree: {abs_path}",
                )
            )
    return findings


def worktree_path_matches(wt_path: str, worktrees_base: str, branch: str) -> bool:
    """A task's worktree lives at exactly <worktrees_base>/<branch>.

    Anything else means the registered path, the task branch and the directory
    on disk disagree, so no consumer can resolve the task by name.
    """
    return os.path.abspath(wt_path) == os.path.join(worktrees_base, branch)


def task_metadata_state(path: str):
    """Return the state declared by a task record, if any."""
    try:
        return FM.load(path).metadata.get("St")
    except Exception:  # noqa: BLE001
        return None


def select_task_candidate(candidates):
    """Choose one physical copy of a task when several folders contain its id."""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    matching = [
        (path, state)
        for path, state in candidates
        if task_metadata_state(path) == state
    ]
    if matching:
        return min(matching, key=lambda match: match[0])

    selected = None
    for path, state in candidates:
        if state == "BACKLOG":
            selected = (path, state)
            break
    if not selected:
        for path, state in candidates:
            if state not in ("ARCHIVED", "REJECTED"):
                selected = (path, state)
                break
    if not selected:
        for path, state in candidates:
            if state in ("READY", "BACKLOG"):
                selected = (path, state)
                break
    return selected or candidates[0]


def duplicate_metadata_consistent(paths) -> bool:
    """Whether duplicate task records agree on their declared state."""
    states = [task_metadata_state(path) for path in paths]
    explicit = [state for state in states if state]
    if not explicit:
        return False
    return len(explicit) == len(states) and len(set(explicit)) == 1


def parse_filename(name: str) -> tuple[str, str]:
    """Parse task filename to extract type and slug."""
    if not name:
        return ("task", "")
    name_part = str(name).rsplit(".", 1)[0]
    if "-" in name_part:
        parts = name_part.split("-", 2)
        if len(parts) >= 3:
            return (parts[1], name_part)
    if "_" in name_part:
        parts = name_part.split("_", 1)
        return (parts[0], parts[1])
    return ("task", name_part)


def resolve_content(cli, value, lines=False):
    """Long-form flags accept a file path for bulk submission.

    A value naming an existing file is replaced by that file's contents, so a
    page-sized story or criteria list can come from a temp file instead of a
    shell arg (one item per line when lines=True, matching the list flags'
    own normalization). A path-shaped value that names nothing is an error:
    storing the path itself as prose would corrupt the task silently. Only a
    single token counts as path-shaped, because criteria routinely name
    ./hammer ... and a sentence is never a path; the cost of that rule is that
    an intended path containing spaces which does not exist is kept as prose.
    """

    def _read(v):
        if os.path.isfile(v):
            with open(v, "r", encoding="utf-8") as fh:
                content = fh.read()
            return content.splitlines() if lines else content
        # Whitespace means prose, not a path: criteria routinely name ./hammer ...
        # shortcut: an intended path containing spaces that is missing is stored as
        # prose instead of erroring.
        path_shaped = v.startswith(("/", "./", "../", "~")) or v.endswith(
            (".md", ".txt")
        )
        if path_shaped and not any(c.isspace() for c in v):
            cli.error("CONTENT_FILE_NOT_FOUND", path=v)
        return v

    if isinstance(value, list):
        resolved = [_read(v) if isinstance(v, str) and v.strip() else v for v in value]
        if not lines:
            return resolved
        flat = []
        for item in resolved:
            flat.extend(item) if isinstance(item, list) else flat.append(item)
        return flat
    return _read(value) if isinstance(value, str) and value.strip() else value


def atomic_write(path: str, task_or_content: Any, fm=None):
    """
    Write task or raw content to path atomically.
    Supports both single-file tasks (.md) and multi-file task directories.
    """
    if hasattr(task_or_content, "metadata"):
        if path.endswith(".md"):
            if fm:
                fm.dump(task_or_content, path)
            else:
                from .file_manager import FM

                FM.dump(task_or_content, path)
        else:
            parent_dir = os.path.dirname(path.rstrip("/"))
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            temp_dir = tempfile.mkdtemp(dir=parent_dir or ".")
            try:
                if os.path.isdir(path):
                    for item in os.listdir(path):
                        src_item = os.path.join(path, item)
                        dst_item = os.path.join(temp_dir, item)
                        if os.path.isdir(src_item):
                            shutil.copytree(src_item, dst_item)
                        else:
                            shutil.copy2(src_item, dst_item)
                if fm:
                    fm.dump(task_or_content, temp_dir)
                else:
                    from .file_manager import FM

                    FM.dump(task_or_content, temp_dir)
                if os.path.exists(path):
                    if os.path.isdir(path):
                        shutil.rmtree(path)
                    else:
                        os.remove(path)
                os.rename(temp_dir, path)
            except Exception:
                if os.path.exists(temp_dir):
                    shutil.rmtree(temp_dir)
                raise


def store_is_git(cli):
    """True when the store is the top level of its own Git repository.

    A plain directory below a code repository is not an independent store.
    Treating it as one would make store writes commit the code repository and
    move its default branch, invalidating review patch snapshots.
    """
    res = cli._run_git(["rev-parse", "--show-toplevel"], cwd=cli.tasks_path)
    if res.returncode != 0:
        return False
    top_level = os.path.realpath(res.stdout.strip())
    return top_level == os.path.realpath(cli.tasks_path)


def _stageable(cli, path):
    """Relative path if git will accept it as an add pathspec, else None.

    A path that is neither on disk nor in the index is rejected by git, which
    would abort the whole store write.
    """
    rel = os.path.relpath(path, cli.tasks_path)
    if os.path.exists(path):
        return rel
    tracked = cli._run_git(["ls-files", "--error-unmatch", rel], cwd=cli.tasks_path)
    return rel if tracked.returncode == 0 else None


def _patch_name(file_path):
    """Store filename of the patch holding one file's diff."""
    return f"{file_path.replace(os.sep, '_')}.patch"


def _is_index_lock_contention(result):
    """True only when Git failed because another process holds index.lock."""
    detail = (result.stderr or "").lower()
    return (
        "unable to create" in detail
        and "index.lock" in detail
        and "file exists" in detail
    )


def _run_git_with_index_lock_retry(cli, args, cwd):
    """Retry a Git write while another process transiently owns index.lock.

    The limit counts attempts, not elapsed time. The store lock is acquired
    before this helper, so waiting for that lock cannot consume retry attempts.
    """
    for attempt in range(INDEX_LOCK_RETRIES):
        result = cli._run_git(args, cwd=cwd)
        if result.returncode == 0 or not _is_index_lock_contention(result):
            return result
        if attempt < INDEX_LOCK_RETRIES - 1:
            time.sleep(INDEX_LOCK_RETRY_DELAY)
    return result


def commit_task_paths(cli, task_filepath, message, *extra_paths):
    """Stage and commit only these task paths in the shared store.

    The store is one git repo shared by every agent, so 'add --all' would commit
    other tasks' uncommitted records under our message. A failing add or commit
    must be fatal: a silent failure writes to disk but never to the record.
    extra_paths covers the rest of a move: the old state folder, recorded as a
    deletion, and any sibling artifact of the task record.
    """
    if not store_is_git(cli):
        return
    # Every store mutation funnels here, so this is the single place the
    # store-wide lock is taken; inner mutations pass through re-entrantly.
    with store_lock(cli):
        paths = [
            (p, s)
            for p, s in ((p, _stageable(cli, p)) for p in (task_filepath, *extra_paths))
            if s
        ]
        if not paths:
            return

        tracked = [
            spec
            for path, spec in paths
            if cli._run_git(
                ["ls-files", "--error-unmatch", spec], cwd=cli.tasks_path
            ).returncode
            == 0
        ]
        existing = [spec for path, spec in paths if os.path.exists(path)]
        ignored = {
            spec
            for spec in existing
            if cli._run_git(
                ["check-ignore", "--no-index", "--quiet", spec], cwd=cli.tasks_path
            ).returncode
            == 0
        }
        addable = [
            spec for spec in existing if spec not in ignored or spec not in tracked
        ]

        # Tracked ignored paths must be staged with -u so their legacy deletions
        # are recorded without force-adding unrelated ignored content.
        if tracked:
            add = _run_git_with_index_lock_retry(
                cli, ["add", "-u", "--", *tracked], cli.tasks_path
            )
            if add.returncode != 0:
                cli.error(
                    "STORE_WRITE_FAIL",
                    message=message,
                    detail=(add.stderr or "").strip() or "git add -u failed",
                )
        if addable:
            add = _run_git_with_index_lock_retry(
                cli, ["add", "--", *addable], cli.tasks_path
            )
            if add.returncode != 0:
                cli.error(
                    "STORE_WRITE_FAIL",
                    message=message,
                    detail=(add.stderr or "").strip() or "git add failed",
                )
        commit = _run_git_with_index_lock_retry(
            cli,
            ["commit", "--allow-empty", "-m", message],
            cli.tasks_path,
        )
        if commit.returncode != 0:
            cli.error(
                "STORE_WRITE_FAIL",
                message=message,
                detail=(commit.stderr or "").strip() or "git commit failed",
            )


def sync_task_content(cli, filepath, task, is_final=False) -> bool:
    """Sync task metadata with current branch commits, notes and store changes."""
    from .constants import CURRENT_TASK_FILENAME

    if not filepath:
        return False
    filepath_str = str(filepath)
    branch = task.metadata["Br"]
    updated = False
    main_root = cli.context.main_repo_root
    default_branch = cli.git.get_default_branch()
    if default_branch:
        res = cli._run_git(
            ["log", branch, f"^{default_branch}", "--oneline"], cwd=main_root
        )
        commits = res.stdout.strip() if res.returncode == 0 else ""
        if commits:
            task.parts["commits"] = commits
            updated = True
    dump_path = os.path.join(filepath_str, CURRENT_TASK_FILENAME)
    if os.path.exists(dump_path):
        dump = FM.load(dump_path)
        if dump.parts.get("content"):
            task.parts["notes"] = dump.parts["content"]
            updated = True
    # The task record lives in the shared store, which the main repo ignores, so
    # pending changes are detected in the store repo and part files are read
    # straight off disk instead of diffed against the main repo.
    rel_task_dir = os.path.relpath(filepath_str, cli.tasks_path)
    if store_is_git(cli):
        res_status = cli._run_git(
            ["status", "--porcelain", "--", rel_task_dir], cwd=cli.tasks_path
        )
        if res_status.returncode != 0:
            cli.error(
                "STORE_WRITE_FAIL",
                message="inspect task record",
                detail=(res_status.stderr or "").strip() or "git status failed",
            )
        if res_status.stdout.strip():
            updated = True
    if os.path.isdir(filepath_str):
        for entry in sorted(os.listdir(filepath_str)):
            if not entry.endswith(".md") or entry == CURRENT_TASK_FILENAME:
                continue
            try:
                with open(
                    os.path.join(filepath_str, entry), "r", encoding="utf-8"
                ) as f:
                    content = f.read()
            except OSError:
                continue
            part_name = entry[:-3]
            if task.parts.get(part_name) != content:
                task.parts[part_name] = content
                updated = True
    return updated


def perform_move(cli, task, current_state, new_status, filepath):
    """Execute the physical move of a task record on disk."""
    from .constants import STATE_FOLDERS
    from .file_manager import FM

    if not filepath:
        cli.error("INVALID_TASK_PATH")
    filepath_str = str(filepath)
    with store_lock(cli):
        sync_task_content(cli, filepath_str, task, is_final=new_status == "ARCHIVED")
        original_state = task.metadata.get("St")
        task.metadata["St"] = new_status
        FM.dump(task, filepath_str)
        try:
            fname = os.path.basename(filepath_str)
            new_filepath = os.path.join(
                cli.tasks_path, STATE_FOLDERS[new_status], fname
            )
            if filepath_str != new_filepath:
                atomic_write(new_filepath, task, fm=FM)
                if os.path.exists(filepath_str):
                    if os.path.isdir(filepath_str):
                        shutil.rmtree(filepath_str)
                    else:
                        os.remove(filepath_str)
            else:
                atomic_write(new_filepath, task, fm=FM)
            cli._append_log(new_filepath, f"{current_state}->{new_status}")
        except Exception:
            if os.path.exists(filepath_str):
                if original_state is None:
                    task.metadata.pop("St", None)
                else:
                    task.metadata["St"] = original_state
                FM.dump(task, filepath_str)
            raise
    return task


def has_path(start_id: str, target_id: str, tasks_path: str, fm, visited=None) -> bool:
    """Check if there's a path from start_id to target_id via BlockedBy links."""
    import json

    from .constants import STATE_FOLDERS

    if visited is None:
        visited = set()
    if start_id in visited:
        return False
    visited.add(start_id)
    task_file = None
    for state_folder in STATE_FOLDERS.values():
        state_path = os.path.join(tasks_path, state_folder)
        if not os.path.exists(state_path):
            continue
        for task_dir in os.listdir(state_path):
            task_dir_path = os.path.join(state_path, task_dir)
            if not os.path.isdir(task_dir_path):
                continue
            meta_file = os.path.join(task_dir_path, "meta.json")
            if os.path.exists(meta_file):
                try:
                    with open(meta_file, "r") as f:
                        meta = json.load(f)
                    if str(meta.get("Id")) == str(start_id):
                        task_file = task_dir_path
                        break
                except (OSError, json.JSONDecodeError):
                    pass
        if task_file:
            break
    if not task_file:
        return False
    try:
        task = fm.load(task_file)
        bl = task.metadata.get("Bl", [])
        if not isinstance(bl, list):
            bl = []
        for blocker_dir in bl:
            blocker_id = (
                blocker_dir.split("-")[0] if "-" in blocker_dir else blocker_dir
            )
            if str(blocker_id) == str(target_id):
                return True
            if has_path(blocker_id, target_id, tasks_path, fm, visited):
                return True
    except Exception:  # noqa: BLE001, S110
        pass
    return False
