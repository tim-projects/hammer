Root cause hypothesis: tasks_ai/commands/link.py stores b_name = f2_fname (the on-disk directory name of the blocker task) into the target task's Bl metadata. If a directory name is truncated (e.g. by a filesystem filename-length limit or a create-time truncation), the stored blocker string won't match any existing directory, so find_task cannot resolve it. Alternatively, the truncation may occur at task creation time (tasks_ai/commands/create.py) when generating the directory name.

Need to:
1. Confirm .tasks/done/524-* actual dir name vs 522's Bl entry.
2. Scan all tasks' Bl fields vs actual directory names across all state folders to count mismatches.
3. Determine whether truncation happens at create, link, or move time.
