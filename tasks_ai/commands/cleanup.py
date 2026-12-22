from ..store_inventory import inventory_store


def run(cli, dry_run=False, yes=False):
    """Execution logic for 'tasks cleanup' - removes stale worktrees and merged branches."""
    current_branch = cli.git.get_current_branch()
    default_branch = cli.git.get_default_branch()
    if not default_branch:
        cli.error("NO_DEFAULT_BRANCH", current_branch=current_branch)
        return
    if current_branch not in (default_branch, "staging", "testing"):
        if cli.as_json:
            cli.finish(
                {
                    "error": f"Cleanup must be run from {default_branch}, staging, or testing branch. Currently on '{current_branch}'."
                }
            )
        else:
            cli.error(
                "CLEANUP_BRANCH_INVALID",
                default_branch=default_branch,
                current_branch=current_branch,
            )
        return

    invalid_workflows = [
        record.id
        for record in inventory_store(cli.tasks_path).records
        if "INVALID_WORKFLOW" in record.codes
    ]
    if invalid_workflows:
        cli.error(
            "INVALID_WORKFLOW",
            detail=f"invalid workflow metadata on task IDs {invalid_workflows}",
        )
        return

    main_sha = cli.git.run(["rev-parse", default_branch]).stdout.strip()
    if not main_sha:
        cli.finish({"cleaned": [], "archived": [], "count": 0})
        return

    cleaned = []
    archived = []

    # 1. Prune stale entries from Git's worktree registry
    pruned = cli.git.worktrees.prune_worktrees()
    for task_id in pruned:
        if dry_run:
            cli.console("worktree", "would_prune", f"task {task_id}")
        else:
            cli.console("worktree", "pruned", f"task {task_id}")
        cleaned.append(f"worktree:{task_id}")

    # 2. Remove worktrees for merged task branches. Active task worktrees are
    # preserved even when their current branch is already in main.
    for wt in cli.git.worktrees.list_worktrees():
        branch = wt.get("branch")
        task_id = wt.get("task_id")
        if not branch or not task_id:
            continue
        if branch in (default_branch, "staging", "testing", "provisioning"):
            continue
        _, task_state = cli.find_task(str(task_id))
        if task_state in (
            "PROGRESSING",
            "TESTING",
            "REVIEW",
            "STAGING",
            "PR",
            "PROVISIONING",
        ):
            continue
        if cli.git.is_merged(branch, default_branch, cwd=cli.context.main_repo_root):
            if dry_run:
                cli.console("worktree", "would_remove", branch)
            else:
                removed = cli.git.worktrees.remove_task_worktree(
                    wt["task_id"], force=False
                )
                if removed:
                    cli.git.worktrees.remove_task_branches(wt["task_id"], force=False)
                    cli.console("worktree", "removed", branch)

    if not dry_run:
        cli.log(f"Cleaned: {', '.join(cleaned) if cleaned else 'nothing'}")
    cli.finish(
        {
            "cleaned": cleaned,
            "archived": archived,
            "count": len(cleaned) + len(archived),
        }
    )
