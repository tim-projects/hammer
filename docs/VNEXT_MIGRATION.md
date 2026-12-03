# Manual migration to Hammer vNext

This guide migrates an existing Hammer task store to the vNext release by hand.

- **Release:** `1.0.0`
- **Store format:** `1` (`store_version` in `.tasks/config.yaml`)
- **Record format:** `2` (`Rv` in each task record's `meta.json`)

The release **does not migrate stores or records automatically**. It also does not
convert legacy branches, hashes, review artifacts, counters, manifests, or
scratch files. An unsupported store or record fails closed with
`STORE_VERSION_UNSUPPORTED` or `RECORD_VERSION_UNSUPPORTED` before Hammer
changes a file, Git ref, or metadata value. Do not stamp a version until the
legacy data below has been converted and compared with the current format.

All paths in this guide are relative to the main repository. The task store is
the canonical `.tasks/` directory in that repository, not a `.tasks/` directory
inside a task worktree.

## Source-of-truth files

An AI agent should read these files before changing anything:

| Purpose | Source of truth |
| --- | --- |
| Release, store, and record versions | `tasks_ai/version.py` |
| Canonical state folders and ignored scratch paths | `tasks_ai/constants.py` |
| Canonical task folder and branch derivation | `tasks_ai/utils.py` |
| Canonical review artifact paths | `tasks_ai/review_paths.py` |
| SHA-256 approval format | `tasks_ai/approval.py` |
| SHA-256 audit format | `tasks_ai/audit.py` |
| SHA-256 review receipts | `tasks_ai/commands/review.py` |
| Fail-closed store and record checks | `tasks_ai/cli.py` |
| Legacy record rejection | `tasks_ai/commands/doctor.py` |
| Supported and removed public surfaces | `tests/test_removed_surface_user.py` |
| Operator-facing errors and hints | `data/errors.json`, `data/hints.json` |

Use numeric task IDs from `hammer tasks -j list`. A task folder is a stable
record container; it is not a branch alias.

## 1. Back up and inventory the old store

Stop all agents and pipeline jobs before editing the store. Record the current
store commit and inventory old layouts, records, branches, worktrees, and review
artifacts.

```bash
git -C .tasks rev-parse --show-toplevel
git -C .tasks rev-parse HEAD
git -C .tasks status --short
find .tasks -maxdepth 3 -type f \( -name 'meta.json' -o -name 'reviews.json' -o -name '*.audit' \) | sort
find .tasks -maxdepth 1 -mindepth 1 -printf '%f\n' | sort
git worktree list --porcelain
git branch --format='%(refname:short)' | sort
```

**Expected result:** the first command prints the `.tasks` repository, the
second prints its current commit, and the remaining commands show every legacy
record and artifact that may need conversion. Preserve the output for later
comparison.

Create a recoverable backup using the store's normal Git workflow before
changing files. Do not use a development-mode store for production data.

## 2. Convert the legacy store layout and task records

The current state folders are `backlog`, `ready`, `progressing`, `testing`,
`review`, `staging`, `pr`, `provisioning`, `done`, `archived`, and `rejected`.
The old `live/` layout is unsupported.

For every record under `.tasks/live/`:

1. Move the record directory manually to the matching current state folder.
   Historically live records belonged in `done/`.
2. Rename its folder to the canonical
   `<numeric-id>-<task-type>-<title-slug>` form when needed. The slug is
   derived from the current `Ti` value and is limited to 30 characters.
3. Edit `meta.json` so it has one numeric `Id`, the current `Ty`, `Ti`, and
   `St`, and a canonical `Br` value of `<numeric-id>-PROGRESSING`.
4. Set `Rv` to `2`. Remove duplicate `Rv` keys rather than relying on JSON
   parser behavior.
5. Remove legacy MD5 approval fields described in step 5.

Use Git-aware moves for tracked records so the store history remains reviewable:

```bash
git -C .tasks mv live/42-task-old-title done/42-task-current-title
```

Do not move the `live/` directory wholesale until each record's state and
metadata have been checked. Remove the empty legacy directory only after the
records are in current state folders.

Verify one converted record at a time. Replace the path with the record's
actual path:

```bash
python3 -m json.tool .tasks/done/42-task-current-title/meta.json >/dev/null
python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); assert m["Id"] == 42; assert m["Rv"] == 2; assert m["Br"] == "42-PROGRESSING"; assert m["St"] == "DONE"' .tasks/done/42-task-current-title/meta.json
```

**Expected result:** both commands exit `0`; the second prints nothing. A
record with a missing, duplicate, or older version is still unsupported. Do not
silently stamp it until its fields and artifacts match this release.

Commit the converted store data after reviewing it. Stage only the paths you
converted; repeat the path argument for each converted record.

```bash
git -C .tasks add -- done/42-task-current-title
git -C .tasks diff --cached --check
git -C .tasks commit -m 'Convert legacy task store records to vNext format'
rmdir .tasks/live 2>/dev/null || true
```

**Expected result:** the commit succeeds, the empty legacy `live/` directory is
absent, and `git -C .tasks status --short` prints nothing. Remove `live/` only
after every record under it has been converted and verified.

## 3. Rename old task branches and worktrees

Old task branches used a slug such as
`<numeric-id>-<task-type>-<title-slug>`. vNext resolves the task branch from
metadata and expects `<numeric-id>-PROGRESSING`. Shared pipeline branches and
per-task stage refs are separate; do not rename `main`, `testing`, `staging`,
or `provisioning`.

For each affected task, rename its local task branch and update `Br` in the
same `meta.json` converted in step 2. If the old branch is checked out in a
worktree, rename the branch from that worktree and move the worktree to its
canonical path:

```bash
git -C .task-worktrees/42-task-old-title branch -m 42-PROGRESSING
git worktree move .task-worktrees/42-task-old-title .task-worktrees/42-PROGRESSING
```

If no worktree owns the old branch, rename it from the main repository:

```bash
git branch -m 42-task-old-title 42-PROGRESSING
```

Publish the renamed branch through the repository's normal remote process. A
branch with the old name must no longer resolve as the task branch:

```bash
git ls-remote --heads origin '42-PROGRESSING' '42-task-old-title'
```

**Expected result:** the output contains `refs/heads/42-PROGRESSING` and does
not contain `refs/heads/42-task-old-title`.

Verify the worktree registry and metadata agree:

```bash
git worktree list --porcelain
python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); assert m["Br"] == "42-PROGRESSING"' .tasks/done/42-task-current-title/meta.json
```

**Expected result:** the worktree for task `42` is registered at
`.task-worktrees/42-PROGRESSING`, and the metadata assertion exits `0`.

## 4. Stamp and commit the current store version

Only after the legacy layout, record fields, branches, and worktrees have been
converted, set the store version. The config command is allowed to operate on
an unversioned store; it does not migrate any other data.

```bash
./hammer tasks config set store_version 1
./hammer tasks config get store_version
```

**Expected result:** the first command reports `Set store_version = 1`, and the
second prints `1`.

Review and commit the store configuration:

```bash
git -C .tasks add config.yaml
git -C .tasks diff --cached --check
git -C .tasks commit -m 'Set vNext store format version'
```

**Expected result:** the commit succeeds. A later command that finds a missing
or different store version still returns `STORE_VERSION_UNSUPPORTED`; that
means the value was not written to the canonical store.

## 5. Replace legacy hashes and regenerate review artifacts

vNext uses SHA-256 only. It does not read an old MD5 approval as a current
approval.

| Data | Legacy form | vNext form |
| --- | --- | --- |
| PR approval | `ApMd5` map | `ApSha256` map |
| Review receipt | receipt containing `md5` | `sha256`, `bytes`, `seq`, and `prev_hash` only |
| Patch audit | `patch_hash` | `patch_sha256` |
| Outer integrity value | SHA-256 bound to old artifacts | regenerated SHA-256 value in `.audit_hash` |

The outer integrity algorithm was already SHA-256, but its value must be
regenerated after the patch set, audit, criteria, and proof change.

Canonical vNext artifact paths are:

- `.tasks/review/<numeric-id>/patches/`
- `.tasks/review/<numeric-id>.audit`
- `.tasks/review/<numeric-id>.patch`
- `reviews.json` inside the task record directory

Convert or remove legacy artifact locations explicitly:

| Legacy location | vNext location or action |
| --- | --- |
| `.tasks/review/<task-folder>/patches/` | regenerate as `.tasks/review/<numeric-id>/patches/` |
| `.tasks/review/<task-folder>/reviews.json` | regenerate as `<task-record>/reviews.json` |
| `.tasks/review/<task-folder>.audit` | regenerate as `.tasks/review/<numeric-id>.audit` |
| `.tasks/review/<numeric-id>/approval-patches/` | regenerate as `.tasks/review/<numeric-id>/patches/` |

Old artifact directories named after the task slug are not searched. For an
active task that still needs review, remove its old receipts and stale
approval metadata, then regenerate the artifacts from the canonical branch.
Remove receipt files that are present in either old location; the example
paths depend on the task's current state:

```bash
rm -f .tasks/review/42-task-old-title/reviews.json
rm -f .tasks/review/42-task-current-title/reviews.json
```

Do not translate an MD5 digest into an `ApSha256` value by hand: approval must
cover the exact current patch bytes.

For a task in `REVIEW`, run:

```bash
./hammer tasks audit 42
./hammer tasks review 42
```

Repeat `hammer tasks review 42` until it reports that all patches are
reviewed. Then finalize and verify the review:

```bash
./hammer tasks modify 42 --reviewed 'Reviewed every regenerated vNext patch against the canonical branch.'
./hammer tasks verify 42 --proof 'Regenerated artifacts were reviewed against the canonical branch.'
```

For a task that will be promoted again, continue through the normal pipeline
and reapprove the current PR patch set:

```bash
./hammer tasks modify 42 --regression-check
./hammer tasks move 42 STAGING
./hammer tasks move 42 PR
./hammer tasks modify 42 --approve
```

**Expected result:** `modify --approve` writes `Ap` as `APPROVED`, writes an
`ApSha256` map, and does not retain `ApMd5`. Verify the result without relying
on a particular digest:

```bash
python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); assert m["Ap"] == "APPROVED"; assert isinstance(m["ApSha256"], dict); assert "ApMd5" not in m' .tasks/pr/42-task-current-title/meta.json
```

**Expected result:** the assertion exits `0` and prints nothing.

For a historical `DONE` or `ARCHIVED` task, do not fabricate a current
approval. Remove obsolete MD5-only approval fields, preserve the task's
history, and require a complete new review and approval only if the task is
reopened for promotion.

Inspect the regenerated formats:

```bash
python3 -c 'import json,sys; a=json.load(open(sys.argv[1])); assert "patch_sha256" in a; assert "patch_hash" not in a' .tasks/review/42.audit
python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); assert all("md5" not in x and "sha256" in x for x in r["reviews"])' .tasks/pr/42-task-current-title/reviews.json
```

**Expected result:** both assertions exit `0` and print nothing.

## 6. Remove legacy identity files and scratch data

The vNext task ID allocator derives its high-water mark from permanent task
records and Git refs. It does not read the old counter or worktree manifest.

Before deleting a legacy counter, compare its value with the highest numeric
ID in permanent records and Git refs. If the old counter is higher, preserve
that allocation floor in a remote Git ref before removing the counter. The
allocator treats a numeric remote branch name as an ID floor.

```bash
cat .tasks/.task_counter 2>/dev/null || true
find .tasks -mindepth 2 -maxdepth 2 -type d -printf '%f\n' | sed -n 's/^\([0-9][0-9]*\)-.*/\1/p' | sort -n | tail -n 1
git for-each-ref refs/heads refs/remotes --format='%(refname:short)' | sed -n 's#^[^/]*/\{0,1\}\([0-9][0-9]*\)-.*#\1#p' | sort -n | tail -n 1
```

If the counter is higher, publish a floor ref through the repository's normal
remote process. For example, a counter of `9200` requires a remote branch
whose numeric prefix is `9200`; use a descriptive suffix that cannot collide
with a task record. Verify that the ref is visible to a fresh clone before
removing the counter.

After preserving any required floor, remove the superseded counter variants,
the old worktree manifest, and empty legacy layout directories. The Git
worktree registry is authoritative. Review each deletion before applying it:

```bash
ls -la .tasks/.task_counter .tasks/task_counter .tasks/worktrees.json 2>/dev/null
git -C .tasks ls-files -- .task_counter task_counter worktrees.json
rm -f .tasks/.task_counter .tasks/task_counter .tasks/worktrees.json
rmdir .tasks/live 2>/dev/null || true
```

**Expected result:** the listing identifies only the legacy files that are safe
to remove after the floor check. Their removal must not remove a current
record, and the legacy `live/` directory is absent after its records have been
converted.

Remove move scratch only when no move is running. The current store ignores
`.ops/` and other local scratch according to `.tasks/.gitignore`. The ignored
scratch patterns include `tmp*`, `*.tmp`, `*.bak`, and `*.txt`; Markdown task
content remains tracked. Preview ignored files before deleting any of them:

```bash
git -C .tasks status --ignored --short
git -C .tasks clean -ndX
```

**Expected result:** the preview lists only disposable scratch. Remove the
reviewed files individually; do not run a broad clean command over data that
has not been inspected. In particular, do not use `git clean -fdX` while a
move is running or before reviewing the preview.

The vNext release also removes obsolete helper modules, duplicate CLI modules,
root scratch scripts, and duplicate check entrypoints from the Hammer source
tree. Their exact inventory is protected by
`tests/test_removed_surface_user.py`. Replace the old installation with the
vNext source tree, then run that inventory check:

```bash
python3 -m unittest tests.test_removed_surface_user.TestRemovedSurfaceUser.test_removed_files_are_absent_and_not_referenced_by_tracked_code
```

**Expected result:** the test reports `OK`. Do not copy removed modules into a
compatibility layer; the release intentionally has no compatibility shim.

## 7. Update deprecated command and file usage

The `repo` tool no longer accepts its removed `promote` subcommand. Pipeline
promotion is performed by `hammer tasks move`; do not maintain or invoke a
private replacement for the removed command.

Use the current entrypoints:

- `hammer tasks ...` for task operations.
- `hammer check ...` for validation.
- `hammer repo ...` for repository operations.
- `hammer guard ...` for guard operations.

Use numeric IDs with task commands. Use the current complete pipeline:

`BACKLOG -> READY -> PROGRESSING -> TESTING -> REVIEW -> STAGING -> PR -> PROVISIONING -> DONE -> ARCHIVED`

Check the released command surfaces and documentation:

```bash
./hammer tasks -h
./hammer check -h
./hammer repo -h
./hammer guard -h
python3 -m unittest tests.test_removed_surface_user.TestRemovedSurfaceUser.test_supported_command_inventory_is_complete_and_dispatches
python3 -m unittest tests.test_removed_surface_user.TestRemovedSurfaceUser.test_documentation_advertises_only_current_commands
```

**Expected result:** every help command exits `0`, and both inventory tests
report `OK`.

## 8. Final validation

Run the final checks from the main repository after committing every migrated
store path:

```bash
./hammer tasks --version
./hammer tasks -j list
./hammer tasks doctor
./hammer check all
git -C .tasks status --short
```

**Expected result:**

1. Version output contains `tasks version 1.0.0`.
2. `tasks -j list` succeeds and returns JSON with `success: true`.
3. `tasks doctor` reports no unsupported store, record, branch, or artifact.
4. `hammer check all` passes.
5. The store status is clean.

If any command returns `STORE_VERSION_UNSUPPORTED`, `RECORD_VERSION_UNSUPPORTED`,
`LEGACY_STORE_LAYOUT_UNSUPPORTED`, or `LEGACY_RECORD_UNSUPPORTED`, stop. Fix
the reported data manually, commit it, and repeat the final validation. Do not
force a move, bypass a gate, or fabricate an approval to make the error
disappear.
