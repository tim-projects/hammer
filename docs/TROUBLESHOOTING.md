# Troubleshooting Guide

This guide covers common issues you may encounter when using Tasks AI and how to resolve them.

## Running Diagnostics

### Health Check

Run `hammer tasks doctor` to diagnose task data integrity and git state:

```bash
hammer tasks doctor
```

The doctor command checks:
- File structure (the current state folders exist)
- YAML metadata validity (Id, Ti, St, Cr fields)
- Markdown YAML frontmatter validation
- Orphan branch detection (branches without corresponding tasks)

## Common Issues

### Task Not Found

**Symptom**: `tasks: error: argument filename: invalid task ID: 'X'`

**Cause**: The task ID doesn't exist or you used the wrong ID.

**Solution**:
```bash
hammer tasks list
# Use the numeric Id from the output (e.g., "17" not "17-task-...")
hammer tasks show 17
```

### Cannot Move to PROGRESSING

**Symptom**: `Error: task requires story, tech, criteria, and plan`

**Cause**: Task doesn't have required fields populated.

**Solution**:
```bash
# Add required fields
hammer tasks modify 17 --story "As a user..." --tech "Background..." --criteria "Criterion 1" --plan "Step 1"
# long-form flags also accept a file path (bulk content):
hammer tasks modify 17 --story /tmp/story.md --criteria /tmp/criteria.md --plan /tmp/plan.md
```

### Cannot Move to TESTING

**Symptom**: `Error: must be on branch to move to TESTING`

**Cause**: The task is not linked to its current worktree or branch.

**Solution**:
```bash
# Mount the task's canonical worktree and retry the transition.
hammer tasks mount 17
hammer tasks move 17 TESTING
```

### Cannot Move to REVIEW

**Symptom**: `Error: tests must pass before moving to REVIEW`

**Cause**: Tests failed or haven't been run.

**Solution**:
```bash
# Run the configured test check.
hammer check test

# If tests pass, retry the pipeline transition.
hammer tasks move 17 REVIEW
```

### Cannot Archive Task

**Symptom**: `Error: task must be merged to main before archiving`

**Cause**: Branch hasn't been merged to main.

**Solution**:
```bash
# Complete the normal pipeline into main.
hammer tasks move 17 DONE

# Archival is automatic after the grace period. An operator may request
# immediate archival when cleanup is explicitly required.
hammer tasks move 17 ARCHIVED -y
```

### Branch Already Exists

**Symptom**: `error: pathspec 'branch-name' did not match any file(s)`

**Cause**: Branch was created but there's a path conflict, or branch exists on remote but not locally.

**Solution**:
```bash
# Check current branches
git branch -a

# If the canonical task branch exists on the remote, restore it.
git fetch origin
git branch --track 17-PROGRESSING origin/17-PROGRESSING
```

### Store or Task Record Version Unsupported

**Symptom**: `Error [STORE_VERSION_UNSUPPORTED]` or `Error [RECORD_VERSION_UNSUPPORTED]`
on every command, before anything is written.

**Cause**: The store or the task record was written by a build that speaks a
different format version. Hammer never migrates data on its own: it stops
before touching any file, Git ref, or metadata, and tells you which version it
found.

**Solution**: Follow the [vNext manual migration guide](VNEXT_MIGRATION.md).
Migrate the affected store or record by hand, commit the converted data, then
retry. Do not change the version until you have compared the old and new record
formats and converted their branches, hashes, and artifacts.

```bash
# Read the current contract from the source of truth.
rg '^(APP_VERSION|STORE_VERSION|RECORD_VERSION) =' tasks_ai/version.py

# Commit only the migrated store files, then retry the original command.
git -C .tasks add <migrated-path>
git -C .tasks commit -m "Migrate task record to version <version>"
```

Current contract:

- Release: `1.0.0`
- Store version: `store_version: 1` in `.tasks/config.yaml`
- Record version: `"Rv": 2` in the task record's `meta.json`

A store that is simply uninitialized is fixed by `hammer tasks init`. Hammer
never migrates records automatically, because stamping a version does not itself
convert legacy fields or artifacts; operators must also migrate any changed
fields before approving the task.

### Circular Dependency Detected

**Symptom**: `Error: circular dependency detected: X -> Y -> X`

**Cause**: Created a blocker relationship that forms a cycle.

**Solution**:
```bash
# Remove one of the blocker links
hammer tasks unlink 17 18
```

### Dirty Default-Branch Checkout During Final Promotion

**Symptom**: The default branch contains a tracked edit while a task is
promoted from `PROVISIONING` to `DONE`.

**Behavior**: Direct promotion fails closed with `LOCAL_CHANGES_PRESENT` for
non-whitelisted dirty files. It does not commit, stash, discard, or rewrite
those edits. If the incoming merge also overlaps a dirty protected path, the
promotion fails before it creates a merge commit or changes history.

**Approved whitelist workflow**: A repository owner can configure exact paths
in `pyproject.toml` and commit them explicitly before promotion:

```toml
[tool.tasks_ai.repo]
default_branch_commit_paths = ["AGENTS.md"]
```

```bash
hammer repo commit-whitelisted "docs: update AGENTS.md"
```

Run this from a checkout of the default branch. It commits only changed
configured paths, leaves non-whitelisted working-tree bytes and staged/unstaged
index state unchanged, and does not push. Absolute, escaping, pattern,
directory, and duplicate-normalized paths are rejected.

### Merge Conflicts During Promotion

**Symptom**: Merge conflicts when moving a task to `DONE`

**Cause**: Branch has diverged from target branch.

**Solution**:
```bash
# Mount the task worktree and resolve the conflict there.
hammer tasks mount 17
# Fix conflicts in the mounted worktree, then commit the resolution.

# Continue the pipeline transition.
hammer tasks move 17 DONE
```

### Orphan Branches

**Symptom**: Doctor reports "orphan branch: branch-name"

**Cause**: Branch exists in git but no corresponding task file in task folders.

**Solution**:
```bash
# Option 1: Create missing task
hammer tasks create "Task for branch-name" ...

# Option 2: Delete orphan branch
git branch -d branch-name
```

### Invalid YAML in Task File

**Symptom**: Doctor reports "invalid YAML" for a task

**Cause**: Task file has malformed YAML frontmatter.

**Solution**:
```bash
# Check the file
hammer tasks show 17

# Fix the YAML manually - ensure proper format:
# ---
# Id: 17
# Ti: Title
# St: PROGRESSING
# ---
```

### Cannot Undo

**Symptom**: `Error: nothing to undo` or `Error: cannot undo past initial state`

**Cause**: No operation history or already at initial state.

**Solution**: Cannot undo further. Start fresh or manually edit task file.

### Cleanup Fails

**Symptom**: `Error: branch not pushed to remote`

**Cause**: Trying to delete a local branch that hasn't been pushed.

**Solution**:
```bash
# Push branch first
git push -u origin 17-PROGRESSING

# Then cleanup
hammer tasks cleanup
```

### Branch Not Restored from Remote

**Symptom**: After moving archived task to PROGRESSING, branch doesn't exist locally

**Cause**: Branch may not have been pushed to remote previously.

**Solution**:
```bash
# Check if the canonical branch exists on the remote.
git fetch origin
git branch -r | grep '17-PROGRESSING'

# Restore it when it is present.
git branch --track 17-PROGRESSING origin/17-PROGRESSING
# If it is not on the remote, the task may need to be recreated.
```

### Configuration Issues

**Symptom**: `hammer check` fails with "command not found"

**Cause**: Configured tool not installed or not in PATH.

**Solution**:
```bash
# Check current config
hammer tasks config list

# Update to installed tool
hammer tasks config set repo.test pytest
hammer tasks config set repo.lint ruff
hammer tasks config set repo.type_check pyright
```

For a C/Meson or other native project, configure the project's own commands:

```bash
hammer tasks config set repo.lint "shell: make lint"
hammer tasks config set repo.test "shell: make tests"
hammer tasks config set repo.type_check lint
hammer tasks config set repo.format lint
```

The `shell:` prefix is explicit and the commands run from the task worktree.
When a check fails, Hammer reports its output and non-zero exit status and
blocks promotion.

#### Optional Python lint companion

Ruff remains the required lint tool. `unref` can be enabled as an additional
check for unreferenced Python definitions:

```bash
pip install unref
hammer tasks config set repo.lint_secondary unref
```

The setting is optional and disabled by default. If it is enabled but the
`unref` executable is unavailable, validation fails with a tool-not-found
message rather than skipping the check.

### Gitleaks Blocks a Promotion

**WHAT:** A missing binary produces a warning and the promotion continues. `GITLEAKS_VERSION_UNSUPPORTED`, `GITLEAKS_SCAN_FAILED`, or `GITLEAKS_SECRET_DETECTED` stops the promotion.

**WHY:** STAGING → PR scans the task commit range and PROVISIONING → DONE scans the accumulated tree. A detected secret or scanner execution error blocks the promotion so a credential cannot enter PR or main. A missing binary is different: Hammer warns, skips scanning, and continues because Gitleaks is optional.

**HOW:**

1. For an unavailable binary, install Gitleaks **8.30.1** from <https://github.com/gitleaks/gitleaks/releases> at `~/tools/gitleaks/gitleaks`, then confirm `~/tools/gitleaks/gitleaks version` prints `8.30.1`.
2. For a detected secret, revoke or rotate the credential first. Remove it from the affected task history or provisioning tree, then retry the promotion.
3. If the value is a documented false positive, add a narrow rule or allowlist to `.gitleaks.toml` and review that policy change normally. Do not add a code-level bypass.
4. If the scan itself failed, check the Gitleaks configuration and rerun `~/tools/gitleaks/gitleaks version`; the task remains in its current state.

**CONSEQUENCE:** No secret value is printed or written to task records or reports. Hammer keeps only sanitized finding metadata.

## Running Validation

### Check Command

Run `hammer check` to validate your code before promoting tasks:

```bash
# Run all checks (lint, test, typecheck, format)
hammer check all

# Run individual checks
hammer check lint
hammer check test
hammer check typecheck
hammer check format

# Auto-fix lint errors
hammer check lint --fix
```

The validation runs automatically when moving tasks to TESTING. Fix any errors before proceeding.

## Getting More Help

1. Run `hammer tasks -h` for command help
2. Run `hammer tasks <command> -h` for specific command help
3. Run `hammer tasks doctor` for data integrity checks
4. Check git status: `hammer repo status`
5. List all branches: `hammer repo branch list`
