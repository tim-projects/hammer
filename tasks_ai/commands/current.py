import os

from ..constants import CURRENT_TASK_FILENAME, KEY_MAP
from ..file_manager import FM
from ..utils import parse_filename


def run(cli, filename=None):
    """Execution logic for 'tasks current'."""
    filepath, task = cli.get_active_task(filename)
    if not filepath or not task:
        candidates = cli.processing_candidates()
        cli.next_step(
            "NO_ACTIVE_TASK",
            usage="./hammer tasks current <id>",
            candidates=", ".join(candidates) if candidates else "none",
        )
    filepath_str = str(filepath)
    cli.require_current_record(os.path.basename(filepath_str))
    tn = os.path.basename(filepath_str)
    tt, _ = parse_filename(tn)
    tt = task.metadata.get("Ty") or tt
    br = task.metadata["Br"]
    wt_path = cli.git.worktrees.get_worktree_path(str(task.metadata.get("Id", "")))
    wt_branch = cli.git.worktrees.get_worktree_branch(str(task.metadata.get("Id", "")))
    data = {
        "file": os.path.relpath(filepath_str, cli.root),
        "name": tn,
        "type": tt,
        "branch": br,
        "metadata": {str(KEY_MAP.get(str(k), k)): v for k, v in task.metadata.items()},
        "log_file": os.path.relpath(
            os.path.join(filepath_str, "activity.log"), cli.root
        ),
    }
    data["worktree_path"] = wt_path or br
    data["worktree_branch"] = wt_branch or br
    dp = os.path.join(filepath_str, CURRENT_TASK_FILENAME)
    if os.path.exists(dp):
        d = FM.load(dp)
        data["dump"] = {
            "file": os.path.relpath(dp, cli.root),
            "content": d.parts.get("content", "").strip(),
        }
    if not cli.as_json:
        meta = data["metadata"]
        print(
            f"# TASK: {meta.get('Title', data['name'])}\n- **File**: `{data['file']}`\n- **Type**: {data['type']} | **Branch**: `{data['branch']}`\n- **Worktree**: `{data['worktree_path']}`\n- **Worktree Branch**: `{data['worktree_branch']}`"
        )
        for k, v in data["metadata"].items():
            if k != "Title":
                print(f"- **{k}**: {v}")
        if "dump" in data:
            print(f"\n## Active Progress\n{data['dump']['content']}")
        else:
            print(f"\n## Content\n{task.content}")
    cli.finish(data)
