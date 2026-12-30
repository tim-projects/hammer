import os
import re
from datetime import datetime, timezone

from ..constants import STATE_FOLDERS, TASK_TYPES
from ..file_manager import FM
from ..models import Task
from ..task_id_allocator import allocate_task_id
from ..utils import (
    derive_task_folder,
    derive_task_id,
    resolve_content,
    store_is_git,
    store_lock,
)
from ..version import RECORD_VERSION, RECORD_VERSION_KEY
from ..workflows import workflow_metadata


def run(
    cli,
    title,
    task_type="task",
    priority=None,
    parent=None,
    story=None,
    tech=None,
    criteria=None,
    plan=None,
    repro=None,
    branch=False,
):
    """Execution logic for 'tasks create'."""
    if task_type == "bug":
        task_type = "issue"

    title = title.strip()
    if len(title) < 10:
        cli.error("TITLE_TOO_VAGUE")

    if task_type not in TASK_TYPES:
        cli.error("INVALID_TASK_TYPE", task_type=task_type)

    if branch:
        cli.log(
            "Note: --branch flag is ignored; branch names are auto-generated from title."
        )

    # Bulk submission: any long-form flag may name a file instead of a string.
    story = resolve_content(cli, story)
    tech = resolve_content(cli, tech)
    criteria = resolve_content(cli, criteria, lines=True)
    plan = resolve_content(cli, plan, lines=True)
    repro = resolve_content(cli, repro, lines=True)

    missing = []
    if not story:
        missing.append("--story")
    if not tech:
        missing.append("--tech")
    if not criteria:
        missing.append("--criteria")
    if not plan:
        missing.append("--plan")
    if task_type == "issue" and not repro:
        missing.append("--repro")

    if missing:
        cli.next_step(
            "MISSING_PARTS",
            missing_parts=", ".join(missing),
            issue_repro=" --repro <repro>" if task_type == "issue" else "",
        )

    MIN_LEN = 15
    too_short = []
    story_str = story if isinstance(story, str) else " ".join(story) if story else ""
    tech_str = tech if isinstance(tech, str) else " ".join(tech) if tech else ""

    if story and len(story_str.strip()) < MIN_LEN:
        too_short.append(f"--story (min {MIN_LEN} chars)")
    if tech and len(tech_str.strip()) < MIN_LEN:
        too_short.append(f"--tech (min {MIN_LEN} chars)")
    if criteria:
        crit_str = " ".join(criteria) if isinstance(criteria, list) else criteria
        if len(crit_str.strip()) < MIN_LEN:
            too_short.append(f"--criteria (min {MIN_LEN} chars)")
    if plan:
        plan_str = " ".join(plan) if isinstance(plan, list) else plan
        if len(plan_str.strip()) < MIN_LEN:
            too_short.append(f"--plan (min {MIN_LEN} chars)")
    if task_type == "issue" and repro:
        repro_str = " ".join(repro) if isinstance(repro, list) else repro
        if len(repro_str.strip()) < MIN_LEN:
            too_short.append(f"--repro (min {MIN_LEN} chars)")

    if too_short:
        cli.next_step("TOO_SHORT", too_short=", ".join(too_short))

    if priority is not None:
        try:
            p = int(priority)
            if not (1 <= p <= 9):
                raise ValueError()
        except (ValueError, TypeError):
            cli.error("PRIORITY_INVALID")

    with store_lock(cli):
        return _create_locked(
            cli,
            title,
            task_type,
            priority,
            parent,
            story,
            tech,
            criteria,
            plan,
            repro,
        )


def _create_locked(
    cli,
    title,
    task_type,
    priority,
    parent,
    story,
    tech,
    criteria,
    plan,
    repro,
):
    """Allocate and write the parent and paired child under one store lock."""
    allocated_ids = allocate_task_id(cli, 1 if task_type == "epic" else 2)
    numeric_id = allocated_ids[0]
    pair_numeric_id = allocated_ids[1] if len(allocated_ids) > 1 else None
    task_id = derive_task_id(numeric_id, task_type, title)
    task_folder = derive_task_folder(numeric_id, task_type, title)
    task_dir = os.path.join(cli.tasks_path, STATE_FOLDERS["BACKLOG"], task_folder)

    if cli.find_task(task_folder)[0]:
        cli.error("TASK_EXISTS", task_id=task_folder)

    for state, folder in STATE_FOLDERS.items():
        fp = os.path.join(cli.tasks_path, folder)
        if not os.path.exists(fp):
            continue
        for item in os.listdir(fp):
            if item == ".gitkeep":
                continue
            path = os.path.join(fp, item)
            try:
                existing = FM.load(path)
            except Exception:  # noqa: BLE001, S112
                continue
            if existing.metadata.get("Id") == numeric_id:
                cli.error("TASK_ID_EXISTS", numeric_id=numeric_id, state=state)

    parent_id = None
    if parent:
        parent_path, _ = cli.find_task(parent)
        if not parent_path:
            cli.error("PARENT_NOT_FOUND", parent=parent)
        parent_task = FM.load(parent_path)
        parent_id = parent_task.metadata.get("Id")

    task = Task(
        metadata={
            "Id": numeric_id,
            "Ti": title,
            "Ty": task_type,
            "Cr": datetime.now().strftime("%y%m%d %H:%M"),  # noqa: DTZ005
            "Bl": [],
            "Pr": priority or (1 if task_type == "issue" else 2),
            "Br": task_id,
            "Pt": parent_id,
            RECORD_VERSION_KEY: RECORD_VERSION,
            **workflow_metadata(task_type),
        },
        parts={
            "story": story or "",
            "tech": tech or "",
            "criteria": (
                "\n".join(
                    c if re.match(r"^\s*- \[( |x)\] ", c) else f"- [ ] {c}"
                    for c in criteria
                )
                if isinstance(criteria, list)
                else f"{criteria}"
            )
            if criteria
            else "",
            "plan": (
                "\n".join(f"{i}. {p}" for i, p in enumerate(plan, 1))
                if isinstance(plan, list)
                else f"1. {plan}"
            )
            if plan
            else "",
            "repro": (
                "\n".join(f"{i}. {r}" for i, r in enumerate(repro, 1))
                if isinstance(repro, list)
                else f"1. {repro}"
            )
            if repro
            else None,
        },
    )

    try:
        cli._atomic_write(task_dir, task)
        cli._append_log(task_dir, "Cr")
        # Force add in case .gitignore ignores .md files
        if store_is_git(cli):
            try:
                cli._run_git(
                    ["add", "-f", os.path.relpath(task_dir, cli.tasks_path)],
                    cwd=cli.tasks_path,
                )
            except Exception:  # noqa: BLE001
                cli._run_git(
                    ["add", os.path.relpath(task_dir, cli.tasks_path)],
                    cwd=cli.tasks_path,
                )
            cli._run_git(
                ["commit", "--allow-empty", "-m", f"Add {task_type}: {title}"],
                cwd=cli.tasks_path,
            )

        current_branch = cli._run_git(
            ["rev-parse", "--abbrev-ref", "HEAD"]
        ).stdout.strip()
        cli.log(f"Created: [{numeric_id}] {task_type} | {title}")
        cli.log(f"Planned branch: {task_id}")
        cli.log(
            "The worktree will be created when the task enters PROGRESSING "
            "or when 'tasks mount' is requested."
        )

        response_data = {
            "id": numeric_id,
            "task_id": task_id,
            "title": title,
            "file": task_folder,
            "type": task_type,
            # A dev store lives outside the repo the CLI acts on, so a
            # repo-relative path would point nowhere: absolute there.
            "path": task_dir if cli.dev else os.path.relpath(task_dir, cli.root),
            "branch": task_id,
            "worktree": None,
            "current_branch": current_branch,
        }
        if pair_numeric_id is None:
            cli.log(
                f"💡 HINT: Populate the task in full and then do 'hammer tasks move {numeric_id} READY'"
            )
            cli.finish(response_data)
            return

        pair_title = f"Write user tests for {numeric_id}: {title}"
        pair_task_id = derive_task_id(pair_numeric_id, "task", pair_title)
        pair_task_folder = derive_task_folder(pair_numeric_id, "task", pair_title)
        pair_task_dir = os.path.join(
            cli.tasks_path, STATE_FOLDERS["BACKLOG"], pair_task_folder
        )

        if cli.find_task(pair_task_folder)[0]:
            cli.error("TASK_EXISTS", task_id=pair_task_folder)

        for state, folder in STATE_FOLDERS.items():
            fp = os.path.join(cli.tasks_path, folder)
            if not os.path.exists(fp):
                continue
            for item in os.listdir(fp):
                if item == ".gitkeep":
                    continue
                path = os.path.join(fp, item)
                try:
                    existing_task = FM.load(path)
                except Exception:  # noqa: BLE001, S112
                    continue
                if existing_task.metadata.get("Id") == pair_numeric_id:
                    cli.error("TASK_ID_EXISTS", numeric_id=pair_numeric_id, state=state)

        pair_task = Task(
            metadata={
                "Id": pair_numeric_id,
                "Ti": pair_title,
                "Ty": "task",
                "Cr": datetime.now(timezone.utc).strftime("%y%m%d %H:%M"),
                "Bl": [],
                "Pr": priority or 2,
                "Br": pair_task_id,
                "Pt": numeric_id,
                RECORD_VERSION_KEY: RECORD_VERSION,
                **workflow_metadata("task"),
            },
            parts={
                "story": story or "",
                "tech": tech or "",
                "criteria": (
                    "\n".join(
                        c if re.match(r"^\s*- \[( |x)\] ", c) else f"- [ ] {c}"
                        for c in criteria
                    )
                    if isinstance(criteria, list)
                    else f"{criteria}"
                )
                if criteria
                else "",
                "plan": (
                    "\n".join(f"{i}. {p}" for i, p in enumerate(plan, 1))
                    if isinstance(plan, list)
                    else f"1. {plan}"
                )
                if plan
                else "",
                "repro": None,
            },
        )

        cli._atomic_write(pair_task_dir, pair_task)
        cli._append_log(pair_task_dir, "Cr")
        if store_is_git(cli):
            cli._run_git(
                ["add", os.path.relpath(pair_task_dir, cli.tasks_path)],
                cwd=cli.tasks_path,
            )
            cli._run_git(
                ["commit", "--allow-empty", "-m", f"Add task: {pair_title}"],
                cwd=cli.tasks_path,
            )

        cli.log(f"Created: [{pair_numeric_id}] task | {pair_title}")
        cli.log(f"Planned branch: {pair_task_id}")
        cli.log(
            "The worktree will be created when the task enters PROGRESSING "
            "or when 'tasks mount' is requested."
        )

        cli.log(
            f"💡 HINT: Populate the task in full and then do 'hammer tasks move {numeric_id} READY'"
        )

        cli.finish(response_data)
    except Exception as e:  # noqa: BLE001
        cli.error("INTERNAL_ERROR", detail=str(e))
