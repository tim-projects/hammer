import hashlib
import os
import time

from .file_manager import FM
from .review_paths import review_patch_dir


def approval_patch_dir(cli, task_path):
    """Return the numeric task's review patch directory."""
    return review_patch_dir(cli, task_path)


def patch_hashes(patches_dir):
    """Return the current content hash for every patch in a patch set."""
    if not os.path.isdir(patches_dir):
        return {}
    hashes = {}
    for name in sorted(os.listdir(patches_dir)):
        if not name.endswith(".patch"):
            continue
        with open(os.path.join(patches_dir, name), "rb") as handle:
            hashes[name] = hashlib.sha256(handle.read()).hexdigest()
    return hashes


def refresh_pr_patches(cli, task, task_path):
    """Preserve the reviewed task-owned patch set for PR approval."""
    from .audit import generate_file_patches, get_patch_snapshot, patches_are_fresh

    task_id = str(task.metadata["Id"])
    pr_ref = f"{task_id}-PR"
    patches_dir = approval_patch_dir(cli, task_path)
    patch_files = task.metadata.get("PatchFiles", [])
    task_branch = task.metadata.get("Br")
    snapshot = task.metadata.get("PatchSnapshot")

    if patch_files:
        freshness_branch = task_branch
        if snapshot and task_branch:
            snapshot_head = snapshot.get("head")
            for candidate in (task_branch, pr_ref):
                head = cli.git.run(
                    ["rev-parse", candidate], cwd=cli.context.main_repo_root
                ).stdout.strip()
                if head == snapshot_head:
                    freshness_branch = candidate
                    break
        if freshness_branch and patches_are_fresh(
            cli, freshness_branch, patches_dir, patch_files, snapshot
        ):
            return patches_dir
        cli.next_step(
            "AUDIT_MISMATCH",
            task_id=task_id,
            hint="The task branch changed after review. Demote the task to REVIEW, refresh the patches, and review every patch again.",
        )

    default_branch = cli.git.get_default_branch()
    patches = generate_file_patches(
        cli,
        task_id,
        task_path,
        pr_ref,
        patches_dir=patches_dir,
        base_ref=default_branch,
        exact_diff=True,
    )
    task.metadata["PatchFiles"] = [
        {
            "file": patch["file"],
            "patch_path": os.path.join(
                patches_dir, os.path.basename(patch["patch_path"])
            ),
        }
        for patch in patches
    ]
    task.metadata["PatchSnapshot"] = get_patch_snapshot(cli, pr_ref)
    FM.dump(task, task_path)
    return patches_dir


def approve_pr(cli, task, task_path):
    """Record explicit approval of the current PR patch contents."""
    state = os.path.basename(os.path.dirname(task_path)).upper()
    if state != "PR":
        cli.next_step(
            "PR_STATE_REQUIRED",
            task_id=task.metadata["Id"],
            hint="Move the task to PR before approving its patches.",
        )

    patches_dir = refresh_pr_patches(cli, task, task_path)
    hashes = patch_hashes(patches_dir)
    if not hashes:
        approve_empty_pr(cli, task, task_path)
        return
    task_id = str(task.metadata["Id"])
    pr_ref = f"{task_id}-PR"
    task.metadata["Ap"] = "APPROVED"
    task.metadata["ApSha256"] = hashes
    task.metadata["ApAt"] = time.time()
    task.metadata["ApBase"] = cli.git.run(
        ["rev-parse", pr_ref], cwd=cli.context.main_repo_root
    ).stdout.strip()
    FM.dump(task, task_path)


def approval_is_current(cli, task, patches_dir):
    """True when approval exists and still matches every approved patch."""
    if task.metadata.get("Ap") != "APPROVED":
        return False
    approved = task.metadata.get("ApSha256") or {}
    current = patch_hashes(patches_dir)
    if approved != current:
        return False
    task_id = str(task.metadata["Id"])
    pr_ref = f"{task_id}-PR"
    current_base = cli.git.run(
        ["rev-parse", pr_ref], cwd=cli.context.main_repo_root
    ).stdout.strip()
    return task.metadata.get("ApBase") == current_base


def approval_hashes_match(task, patches_dir):
    """True when the recorded per-patch hashes still match disk."""
    if task.metadata.get("Ap") != "APPROVED":
        return False
    approved = task.metadata.get("ApSha256") or {}
    current = patch_hashes(patches_dir)
    if not approved and not current:
        return True
    return approved == current


def approve_empty_pr(cli, task, task_path):
    """Approve a PR with no file-level differences."""
    task_id = str(task.metadata["Id"])
    pr_ref = f"{task_id}-PR"
    task.metadata["Ap"] = "APPROVED"
    task.metadata["ApSha256"] = {}
    task.metadata["ApAt"] = time.time()
    task.metadata["ApBase"] = cli.git.run(
        ["rev-parse", pr_ref], cwd=cli.context.main_repo_root
    ).stdout.strip()
    FM.dump(task, task_path)
