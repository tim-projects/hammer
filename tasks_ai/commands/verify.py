import os

from ..review_paths import review_audit_path, review_patch_dir


def run(cli, task_id, proof):
    task_path, state = cli.find_task(task_id)
    if not task_path or state != "REVIEW":
        cli.next_step(
            "REVIEW_STATE_REQUIRED",
            task_id=task_id,
        )
    current_path, _ = cli.find_task(task_id)
    task_folder_name = os.path.basename(current_path)
    patches_dir = review_patch_dir(cli, current_path)
    audit_file = review_audit_path(cli, current_path)
    from ..file_manager import FM

    task = FM.load(task_path)
    has_patch_changes = bool(task.metadata.get("PatchFiles"))

    # Patched tasks require a current audit and hash regardless of
    # RegressionCheck state; only an empty patch set is exempt.
    if has_patch_changes:
        if not os.path.exists(patches_dir) or not os.listdir(patches_dir):
            cli.next_step("AUDIT_PATCH_MISSING", patches_dir=patches_dir)
        if not os.path.exists(audit_file):
            cli.next_step("AUDIT_MISSING", audit_path=audit_file, task_id=task_id)
        from ..audit import verify_audit

        if not verify_audit(task_path, patches_dir, audit_file):
            cli.next_step("AUDIT_MISMATCH", task_id=task_id)
    else:
        cli.log(f"DEBUG: Skipping audit verification for no-patch task {task_id}")

    proof_path = os.path.join(task_path, "verification_proof.log")
    with open(proof_path, "w") as f:
        f.write(proof)

    # Refresh the audit hash whenever audit artifacts exist so a changed proof
    # always yields a current hash at terminal promotion. The no-patch-task
    # exemption is tied to absence of patch changes, not RegressionCheck=PASSED.
    if has_patch_changes and os.path.exists(audit_file):
        cli.pipeline.update_audit_hash(cli, task_id, task_path)
    else:
        cli.log(f"DEBUG: Skipping audit hash update for no-patch task {task_id}")
    cli.log(f"✅ Task {task_id} verified.")
    cli.finish(
        {
            "id": task_id,
            "task_id": task_folder_name,
            "proof_path": os.path.join(task_path, "verification_proof.log"),
        }
    )
