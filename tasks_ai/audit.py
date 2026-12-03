import hashlib
import json
import os

from .review_paths import review_patch_dir


def _patch_base_ref(cli, branch):
    """Return the canonical comparison base for a task branch."""
    main_branch = cli.git.get_default_branch()
    if not main_branch:
        from .cli_errors import PipelineBranchMissing

        raise PipelineBranchMissing("main")
    return main_branch


def get_changed_files(cli, task_path, branch, base_ref=None, exact_diff=False):
    """Get list of files changed in the task branch compared to main."""
    base_ref = base_ref or _patch_base_ref(cli, branch)
    if exact_diff:
        res = cli.git.run(
            ["diff", "--name-only", f"{base_ref}..{branch}"],
            cwd=cli.context.main_repo_root,
        )
        return [f for f in res.stdout.splitlines() if f]
    diff_range = f"{base_ref}...{branch}"
    res = cli.git.run(
        ["diff", "--name-only", diff_range],
        cwd=cli.context.main_repo_root,
    )
    return [f for f in res.stdout.splitlines() if f]


def get_patch_snapshot(cli, branch):
    """Return the branch and base commits used to produce a patch set."""
    base_ref = _patch_base_ref(cli, branch)
    head = cli.git.run(
        ["rev-parse", branch], cwd=cli.context.main_repo_root
    ).stdout.strip()
    base = cli.git.run(
        ["rev-parse", base_ref], cwd=cli.context.main_repo_root
    ).stdout.strip()
    return {"head": head, "base": base}


def patches_are_fresh(cli, branch, patches_dir, patch_files, snapshot=None) -> bool:
    """True when the patch set matches the branch and base it was generated from.

    A patch set goes stale whenever its diff base moves (main advances, the
    branch is reworked). A stale set is dangerous: the audit/review hashes then
    bind content that no longer exists on the branch, and the whole gate
    attests to fiction.
    """
    if not patch_files:
        if os.path.isdir(patches_dir) and any(
            name.endswith(".patch") for name in os.listdir(patches_dir)
        ):
            return False
        return snapshot == get_patch_snapshot(cli, branch)
    if not os.path.isdir(patches_dir):
        return False
    if snapshot is not None and snapshot != get_patch_snapshot(cli, branch):
        return False

    expected_names = {
        (info["file"] if isinstance(info, dict) else info).replace(os.sep, "_")
        + ".patch"
        for info in patch_files
    }
    disk_names = {name for name in os.listdir(patches_dir) if name.endswith(".patch")}
    if disk_names != expected_names:
        return False

    base_ref = _patch_base_ref(cli, branch)
    changed_files = set(get_changed_files(cli, None, branch))
    for info in patch_files:
        file_path = info["file"] if isinstance(info, dict) else info
        patch_path = os.path.join(
            patches_dir, file_path.replace(os.sep, "_") + ".patch"
        )
        if snapshot is not None and file_path not in changed_files:
            continue
        res = cli.git.run(
            ["diff", f"{base_ref}..{branch}", "--", file_path],
            cwd=cli.context.main_repo_root,
        )
        with open(patch_path, encoding="utf-8") as fh:
            if fh.read() != res.stdout:
                return False
    return True


def generate_file_patches(
    cli,
    task_id,
    task_path,
    branch,
    patches_dir=None,
    base_ref=None,
    exact_diff=False,
):
    """Generate individual patches for each changed file."""
    changed_files = get_changed_files(cli, task_path, branch, base_ref, exact_diff)
    if base_ref and exact_diff:
        res = cli.git.run(
            ["diff", "--name-only", f"{base_ref}..{branch}"],
            cwd=cli.context.main_repo_root,
        )
        changed_files = [f for f in res.stdout.splitlines() if f]
    if patches_dir is None:
        patches_dir = review_patch_dir(cli, task_path)
    os.makedirs(patches_dir, exist_ok=True)
    # Replace the whole set: keeping a file the generator did not rewrite is
    # how a stale patch survives a regeneration.
    for stale in os.listdir(patches_dir):
        stale_path = os.path.join(patches_dir, stale)
        if os.path.isfile(stale_path):
            os.remove(stale_path)

    generated_patches = []
    for file_path in changed_files:
        cli.log(f"DEBUG: generating patch for {file_path}")
        patch_filename = f"{file_path.replace(os.sep, '_')}.patch"
        patch_path = os.path.join(patches_dir, patch_filename)
        comparison_base = base_ref or _patch_base_ref(cli, branch)
        res = cli.git.run(
            ["diff", f"{comparison_base}..{branch}", "--", file_path],
            cwd=cli.context.main_repo_root,
        )
        with open(patch_path, "w") as f:
            f.write(res.stdout)
        generated_patches.append({"file": file_path, "patch_path": patch_path})
    cli.log(f"DEBUG_GEN: returning {len(generated_patches)} patches")
    return generated_patches


def _hash_patches(patches_dir):
    """Deterministic SHA-256 over the *contents* of every patch file (sorted by name).

    Only patch bytes are hashed so the digest is stable as task metadata
    (e.g. Rc/Reviewed/PatchFiles) evolves between audit generation and
    regression-check / STAGING verification. This is what makes a patch
    review "verifiable": if the diff content changed, the hash no longer
    matches.
    """
    hasher = hashlib.sha256()
    patch_files = sorted(f for f in os.listdir(patches_dir) if f.endswith(".patch"))
    for patch_file in patch_files:
        with open(os.path.join(patches_dir, patch_file), "rb") as f:
            hasher.update(f.read())
    return hasher.hexdigest(), patch_files


def generate_audit(task_id, task_path, patches_dir, output_path):
    """Generate audit file recording a SHA-256 digest of the patch contents."""
    patch_hash, patch_files = _hash_patches(patches_dir)
    audit_data = {
        "task_id": task_id,
        "patch_sha256": patch_hash,
        "patch_files": patch_files,
        "status": "verified",
    }
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(audit_data, f, indent=4)


def verify_audit(task_path, patches_dir, audit_path):
    if not os.path.exists(audit_path):
        return False
    patch_hash, _ = _hash_patches(patches_dir)
    with open(audit_path, "r") as f:
        audit_data = json.load(f)
    return audit_data.get("patch_sha256") == patch_hash
