import os
import shutil
from datetime import datetime

from ..cli_errors import (
    PipelineBranchMissing,
    PipelineDirtyTarget,
    PipelineDirtyWorktree,
    PipelineGuardRejected,
    PipelineMergeConflict,
    PipelinePushError,
)
from ..constants import AUTO_CLEANUP_GRACE_PERIOD_SECONDS, STATE_FOLDERS
from ..file_manager import FM
from ..move_recovery import (
    abort_move_transaction,
    complete_move_transaction,
    start_move_transaction,
    sync_directory,
    update_move_transaction,
)
from ..pipeline import PipelineError
from ..review_paths import review_audit_path, review_patch_dir
from ..utils import commit_task_paths, parse_filename, perform_move, store_lock
from ..watch import notify_task_transition


def run(cli, filename, new_status=None, yes=False, force=False):
    """Execution logic for 'tasks move'."""
    filepath, current_state = cli.find_task(filename)
    if not filepath:
        cli.error("TASK_NOT_FOUND", filename=filename)

    task = FM.load(filepath)

    # 1. Derive target status if not provided
    if not new_status:
        new_status = cli.git.get_next_logical_state(current_state)
        if not new_status:
            cli.log(f"Task {filename} is already in terminal state {current_state}.")
            return

        if current_state == "DONE" and new_status == "ARCHIVED":
            cli.log(
                f"Task {filename} is DONE. Automatic archiving is handled after the "
                f"{AUTO_CLEANUP_GRACE_PERIOD_SECONDS // (24 * 3600)}-day grace period."
            )
            cli.finish(
                {
                    "id": task.metadata.get("Id", filename),
                    "status": current_state,
                }
            )
            return

    # 2. Support comma-separated state chains
    if isinstance(new_status, str) and "," in new_status:
        states = [s.strip().upper() for s in new_status.split(",") if s.strip()]
        if "ARCHIVED" in states:
            cli.error(
                "MANUAL_ARCHIVE_FORBIDDEN",
                task_id=task.metadata.get("Id", filename),
                grace_period_days=AUTO_CLEANUP_GRACE_PERIOD_SECONDS // (24 * 3600),
            )
        for state in states:
            try:
                success = move_logic(cli, filename, state, yes=yes, force=force)
            except Exception as e:  # noqa: BLE001
                cli.error("INTERNAL_ERROR", detail=str(e))
            if not success:
                return
        _, final_state = cli.find_task(filename)
        fname = os.path.basename(filepath)
        task_id_num = task.metadata.get("Id", "")
        title = task.metadata.get("Ti", "")
        tt, _ = parse_filename(fname)
        tt = task.metadata.get("Ty") or tt
        cli.log(f"Moved: [{task_id_num}] {tt} | {title} -> {final_state}")
        cli.finish(
            {
                "id": task_id_num,
                "status": final_state,
            }
        )
        return

    # 3. Execute transition atomically
    # Perform physical move and run ALL enter/exit hooks
    if isinstance(new_status, str) and new_status.upper() == "ARCHIVED":
        cli.error(
            "MANUAL_ARCHIVE_FORBIDDEN",
            task_id=task.metadata.get("Id", filename),
            grace_period_days=AUTO_CLEANUP_GRACE_PERIOD_SECONDS // (24 * 3600),
        )
    success = move_logic(cli, filename, new_status, yes=yes, force=force)

    # 4. If everything succeeded, perform success reporting only now
    if success:
        fname = os.path.basename(filepath)
        task_id_num = task.metadata.get("Id", "")
        title = task.metadata.get("Ti", "")
        tt, _ = parse_filename(fname)
        tt = task.metadata.get("Ty") or tt

        cli.log(f"Moved: [{task_id_num}] {tt} | {title} -> {new_status}")
        cli.finish(
            {
                "id": task_id_num,
                "status": new_status,
            }
        )


def move_logic(cli, filename, new_status, force=False, yes=False, sync=True):
    """Internal move logic with pipeline gate enforcement."""
    new_status = new_status.upper()
    filepath, current_state = cli.find_task(filename)
    if not filepath:
        cli.error("TASK_NOT_FOUND", filename=filename)

    if current_state == new_status:
        cli.log(f"You are already on {new_status}")
        return False

    filepath_str = str(filepath)
    task = FM.load(filepath_str)
    task_type, _ = parse_filename(os.path.basename(filepath_str))
    task_type = task.metadata.get("Ty") or task_type
    try:
        allowed_transitions = cli.pipeline.get_allowed_transitions_for_task(task)
    except PipelineError as exc:
        cli.error("INVALID_WORKFLOW", detail=exc.kwargs.get("detail", str(exc)))
        return False

    if force and current_state == "PR" and new_status == "PROVISIONING":
        try:
            cli.pipeline.validate_pr_approval(cli, task, filepath_str)
        except PipelineError as exc:
            cli.next_step(exc.code, **exc.kwargs)
            raise

    if current_state == "PR" and new_status == "PROVISIONING":
        try:
            cli.pipeline.validate_pr_exit(cli, task, filepath_str)
        except PipelineError as exc:
            cli.next_step(exc.code, **exc.kwargs)
            raise

    if current_state == "PR" and new_status == "PROVISIONING":
        pr_ref = f"{task.metadata.get('Id')}-PR"
        if not cli.git.provision_merge_is_current(pr_ref):
            try:
                cli.git.merge_pr_into_provisioning(pr_ref)
            except PipelineDirtyWorktree as e:
                cli.error(
                    "DIRTY_WORKTREE",
                    task_id=e.task_id,
                    paths=", ".join(e.paths),
                    hint="Commit the changes with './hammer repo commit \"<message>\"', then retry.",
                )
                return False
            except PipelineDirtyTarget as e:
                cli.error(
                    "LOCAL_CHANGES_PRESENT",
                    branch=e.branch,
                    paths=", ".join(e.paths),
                    hint="Commit or stash the tracked changes in the target worktree, then retry.",
                )
                return False

    if not force:
        if new_status in ("DONE", "ARCHIVED") and not cli.git.get_default_branch():
            cli.error(
                "NO_DEFAULT_BRANCH",
                task_id=task.metadata.get("Id", "unknown"),
                hint="Create a default branch before promoting the task.",
            )
        if new_status not in allowed_transitions.get(current_state, []):
            next_valid = cli.git.get_next_logical_state(current_state) or "PROGRESSING"
            cli.error(
                "FORBIDDEN_TRANSITION",
                from_state=current_state,
                to_state=new_status,
                task_id=os.path.basename(filepath_str).split("-")[0],
                next_valid_state=next_valid,
            )

        try:
            cli._validate_pipeline_gate(task, new_status, filepath_str)
        except PipelineError as e:
            # Handle audit failures: move back to PROGRESSING and instruct user
            if e.code in [
                "AUDIT_MISSING",
                "AUDIT_PATCH_MISSING",
                "PROOF_MISSING",
                "HASH_MISSING",
                "AUDIT_MISMATCH",
                "INTEGRITY_MISMATCH",
            ]:
                cli.log(f"Audit failed: {e.code}. Moving task back to PROGRESSING.")
                perform_move(cli, task, current_state, "PROGRESSING", filepath_str)
                cli.error(
                    "AUDIT_FAILURE",
                    hint_code="AUDIT_FAILURE",
                    audit_code=e.code,
                    task_id=str(task.metadata.get("Id", "unknown")),
                )
            else:
                raise

    # 1. Run Exit Hooks (Pre-move checks and actions)
    cli.hook_registry.run_exit_hooks(
        cli, task, current_state, new_status, filepath_str, force=force
    )

    # Archived check: Enforce worktree branch merge to main
    if not force and new_status == "ARCHIVED":
        branch = task.metadata["Br"]
        if not cli.git.is_merged(branch):
            cli.error("BRANCH_NOT_MERGED", branch=branch)

    # Perform Git Merge if applicable
    # Force bypasses the whole git transition, so a later non-forced promotion
    # would fail STAGE_REF_NOT_MERGED: the task-local stage refs never existed.
    # Create them here, best-effort, so --force only bypasses the conflict
    # checks. The non-forced path already creates them through promote_task.
    if sync and force and new_status in ("TESTING", "STAGING", "PR"):
        try:
            task_id = str(task.metadata.get("Id"))
            branch = task.metadata.get("Br")
            wt_path = cli.git.worktrees.get_worktree_path(task_id)
            if wt_path and os.path.exists(wt_path):
                stage_order = {
                    "TESTING": ["TESTING"],
                    "STAGING": ["TESTING", "STAGING"],
                    "PR": ["TESTING", "STAGING", "PR"],
                }.get(new_status)
                if stage_order:
                    cli.git._create_stage_refs(
                        task_id, branch, wt_path, stage_order, new_status
                    )
        except Exception as e:  # noqa: BLE001
            cli.log(f"Warning: Stage ref creation skipped under --force: {e}")

    if sync and not force:
        try:
            cli._git_merge_transition(task, new_status, yes=yes)
        except PipelineMergeConflict as e:
            task_id = str(task.metadata.get("Id", "unknown"))
            cli.error(
                "MERGE_CONFLICT",
                branch=e.branch,
                default=e.default,
                task_id=task_id,
                paths=", ".join(e.paths) if e.paths else "unknown",
            )
            return False
        except PipelineDirtyTarget as e:
            cli.error(
                "LOCAL_CHANGES_PRESENT",
                branch=e.branch,
                paths=", ".join(e.paths),
                hint="Commit or stash the tracked changes, then retry.",
            )
            return False
        except PipelineDirtyWorktree as e:
            cli.error(
                "DIRTY_WORKTREE",
                task_id=e.task_id,
                paths=", ".join(e.paths),
                hint="Commit the changes with './hammer repo commit \"<message>\"', then retry.",
            )
            return False
        except PipelineBranchMissing as e:
            cli.error(
                "PIPELINE_BRANCH_MISSING",
                branch=e.branch,
                hint=f"Recreate '{e.branch}' from its upstream pipeline branch, then retry.",
            )
            return False
        except PipelinePushError as e:
            cli.error("PIPELINE_PUSH_FAILED", branch=e.branch, stderr=e.stderr)
            return False
        except PipelineGuardRejected as e:
            cli.error(
                e.code,
                branch=e.branch,
                task_id=e.task_id,
                detail=e.detail,
            )
            return False
    elif sync:
        cli.log("Warning: --force skips conflict checks; stage refs were created.")

    # 2. Final Execution (Atomic staged transition)
    staging_path = os.path.join(cli.tasks_path, ".ops", "staging")
    os.makedirs(staging_path, exist_ok=True)
    staged_task_path = os.path.join(staging_path, os.path.basename(filepath_str))

    with store_lock(cli):
        original_state = FM.load(filepath_str).metadata.get("St")
        source_task = None
        transaction = start_move_transaction(
            cli,
            os.path.basename(filepath_str),
            current_state,
            new_status,
            original_state,
        )
        try:
            # Both records declare the destination state while the move is in
            # flight, so readers can reject the stale source copy deterministically.
            source_task = FM.load(filepath_str)
            source_task.metadata["St"] = new_status
            FM.dump(source_task, filepath_str)

            # Stage: Physically move/copy the task directory
            if os.path.exists(staged_task_path):
                shutil.rmtree(staged_task_path)
            shutil.copytree(filepath_str, staged_task_path, dirs_exist_ok=True)

            # Validate: Re-load task from staged path and run enter hooks
            new_task = FM.load(staged_task_path)
            new_task.metadata["St"] = new_status
            new_filepath = os.path.join(
                cli.tasks_path,
                STATE_FOLDERS[new_status],
                os.path.basename(filepath_str),
            )

            # Run Enter Hooks (Post-move actions)
            # Enter hooks run even under --force, so expose the force flag for
            # GuardRecordHook (forced-bypass recorder).
            cli._last_move_force = force
            cli.hook_registry.run_enter_hooks(
                cli, new_task, current_state, new_status, staged_task_path
            )
            new_task.metadata["St"] = new_status
            FM.dump(new_task, staged_task_path)

            # Publish through a durable transaction. A process termination after
            # the destination rename is recovered by completing source cleanup;
            # a termination before publication is recovered by restoring source.
            update_move_transaction(cli, transaction, "publishing")
            os.makedirs(os.path.dirname(new_filepath), exist_ok=True)
            if os.path.exists(new_filepath):
                shutil.copytree(
                    new_filepath, transaction["publish"], dirs_exist_ok=True
                )
                for item in os.listdir(staged_task_path):
                    src = os.path.join(staged_task_path, item)
                    dst = os.path.join(transaction["publish"], item)
                    if os.path.isdir(src):
                        shutil.copytree(src, dst, dirs_exist_ok=True)
                    else:
                        shutil.copy2(src, dst)
                shutil.rmtree(staged_task_path)
                os.rename(new_filepath, transaction["backup"])
                sync_directory(os.path.dirname(transaction["backup"]))
                os.rename(transaction["publish"], new_filepath)
                sync_directory(os.path.dirname(transaction["publish"]))
            else:
                os.rename(staged_task_path, new_filepath)
            sync_directory(os.path.dirname(new_filepath))
            update_move_transaction(cli, transaction, "published")

            # Cleanup original
            if os.path.exists(filepath_str):
                if os.path.isdir(filepath_str):
                    shutil.rmtree(filepath_str)
                else:
                    os.remove(filepath_str)

            activity_path = os.path.join(new_filepath, "activity.log")
            with open(activity_path, "a", encoding="utf-8") as handle:
                handle.write(
                    f"[{datetime.now().isoformat(sep=' ', timespec='seconds')}] "  # noqa: DTZ005
                    f"{current_state}->{new_status}\n"
                )
            sync_directory(os.path.dirname(filepath_str))
        except BaseException:
            # Cleanup staging on failure, including a hook's expected exit.
            if os.path.exists(staged_task_path):
                shutil.rmtree(staged_task_path)
            abort_move_transaction(cli, transaction)
            if os.path.exists(filepath_str):
                if source_task is None:
                    source_task = FM.load(filepath_str)
                if original_state is None:
                    source_task.metadata.pop("St", None)
                else:
                    source_task.metadata["St"] = original_state
                FM.dump(source_task, filepath_str)
            raise

        # Commit every path this move touches: the store is shared by every agent, so
        # a store-wide add would commit their pending work under this move's message.
        # The old state folder is recorded as deleted, the .ops staging copy (which
        # legacy store-wide adds committed) too, and the task's audit sibling, which
        # 'tasks audit' writes into review/ and which must not stay pending for
        # someone else's commit to sweep up.
        audit_sibling = review_audit_path(cli, new_filepath)
        # The move's own enter hooks rewrite review/<id>/patches: entering PR
        # refreshes the set, entering REVIEW generates it, and a demotion deletes
        # it. Those deletions must land in this move's commit, not sit pending in
        # the shared store for another agent's commit to sweep up.
        patches_dir = review_patch_dir(cli, new_filepath)
        commit_task_paths(
            cli,
            new_filepath,
            f"Mv {os.path.basename(filepath_str)} -> {new_status}",
            filepath_str,
            staged_task_path,
            audit_sibling,
            patches_dir,
        )
        complete_move_transaction(cli, transaction)

    notify_task_transition(cli, task, current_state, new_status)
    return True
