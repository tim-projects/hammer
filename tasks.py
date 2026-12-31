#!/usr/bin/env python3
import argparse
import sys

from tasks_ai.cli import TasksCLI
from tasks_ai.cli_io import NextStepArgumentParser, configure_sigpipe
from tasks_ai.constants import CLI_TASK_TYPES
from tasks_ai.help_text import get_help_text
from tasks_ai.version import APP_VERSION as __version__

if __name__ == "__main__":
    configure_sigpipe()
    parser = NextStepArgumentParser(
        prog="tasks",
        description="Tasks AI: Agent-optimized, Git-backed task lifecycle manager.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=True,
        epilog=get_help_text(),
    )
    parser.add_argument("--version", action="store_true", help="Show version.")
    parser.add_argument("-j", "--json", action="store_true", help="JSON output.")
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress output (for scripting).",
        default=False,
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        help="Use /tmp/.tasks instead of project tasks (for development).",
    )
    subparsers = parser.add_subparsers(dest="command")
    init_p = subparsers.add_parser("init", help="Initialize tasks worktree.")
    init_p.add_argument(
        "--force",
        action="store_true",
        help="Force reinitialization (deletes existing .tasks if present). DANGEROUS: will lose all task data.",
    )
    subparsers.add_parser(
        "init-hooks", help="Install git hooks into the common hooks dir."
    )
    save_p = subparsers.add_parser(
        "save", help="Save and push .tasks worktree to remote."
    )
    save_p.add_argument(
        "--branch", "-b", default="tasks", help="Remote branch name (default: 'tasks')."
    )
    save_p.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Continue without remote (local-only mode).",
    )
    restore_p = subparsers.add_parser(
        "restore", help="Restore .tasks worktree from remote backup."
    )
    restore_p.add_argument(
        "--branch",
        "-b",
        default="tasks",
        help="Backup branch name to restore from (default: 'tasks').",
    )
    restore_p.add_argument(
        "--force",
        "-f",
        action="store_true",
        help="Force restore even if .tasks already exists (will overwrite). DANGEROUS: may lose local changes.",
    )
    list_p = subparsers.add_parser("list", help="List tasks.")
    list_p.add_argument("--all", action="store_true")
    status_p = subparsers.add_parser(
        "status", help="Report fast normalized board status for agents."
    )
    status_p.add_argument(
        "--all", action="store_true", help="Include every canonical task."
    )
    cur_p = subparsers.add_parser("current", help="Show active task.")
    cur_p.add_argument("filename", help="Task Id (or filename).")
    show_p = subparsers.add_parser(
        "show", help="Show task details or all task .md files and metadata with --all."
    )
    show_p.add_argument(
        "filename",
        nargs="?",
        help="Task Id or filename to show (optional, shows all tasks if omitted).",
    )
    show_p.add_argument(
        "section",
        nargs="?",
        choices=["story", "tech", "criteria", "plan", "repro", "notes", "progress"],
        help="Specific section to show: story, tech, criteria, plan, repro, notes, progress",
    )
    show_p.add_argument(
        "--all",
        action="store_true",
        help="All .md files and metadata of the given task (every task if no Id given; with -j, as JSON).",
    )
    rev_p = subparsers.add_parser(
        "review", help="Read one review patch in full and mark it reviewed."
    )
    rev_p.add_argument("filename", help="Task Id (or filename) in REVIEW.")
    rev_p.add_argument(
        "file",
        nargs="?",
        help="Patch file to read (default: the next patch not yet reviewed).",
    )
    cp_p = subparsers.add_parser("checkpoint", help="Sync commits/notes.")
    cp_p.hammer_voice = True
    cp_p.add_argument("filename", help="Task Id (or filename).")
    lk_p = subparsers.add_parser("link", help="Link tasks (blocker relationship).")
    lk_p.add_argument("filename", help="Task Id (or filename) to block.")
    lk_p.add_argument("blocked_by", help="Task Id (or filename) that is blocking.")
    ul_p = subparsers.add_parser(
        "unlink", help="Unlink tasks (remove blocker relationship)."
    )
    ul_p.add_argument("filename", help="Task Id (or filename) to unblock.")
    ul_p.add_argument("blocked_by", help="Task Id (or filename) that is blocking.")
    un_p = subparsers.add_parser("unarchive", help="Unarchive a task.")
    un_p.add_argument("filename", help="Task Id (or filename).")
    cr_p = subparsers.add_parser("create", help="Create task.")
    cr_p.add_argument("title", help="Task title (min 10 chars).")
    cr_p.add_argument(
        "--type",
        "-t",
        default="task",
        choices=CLI_TASK_TYPES,
        help="Task type: task, code, issue, docs, epic, test, cyber, or goal.",
    )
    cr_p.add_argument("--priority", "-p", type=int, help="Priority (1=highest).")
    cr_p.add_argument(
        "--story", nargs="+", help="User story description, or path to a file."
    )
    cr_p.add_argument(
        "--tech", nargs="+", help="Technical background, or path to a file."
    )
    cr_p.add_argument(
        "--criteria", nargs="+", help="Acceptance criteria (list), or path to a file."
    )
    cr_p.add_argument(
        "--plan", nargs="+", help="Implementation plan (list), or path to a file."
    )
    cr_p.add_argument(
        "--repro",
        nargs="+",
        help="Reproduction steps for issues (list), or path to a file.",
    )
    cr_p.add_argument(
        "--branch",
        action="store_true",
        help="(ignored) Branch name is auto-generated from title.",
    )
    cr_p.add_argument(
        "--parent", help="Parent task id or filename for child tasks in epic workflow."
    )
    aud_p = subparsers.add_parser(
        "audit", help="Generate an audit log after reviewing the patch."
    )
    aud_p.add_argument("id", help="Task ID.")
    mod_p = subparsers.add_parser("modify", help="Update task.")
    mod_p.add_argument("filename", help="Task Id (or filename).")
    mod_p.add_argument(
        "--type",
        "-t",
        choices=CLI_TASK_TYPES,
        help="Task type: task, code, issue, docs, epic, test, cyber, or goal.",
    )
    mod_p.add_argument("--title", help="New title.")
    mod_p.add_argument("--story", help="User story, or path to a file.")
    mod_p.add_argument("--tech", help="Technical background, or path to a file.")
    mod_p.add_argument(
        "--criteria", nargs="+", help="Acceptance criteria, or path to a file."
    )
    mod_p.add_argument(
        "--plan", nargs="+", help="Implementation plan, or path to a file."
    )
    mod_p.add_argument(
        "--repro", nargs="+", help="Reproduction steps, or path to a file."
    )
    mod_p.add_argument("--notes", help="Notes content, or path to a file.")
    mod_p.add_argument(
        "--research", help="Research findings (read-only pass), or path to a file."
    )
    mod_p.add_argument("--progress", help="Progress update.")
    mod_p.add_argument("--findings", help="Findings.")
    mod_p.add_argument("--mitigations", help="Mitigations.")
    mod_p.add_argument(
        "--tests-passed",
        action="store_true",
        default=None,
        help="Mark tests as passed.",
    )
    mod_p.add_argument(
        "--reviewed",
        nargs="?",
        const=True,
        default=None,
        help='Finalize the review with a short summary of what you read; requires every patch reviewed via "tasks review".',
    )
    mod_p.add_argument(
        "--regression-check",
        action="store_true",
        default=None,
        help="Mark regression check as passed (enables STAGING from REVIEW).",
    )
    mod_p.add_argument(
        "--approve",
        action="store_true",
        default=None,
        help="Approve the current PR patch set for promotion to PROVISIONING.",
    )
    mod_p.add_argument("-p", "--priority", type=int, help="Update priority.")
    mv_p = subparsers.add_parser("move", help="Move task.")
    mv_p.add_argument(
        "filename", help="Task Id (or filename). Use numeric Id from 'list' output."
    )
    group = mv_p.add_mutually_exclusive_group(required=False)
    group.add_argument(
        "status",
        nargs="?",
        help="Target state. Pipeline: BACKLOG → READY → PROGRESSING → TESTING → REVIEW → STAGING → PR → PROVISIONING → DONE → ARCHIVED. Use comma-separated for multi-step.",
    )
    group.add_argument("--to", dest="status", help="Alias for target state.")
    mv_p.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Auto-confirm archive (push and delete branch).",
    )
    mv_p.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Bypass exit gates (validation, guard). The bypass is recorded by the post-move hook and surfaces in `guard scan`.",
    )
    del_p = subparsers.add_parser("delete", help="Reject a task for automatic cleanup.")
    del_p.add_argument("filename")
    del_p.add_argument(
        "--confirm", help="Refused: permanent deletion is automation-only."
    )
    mnt_p = subparsers.add_parser("mount", help="Mount (create/open) a task worktree.")
    mnt_p.add_argument("id", help="Task Id.")
    rec_p = subparsers.add_parser(
        "reconcile", help="Scan/clean merged branches (see cleanup)."
    )
    rec_p.add_argument("target", nargs="?")
    rec_p.add_argument("--all", action="store_true", help="Clean up all candidates.")
    rec_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be reconciled without making changes.",
    )
    clean_p = subparsers.add_parser(
        "cleanup",
        help="Clean up merged branches, push to remote, delete local, archive tasks.",
    )
    clean_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be cleaned up without making changes.",
    )
    clean_p.add_argument(
        "-y", "--yes", action="store_true", help="Auto-push and delete branches."
    )
    cfg_p = subparsers.add_parser("config", help="Manage configuration.")
    cfg_p.add_argument(
        "action",
        nargs="?",
        choices=["get", "set", "list", "detect"],
        help="Config action.",
    )
    cfg_p.add_argument("key", nargs="?", help="Config key.")
    cfg_p.add_argument("value", nargs="?", help="Config value.")
    cfg_p.add_argument(
        "--save", action="store_true", help="Save detected config (for detect action)."
    )
    subparsers.add_parser(
        "upgrade", help="Upgrade tasks to latest version (runs install.sh)."
    )
    check_p = subparsers.add_parser("check", help="Run validation checks.")
    check_p.add_argument(
        "check_command",
        nargs="?",
        choices=["lint", "test", "typecheck", "format", "debug", "all"],
        help="Specific check to run.",
    )
    check_p.add_argument("--lint", action="store_true", help="Run linter.")
    check_p.add_argument("--test", action="store_true", help="Run tests.")
    check_p.add_argument("--typecheck", action="store_true", help="Run type checker.")
    check_p.add_argument("--format", action="store_true", help="Run formatter.")
    check_p.add_argument("--debug", action="store_true", help="Run debug check.")
    check_p.add_argument("--all", action="store_true", help="Run all checks.")
    check_p.add_argument("--fix", action="store_true", help="Apply fixes.")
    check_p.add_argument("--force", action="store_true", help="Force checks.")
    undo_p = subparsers.add_parser("undo", help="Undo last operation on a task.")
    undo_p.add_argument("filename", help="Task Id (or filename) to undo.")
    ver_p = subparsers.add_parser(
        "verify", help="Verify task criteria and generate cryptographic audit."
    )
    ver_p.hammer_voice = True
    ver_p.add_argument("id", help="Task Id to verify.")
    ver_p.add_argument(
        "--proof", required=True, help="Evidence for criteria completion."
    )
    doc_p = subparsers.add_parser("doctor", help="Diagnose task data and git state.")
    doc_p.add_argument(
        "--fix",
        nargs="?",
        const=True,
        help="Attempt to fix issues automatically (optionally specify task ID).",
    )
    args = parser.parse_args()
    if args.version:
        print(f"tasks version {__version__}")
        sys.exit(0)
    if not args.command:
        parser.print_help()
        sys.exit(1)
    cli = TasksCLI(
        as_json=args.json,
        command=args.command,
        quiet=args.quiet,
        dev=args.dev,
        yes=getattr(args, "yes", False),
    )
    if args.command == "init":
        cli.init(force=getattr(args, "force", False))
    elif args.command == "init-hooks":
        cli.init_hooks()
    elif args.command == "save":
        cli.save(branch=args.branch)
    elif args.command == "restore":
        cli.restore(branch=args.branch, force=args.force)
    elif args.command == "create":
        cli.create(
            args.title,
            args.type,
            args.priority,
            story=args.story,
            tech=args.tech,
            criteria=args.criteria,
            plan=args.plan,
            repro=args.repro,
            branch=args.branch,
            parent=getattr(args, "parent", None),
        )
    elif args.command == "audit":
        cli.audit(args.id)
    elif args.command == "modify":
        cli.modify(
            args.filename,
            task_type=args.type,
            title=args.title,
            story=args.story,
            tech=args.tech,
            criteria=args.criteria,
            plan=args.plan,
            repro=args.repro,
            research=args.research,
            notes=args.notes,
            progress=args.progress,
            findings=args.findings,
            mitigations=args.mitigations,
            tests_passed=args.tests_passed,
            priority=args.priority,
            regression_check=args.regression_check,
            reviewed=args.reviewed,
            approve=args.approve,
        )
    elif args.command == "move":
        cli.move(
            args.filename,
            args.status,
            yes=args.yes,
            force=getattr(args, "force", False),
        )
    elif args.command == "delete":
        cli.delete(args.filename, confirm=args.confirm)
    elif args.command == "mount":
        cli.mount(args.id)
    elif args.command == "list":
        cli.list(show_all=args.all)
    elif args.command == "status":
        cli.status(show_all=args.all)
    elif args.command == "current":
        cli.current(args.filename)
    elif args.command == "show":
        if args.all:
            cli.show(args.filename, show_all=True)
        elif args.filename:
            cli.show(args.filename, args.section)
        else:
            cli.list(show_all=False)
    elif args.command == "review":
        cli.review(args.filename, args.file)
    elif args.command == "checkpoint":
        cli.checkpoint(args.filename)
    elif args.command == "undo":
        cli.undo(args.filename)
    elif args.command == "link":
        cli.link(args.filename, args.blocked_by)
    elif args.command == "unlink":
        cli.unlink(args.filename, args.blocked_by)
    elif args.command == "reconcile":
        cli.reconcile(args.target, all=args.all, dry_run=args.dry_run)
    elif args.command == "unarchive":
        cli.unarchive(args.filename)
    elif args.command == "cleanup":
        cli.cleanup(dry_run=args.dry_run, yes=args.yes)
    elif args.command == "config":
        cli.config(args.action, args.key, args.value, save=args.save)
    elif args.command == "upgrade":
        cli.upgrade()
    elif args.command == "init-hooks":
        cli.init_hooks()
    elif args.command == "verify":
        cli.verify(args.id, args.proof)
    elif args.command == "doctor":
        cli.doctor(fix=args.fix)
    elif args.command == "check":
        import check

        fix = args.fix
        force = args.force
        checks_to_run = []
        if args.lint:
            checks_to_run.append("lint")
        if args.test:
            checks_to_run.append("test")
        if args.typecheck:
            checks_to_run.append("typecheck")
        if args.format:
            checks_to_run.append("format")
        if args.debug:
            checks_to_run.append("debug")
        if args.all or (not checks_to_run and args.check_command == "all"):
            checks_to_run = ["all"]
        elif args.check_command:
            checks_to_run = [args.check_command]
        exit_code = 0
        for c in checks_to_run:
            if c == "all":
                code = check.run_all(
                    fix=fix, as_json=args.json, dev=args.dev, force=force
                )
            elif c == "debug":
                code = check.run_debug_check(fix=fix, as_json=args.json, dev=args.dev)
            else:
                code = check.run_check(c, fix=fix, as_json=args.json, dev=args.dev)
            if code != 0:
                exit_code = code
        sys.exit(exit_code)
