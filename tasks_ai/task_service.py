import os
import re

from .constants import STATE_FOLDERS
from .file_manager import FM
from .utils import select_task_candidate


class TaskService:
    def __init__(self, cli):
        self.cli = cli

    def find_task(self, name):
        """Find a task by its ID or filename."""
        if name is None:
            return (None, None)
        name = str(name)
        if not name or not self.cli._validate_task_id(name):
            return (None, None)
        task_id = name.rsplit(".", 1)[0]
        matches = []
        for state, folder in STATE_FOLDERS.items():
            state_dir = os.path.join(self.cli.tasks_path, folder)
            if not os.path.exists(state_dir):
                continue
            if task_id.isdigit():
                prefix = f"{task_id}-"
                for item in os.listdir(state_dir):
                    if item.startswith(prefix):
                        path = os.path.join(state_dir, item)
                        if os.path.isdir(path):
                            matches.append((path, state))
            else:
                direct_path = os.path.join(state_dir, task_id)
                if os.path.isdir(direct_path):
                    matches.append((direct_path, state))
        if not matches and not task_id.isdigit():
            # Bl stores the full on-disk dir name; if that dir was later
            # truncated (filename-length limit), the exact name no longer
            # matches any dir. Resolve by the leading numeric id prefix
            # '<bid>-' instead, failing closed on ambiguity.
            bid = re.match(r"^(\d+)", task_id)
            if bid:
                prefix = f"{bid.group(1)}-"
                for state, folder in STATE_FOLDERS.items():
                    state_dir = os.path.join(self.cli.tasks_path, folder)
                    if not os.path.exists(state_dir):
                        continue
                    for item in os.listdir(state_dir):
                        if item.startswith(prefix):
                            path = os.path.join(state_dir, item)
                            if os.path.isdir(path):
                                matches.append((path, state))
                if len(matches) > 1:
                    return (None, None)
        if not matches and task_id.isdigit():
            for state, folder in STATE_FOLDERS.items():
                fp = os.path.join(self.cli.tasks_path, folder)
                if not os.path.exists(fp):
                    continue
                for item in os.listdir(fp):
                    if item == ".gitkeep":
                        continue
                    path = os.path.join(fp, item)
                    if os.path.isdir(path):
                        try:
                            task = FM.load(path)
                            if str(task.metadata.get("Id")) == task_id:
                                matches.append((path, state))
                        except Exception:  # noqa: BLE001, S112
                            continue
        if not matches:
            return (None, None)
        selected = select_task_candidate(matches)
        if selected and self.cli._validate_path(selected[0]):
            task_path, state = selected
            folder_name = os.path.basename(os.path.dirname(task_path))
            if folder_name != STATE_FOLDERS.get(state):
                self.cli.error("INTEGRITY_VIOLATION")
            return selected
        return (None, None)

    def get_active_task(self, filename=None):
        """Find the task for a given filename; without one there is no safe default."""
        if filename:
            filepath, _ = self.find_task(filename)
            if filepath:
                return (filepath, FM.load(filepath))
        return (None, None)

    def processing_candidates(self):
        """Task directories currently in PROGRESSING, for error messages."""
        prog_dir = os.path.join(self.cli.tasks_path, STATE_FOLDERS["PROGRESSING"])
        if not os.path.exists(prog_dir):
            return []
        return sorted(i for i in os.listdir(prog_dir) if i != ".gitkeep")
