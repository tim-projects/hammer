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

    # 2. Ask Git for the merged set once instead of running an ancestry check
    # for every local branch.
    merged_branches = set(
        cli.git.run(
            ["branch", "--merged", default_branch, "--format", "%(refname:short)"],
            cwd=cli.context.main_repo_root,
        )
        .stdout.strip()
        .splitlines()
    )
    protected_branches = {default_branch, "staging", "testing", "provisioning"}

    # Remove merged worktrees before their branches. Git refuses to delete a
    # checked-out branch, and a non-forced worktree removal protects dirty work.
    worktrees = cli.git.worktrees.list_worktrees()
    for wt in worktrees:
        branch = wt.get("branch")
        if not branch or branch not in merged_branches:
            continue
        if branch in protected_branches:
            continue
        if dry_run:
            cli.console("worktree", "would_remove", branch)
        else:
            removed = cli.git.worktrees.remove_task_worktree(
                wt["task_id"],
                force=False,
                delete_branch=False,
                worktree=wt,
            )
            if removed:
                cli.console("worktree", "removed", branch)

    # 3. Delete merged branches only after their worktrees are gone, and only
    # report branches Git actually deleted.
    for branch in sorted(merged_branches):
        if branch in protected_branches:
            continue
        if dry_run:
            cleaned.append(branch)
            continue
        result = cli.git.run(["branch", "-d", branch], cwd=cli.context.main_repo_root)
        if result.returncode == 0:
            cleaned.append(branch)

    if not dry_run:
        cli.log(f"Cleaned: {', '.join(cleaned) if cleaned else 'nothing'}")
    cli.finish(
        {
            "cleaned": cleaned,
            "archived": archived,
            "count": len(cleaned) + len(archived),
        }
    )
