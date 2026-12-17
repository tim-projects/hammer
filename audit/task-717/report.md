# Task 717 — Worktree lifecycle, disk cleanup, and dependency/cache audit

Audit time: 2026-12-17 UTC. Read-only evidence was collected from the dedicated
`717-PROGRESSING` worktree, every Git repository and registered worktree below
`/home/vscode/git`, task stores, cache/build directories, and `/tmp/hammer-agent-*`.
No cleanup, prune, checkout, branch/ref, worktree, symlink, package, or build
mutation was performed by this audit. The previous researcher accidentally deleted
`380-PROGRESSING`; it was restored exactly to
`2f2017c5703c5d6f63a3232c19d5681775ad34a9` before this audit continued.

Machine-readable evidence, including every repository/worktree path and every
recognized cache/build directory with logical and allocated bytes, is in
`audit/task-717/inventory.json`.

## Executive findings

1. **The target invariant is not implemented.** The requested stable path is
   `.task-worktrees/<id>-worktree`. Current Hammer paths are predominantly
   `.task-worktrees/<id>-PROGRESSING`; 100% of the task worktrees inspected in
   the five Hammer repositories fail the requested `<id>-worktree` path invariant.
2. **Promotion switches branches inside the existing task directory.** It does
   not create a new task worktree per promotion. `WorktreeManager` creates one
   directory from the initial branch (`tasks_ai/worktree_manager.py:141-210`),
   while stage refs are merged in that worktree (`tasks_ai/git_service.py:1007-1046`).
   `merge_branches` checks out the target branch in that same directory
   (`tasks_ai/git_service.py:549-552`). This leaves the directory named
   `<id>-PROGRESSING` while Git reports the checked-out `<id>-PR` or
   `<id>-STAGING` branch.
3. **The main disk leak is retained DONE/REJECTED worktrees, not duplicate
   task worktree directories.** Across the five Hammer repositories inspected:
   123 task worktrees are registered for completed tasks (DONE, ARCHIVED, or
   REJECTED), consuming about **1.25 GiB** (`1,310,268 KiB`). tasks-ai alone has
   34 retained completed worktrees consuming **295,704 KiB**. `tasks-ai` has
   **33 DONE + 1 ARCHIVED** worktrees; **all 33 DONE base branches and checked-out
   stage branches are merged into main**, and all inspected task worktrees are
   clean.
4. **DONE cleanup is intentional but incomplete.** The code explicitly keeps the
   worktree on DONE for possible demotion (`tasks_ai/git_service.py:1144-1145`).
   Removal occurs on ARCHIVED (`tasks_ai/pipeline_hooks.py:679-719`), but automatic
   archival is ineffective for most records: the pipeline `AutoArchiveHook` runs
   only during the same transition into DONE (`tasks_ai/pipeline_hooks.py:1121-1137`),
   when `DoneAt` has just been set; the list-time `_auto_archive` fallback parses
   old activity-log formatting (`tasks_ai/cli.py:566-595`) which is absent from
   the current records. Consequently 124 DONE records in tasks-ai are already at
   least seven days old, 15 have no `DoneAt`, and 33 still have registered
   worktrees. ARCHIVED task 150 also retains a worktree, showing even the archive
   path has migration/behavior debt.
5. **`tasks cleanup` does not reliably reclaim DONE worktrees.** It prunes only
   registry entries whose directory is already missing
   (`tasks_ai/worktree_manager.py:283-292`), then attempts branch deletion before
   worktree removal (`tasks_ai/commands/cleanup.py:55-101`). For checked-out
   branches, `git branch -d` cannot delete a branch still checked out in another
   worktree. The cleanup list also treats the derived directory basename as the
   branch (`tasks_ai/worktree_manager.py:72-76`), masking the actual stage branch.
   No cleanup command was run during this audit.
6. **The requested common `/tmp/hammer-agent/` build folder is not implemented.**
   `hammer-agent` uses in-checkout `build/` by default
   (`hammer-agent/Makefile:5-25`, `hammer-agent/scripts/check.sh:10-40,109-140`).
   The only acceptance test override points `BUILD_DIR` to a per-test temporary
   directory (`hammer-agent/tests/acceptance/test_parallel_workflows.py:50-72`).
   `/tmp/hammer-agent-*` are process temp directories created with `mkdtemp`
   (`hammer-agent/src/system/tempfiles.c:99-123`), not a shared build cache.
7. **Dependency/build duplication is severe and ecosystem-specific.** The largest
   duplicate is JavaScript `node_modules`: 36 top-level recognized directories,
   18 in canonical checkouts and 18 in task worktrees, **3,635,482,624 allocated
   bytes**. Only 18 are symlinks; the rest are physical copies. Hammer Agent's
   physical `build/` copies total **1,220,411,392 allocated bytes**; three copies
   alone consume about 542 MiB.
8. **Existing symlink sharing is already mixed and unsafe.** `epic-sales-desk`
   shares five task `node_modules` directories with its canonical checkout;
   `not-the-news` shares six root and five worker task directories. These are
   writable shared dependency trees: package installation or native postinstall
   behavior can mutate the canonical checkout and race across agents.

## Repository and worktree inventory

Thirty-nine independent Git repositories were discovered below `/home/vscode/git`
(including nested `.tasks` stores and backups). The complete path/branch listing
is in `inventory.json`. Repositories with task worktrees are summarized here;
all other repositories have one registered checkout unless noted.

| Canonical repository | Registered worktrees | Task worktrees | Completed/rejected task worktrees | Registered worktree disk |
|---|---:|---:|---:|---:|
| `deckkit-feeds` | 24 | 21 | 20 DONE | 1,708,968 KiB |
| `epic-sales-desk` | 50 | 48 | 19 DONE, 2 REJECTED | 991,612 KiB |
| `hammer-agent` | 28 | 26 | 22 DONE, 3 REJECTED | 1,419,744 KiB |
| `hammer-factory` | 49 | 47 | 23 DONE | 287,288 KiB |
| `tasks-ai` | 51 | 48 | 33 DONE, 1 ARCHIVED | 1,512,968 KiB |

Exact completed-task disk by repository:

| Repository | DONE KiB | ARCHIVED KiB | REJECTED KiB |
|---|---:|---:|---:|
| `deckkit-feeds` | 435,932 | 0 | 0 |
| `epic-sales-desk` | 42,740 | 0 | 6,884 |
| `hammer-agent` | 477,364 | 0 | 16,504 |
| `hammer-factory` | 35,140 | 0 | 0 |
| `tasks-ai` | 292,212 | 3,492 | 0 |

Naming conventions observed:

- Hammer-managed task paths: `<id>-PROGRESSING` under `.task-worktrees/`.
- Checked-out branches: `<id>-PROGRESSING`, `<id>-TESTING`, `<id>-STAGING`,
  `<id>-PR`, or detached.
- `not-the-news` legacy paths: `<id>-<task-slug>` and `<id>-user-tests`.
- `tasks-ai.backup*` legacy paths: `<id>-<task-slug>`.
- Shared pipeline worktree: `.task-worktrees/provisioning` or
  `.pipeline-worktrees/provisioning`.
- Task-store checkout: `.tasks` on branch `tasks`.

### Duplicate IDs and orphan directories

- **tasks-ai:** no duplicate task IDs, no duplicate registered paths for one ID,
  no orphan conventional directory, and no registry entry missing from disk.
- **hammer-agent / hammer-factory / deckkit-feeds / epic-sales-desk:** no
  duplicate registered paths for one task ID and no orphan conventional directory.
- **not-the-news:** task ID **143 has two registered paths**:
  `/home/vscode/git/not-the-news-task-143` (branch `143-PROGRESSING`) and
  `/home/vscode/git/not-the-news/.task-worktrees/143-user-tests` (branch
  `143-task-user-tests`). Its store also has duplicate IDs 135 (two DONE records)
  and 59 (two REJECTED records).
- **hammer-factory:** store ID **684** exists in both `testing/` and `archived/`.
- **Backup stores:** `tasks-ai.backup` and `tasks-ai.backup.30.7.2026` contain
  numerous legacy duplicate and state-folder inconsistencies; they are migration
  debt, not active task-worktree duplication.
- Two live temporary detached worktrees were observed during the audit:
  `/tmp/hammer-prod-check-r836uq2v/worktree` in `deckkit-feeds` and the missing
  registry path `/tmp/ntn-main-check` in `not-the-news`. The latter is a stale
  registry reference with no directory. These are outside conventional
  `.task-worktrees/` orphan directories but demonstrate that prune is not
  continuously enforced.

## tasks-ai lifecycle code inventory

### Creation

- `tasks_ai/worktree_manager.py:30-51` parses `git worktree list --porcelain`.
- `tasks_ai/worktree_manager.py:141-210` creates the branch/worktree transaction
  under the store lock. Path is `.task-worktrees/<branch>` (`:165-166`).
- `tasks_ai/pipeline_hooks.py:786-807` (`WorktreeSyncHook`) creates on entry to
  PROGRESSING.
- `tasks_ai/commands/mount.py:7-26` creates/reuses and synchronizes on mount.
- `tasks_ai/commands/unarchive.py:33-46` creates a worktree when unarchiving.
- `tasks_ai/pipeline_hooks.py:430-448` and `tasks_ai/gitleaks.py:176-194` create
  detached temporary snapshot worktrees and remove them in `finally` blocks.
- `tasks_ai/pipeline_hooks.py:464-481,517-521` creates a detached temporary
  production-check worktree and removes it in `finally`.

### Promotion and branch switching

- `tasks_ai/commands/move.py:203-274` invokes merge/promotion before the physical
  task-folder move.
- `tasks_ai/git_service.py:1007-1046` creates `<id>-TESTING`, `<id>-STAGING`,
  and `<id>-PR` refs and merges them in the task worktree.
- `tasks_ai/git_service.py:1048-1093` selects task-local stage order and routes
  DONE through the provisioning funnel.
- `tasks_ai/git_service.py:459-552` serializes merges and checks out the target
  branch in the supplied worktree. Therefore promotion **switches the branch in
  place**; it does not add another task directory.
- `tasks_ai/git_service.py:1147-1217` demotion checks out each target ref in the
  same task worktree and returns to the base branch.
- `tasks_ai/pipeline_hooks.py:981-1003` merges default-branch changes into the
  task worktree when exiting TESTING.

### DONE and archival

- `tasks_ai/git_service.py:1135-1145` saves the task store after DONE and
  explicitly leaves the worktree in place for demotion.
- `tasks_ai/pipeline_hooks.py:1112-1118` records `DoneAt` on DONE.
- `tasks_ai/pipeline_hooks.py:1121-1137` tries automatic archival only on the
  transition into DONE.
- `tasks_ai/cli.py:566-595` attempts list-time auto-archive by parsing legacy
  activity-log lines.
- `tasks_ai/commands/move.py:36-55` enforces the seven-day grace period for an
  explicitly requested DONE -> ARCHIVED transition.
- `tasks_ai/pipeline_hooks.py:679-719` verifies the base branch is merged, then
  removes the task worktree on ARCHIVED.
- `tasks_ai/commands/unarchive.py:8-60` recreates a worktree and moves the task
  back to PROGRESSING.

### Cleanup, doctor, and reconcile

- `tasks_ai/worktree_manager.py:220-233` has an unregistered-directory remover,
  but this is a repair helper and is not the normal cleanup path.
- `tasks_ai/worktree_manager.py:238-281` removes a task worktree and optionally
  deletes its branch.
- `tasks_ai/worktree_manager.py:283-292` prunes only missing-directory registry
  entries.
- `tasks_ai/commands/cleanup.py:4-110` prunes, deletes merged branches, then
  removes merged task worktrees. The ordering and derived-branch logic prevent
  reliable reclamation of checked-out stage branches.
- `tasks_ai/commands/doctor.py:58-397` validates record/path consistency and
  reports structural guard anomalies; guard anomalies are explicitly not
  repairable (`doctor.py:18-19,333-345`).
- `tasks_ai/guard_engine.py:506-554` detects multiple worktrees for one ID,
  missing refs, path drift, and unregistered directories.
- `tasks_ai/utils.py:188-245` audits registry/filesystem disagreement.
- `tasks_ai/cli.py:1125-1323` implements reconcile scan, reconcile all, and
  reconcile single; it does not provide a general cleanup of completed task
  worktrees.

## Root-cause classification

| Finding | Classification |
|---|---|
| One stable task directory; promotion changes checked-out branch | **Intended behavior**, but stable naming is not the requested `<id>-worktree` invariant |
| Worktree retained after DONE | **Intended behavior** for demotion, but combined with weak archival automation it is a **cleanup-policy gap** |
| Pipeline auto-archive hook runs only on entry to DONE | **Historical bug** |
| List-time auto-archive parses obsolete activity format | **Historical bug / migration debt** |
| tasks-ai task 150 ARCHIVED but worktree retained | **Historical bug / migration debt** |
| `cleanup` deletes branches before removing checked-out worktrees | **Implementation bug** |
| Worktree manager masks checked-out stage branch as path basename | **Implementation bug** |
| not-the-news ID 143 has two paths; duplicate store IDs | **Migration debt / historical bug** |
| hammer-factory duplicate store ID 684 | **Current record inconsistency** |
| Hammer Agent builds in every checkout's `build/` | **Intended current behavior**, but contrary to the requested shared/temporary build convention |
| Physical `node_modules` and build copies | **Cleanup-policy/resource-management gap** |
| Shared writable `node_modules` symlinks | **Existing unsafe implementation**, not a safe target design |

## Required invariant and safe design

### Invariant

For every task ID in a repository:

1. There is **at most one registered Hammer task worktree**.
2. While the task is active, exactly one exists at
   `.task-worktrees/<id>-worktree`.
3. The path is independent of the checked-out stage branch.
4. The Git registry, filesystem path, and task record agree on task ID.
5. Active tasks have exactly one registered worktree; terminal tasks have zero
   after archival. DONE may temporarily retain one during the grace/demotion
   window, but it must have an explicit expiry owner and be reclaimed by
   automatic archival/cleanup.
6. No task may have two registered paths, regardless of branch or directory
   spelling.

### Atomic promotion

Use a repository-level worktree lock in the common Git directory, separate from
the shared task-store lock. Lock order must always be:

1. task-store lock (record read/claim),
2. repository worktree lock (registry/path ownership),
3. merge lock (ref updates),
4. filesystem/ref transaction.

Promotion algorithm:

1. Under the task-store and repository locks, resolve the unique registered path
   by task ID; reject if zero or multiple.
2. Verify the worktree is clean and its current branch/ref belongs to this task.
3. Create/update stage refs with expected-old SHA (`git update-ref <ref> <new>
   <old>`), so concurrent ref movement fails instead of overwriting.
4. In the same worktree, switch to the stage branch/ref using Git plumbing;
   preserve uncommitted user edits by refusing promotion when dirty, or by
   creating a named stash/backup with an explicit restore marker. Never use
   force checkout.
5. Verify new HEAD equals the stage ref and record the previous HEAD/ref.
6. Commit the task-record transition. On any failure after ref creation, restore
   the prior refs with expected-old SHA and checkout the prior branch. The
   task-store staged-copy mechanism (`commands/move.py:276-347`) already provides
   a useful transaction boundary.

Git cannot make a branch checkout plus several ref updates a single filesystem
transaction. The safe equivalent is a small journal: record old branch/SHAs and
new target SHA under the repository lock, perform each compare-and-swap, then
commit the task record; recovery reads the journal and rolls back incomplete
promotions.

### Atomic cleanup

1. Acquire task-store lock, then repository worktree lock.
2. Match by task ID and stable path, never by branch basename.
3. Refuse removal if the worktree is dirty or contains untracked user work.
   `git worktree remove` without `--force` is the safe primitive.
4. Verify the task branch and all stage refs are merged to the retained backup
   branch/main as required by policy.
5. Remove the worktree, then delete only the exact task-owned refs. A failure
   after worktree removal is safe to retry because the stable task record and
   refs remain the source of truth.
6. Archive should remove the worktree in the same locked transaction as the
   record move, with a journal for retry. DONE archival should be a scheduled
   scan over `DoneAt`, not an event-only hook.

## Cache/dependency classification and target layout

### Current canonical copies

Canonical main checkouts currently contain:

- `tasks-ai`: `venv` (145,678,336 allocated bytes),
  `.kilo/node_modules` (6,852,608), `.pytest_cache`, `.ruff_cache`, and Python
  `__pycache__` directories.
- `hammer-agent`: `build/` (180,367,360 allocated bytes), `build-release/`, and
  Python `__pycache__` directories; no common `/tmp/hammer-agent/` build folder.
- `hammer-factory`: `.venv` (86,437,888 allocated bytes), `.pytest_cache`,
  `.ruff_cache`, and `__pycache__` directories.
- `deckkit-feeds`: canonical `node_modules` (102,170,624 allocated bytes).
- `epic-sales-desk`: canonical `node_modules` (767,680,512 allocated bytes).
- `not-the-news`: canonical root `node_modules` (537,976,832 allocated bytes),
  `worker/node_modules` (476,577,792), and `.kilo/node_modules` (59,928,576).
- No canonical standalone `.npm`, `.pnpm-store`, `.yarn`, `.m2`, `.rustup`,
  `.nuget`, `.cache`, `.mypy_cache`, `.tox`, `.nox`, `.next`, `.turbo`,
  `.parcel-cache`, `target`, or `out` directory was found below
  `/home/vscode/git`. Five nested `node_modules/.cache` directories exist and
  are inventoried below; they are tool caches inside dependency trees, not
  standalone project caches.

### Exact recognized totals

The following totals use each recognized directory once, excluding recognized
category descendants. Logical bytes are file content sizes; allocated bytes are
`st_blocks * 512`.

| Category | Count | Main | Worktree | Logical bytes | Allocated bytes | Symlink dirs | Hardlink entries |
|---|---:|---:|---:|---:|---:|---:|---:|
| `node_modules` | 36 | 18 | 18 | 3,246,967,291 | 3,635,482,624 | 18 | 16 |
| `build` | 32 | 9 | 23 | 1,197,228,501 | 1,220,411,392 | 0 | 0 |
| `dist` | 10 | 3 | 7 | 44,718,654 | 45,105,152 | 0 | 0 |
| `__pycache__` | 422 | 69 | 353 | 95,082,946 | 108,072,960 | 0 | 0 |
| `.venv` | 4 | 3 | 1 | 331,398,766 | 363,913,216 | 0 | 9,253 |
| `venv` | 2 | 2 | 0 | 240,143,291 | 285,478,912 | 0 | 5 |
| `.ruff_cache` | 99 | 7 | 92 | 946,054 | 5,160,960 | 0 | 0 |
| `.pytest_cache` | 92 | 9 | 83 | 1,579,313 | 3,096,576 | 0 | 0 |
| `.cache` (nested in `node_modules`) | 5 | 3 | 2 | 956,550,325 | 981,377,024 | 0 | 8 |
| `.gradle` | 3 | 3 | 0 | 29,506,618 | 29,630,464 | 0 | 0 |
| `vendor` | 1 | 1 | 0 | 7,554 | 16,384 | 0 | 0 |
| `.cargo` | 1 | 1 | 0 | 131 | 4,096 | 0 | 0 |

The inventory's exact path list is authoritative. Structural duplication groups
are also recorded. Important groups:

- 18 task `node_modules` directories are symlinks: five in
  `epic-sales-desk`; six root plus five worker copies in `not-the-news`.
- Three `tasks-ai/.kilo/node_modules` copies have the same file count and logical
  size (main and two backups).
- Seventeen tasks-ai `.pytest_cache` copies have the same file count and logical
  size; Ruff has 15 such structural groups.
- Seven `epic-sales-desk/scripts/build` and fourteen
  `not-the-news/scripts/build` directories are structural copies. These are
  tracked source scripts named `build`, not disposable build outputs, and must
  not be redirected or shared as caches.
- `hammer-agent` has three physical Meson build directories:
  canonical `build` plus worktrees 45 and 49. The two worktree copies are about
  180 MiB allocated each.

Structural equality is **not** byte-for-byte equality. A full content hash of
all 6.8 GB was attempted and exceeded 16 minutes; a second parallel hash pass
also hit a transient `OSError [Errno 22]` while reading one dependency file.
The compact inventory therefore records exact symlink identity and structural
equality (relative path set, file kind, file size, and symlink target). No tree
is claimed byte-identical unless it is literally the same symlink target.

### Classification

| Category | Classification | Reason |
|---|---|---|
| Package-manager download caches (`.npm`, `.pnpm-store`, Yarn cache, pip cache, Cargo registry cache, Gradle cache, Maven `.m2`, NuGet HTTP cache) | **Safe writable share with package-manager locking** | They are designed as caches, but the package manager must own concurrency; use its configured shared cache, not a hand-made symlink if the tool supports a cache path |
| `node_modules` | **Unsafe to share as writable dependency tree** | Lockfile drift, install scripts, native builds, and partial installs race/corrupt; keep per worktree or use immutable content-addressed install layouts |
| `.venv` / `venv` | **Unsafe to share writable** | Absolute shebangs, compiled extensions, package mutation, and version drift; share only as immutable, version-keyed environments |
| `vendor` | **Should remain per worktree** unless vendored source is tracked | Often source, not cache; the observed directory is tracked |
| `build`, `dist`, `out`, `target`, `.next`, `.turbo`, `.parcel-cache` | **Should remain per worktree** | Outputs are branch/config-specific and are commonly rewritten concurrently; redirect to isolated temporary locations |
| `.pytest_cache`, `.ruff_cache`, `.mypy_cache`, Python `__pycache__` | **Safe read-only share** only if tools are prevented from writing; otherwise **per worktree** | These tools write metadata; sharing writable copies risks corruption, while read-only sharing often invalidates the cache |
| `.gradle` project directory | **Unsafe writable share** | Gradle project caches contain project-specific state; share the user-home cache only through Gradle's own locking |
| `coverage` | **Per worktree or isolated temporary output** | Result files are run-specific |
| Tool-specific caches | **Classify individually** | Must inspect tool semantics; default to per-worktree if writable and unknown |

### Proposed target layout

For a repository with canonical root `R`:

```text
R/.task-worktrees/<id>-worktree/             # stable task checkout
R/.hammer-cache/                              # canonical, tool-supported caches only
R/.hammer-deps/                               # immutable/dependency stores, if supported
/tmp/<project>/<worktree-id>/build/            # isolated build outputs
/tmp/<project>/<worktree-id>/test-output/      # isolated test/coverage output
```

Rules:

- Symlink only caches whose tool supports concurrent shared access and whose
  canonical copy already exists. If the canonical copy is absent, create it as
  part of the implementation task, not as an implicit side effect of mounting.
- Never symlink writable `node_modules`, `.venv`, or `vendor` trees to the main
  checkout. Prefer package-manager stores or immutable version-keyed
  dependencies.
- Redirect build/test output to `/tmp/<project>/<worktree-id>/`, where
  `<worktree-id>` is the stable task ID plus a short repository hash to avoid
  cross-repository collisions. Cleanup removes this directory with the archived
  task.
- Use an advisory lock per canonical cache and per build directory. The build
  lock must not be the shared task-store lock; unrelated tasks must build in
  parallel.
- A build directory must include the branch/ref identity if a task worktree can
  switch branches in place; otherwise stale objects can cross branch switches.
  Preferred path: `/tmp/<project>/<worktree-id>/<branch-hash>/`.
- Cleanup of `/tmp` outputs is best effort and idempotent. Never use it as the
  only copy of source or dependencies.
- Git ignores `.task-worktrees/` already (`tasks-ai/.gitignore:24`). The target
  implementation must add ignores for `.hammer-cache/`, `.hammer-deps/`, and
  any project-local cache symlinks; symlinks themselves should not be tracked.
- On Windows, directory symlinks require Developer Mode or elevation. Use
  junctions only after testing Git and tool behavior, or skip sharing there.
- Preserve user edits: cleanup must refuse dirty worktrees and untracked files;
  it must not use `worktree remove --force` for routine cleanup.

## Hammer Agent build/temp behavior

- `hammer-agent/Makefile:5` defaults `BUILD_DIR` to `build`.
- `hammer-agent/scripts/check.sh:10-40,109-140` runs Meson setup and Ninja in
  that directory, then `scripts/check.sh:177-205` runs Meson tests there.
- `hammer-agent/AGENTS.md:64-77` documents only named in-checkout presets.
- `hammer-agent/tests/acceptance/test_parallel_workflows.py:50-72` uses a
  per-test temporary `BUILD_DIR`; this proves `BUILD_DIR` is overridable but not
  that a shared `/tmp/hammer-agent/` convention exists.
- `hammer-agent/src/system/tempfiles.c:99-123` creates
  `$TMPDIR/hammer-agent-XXXXXX`; cleanup at `:53-68` removes tracked files and
  attempts to remove empty directories on normal exit/atexit.
- `hammer-agent/tests/e2e/harness.py:68-83` separately creates
  `hammer-agent-e2e-*` scratch directories and removes them via atexit.
- At the audit snapshot there were 17-18 `/tmp/hammer-agent-*` directories using
  about 1.8 MiB. They are process/e2e scratch directories, not build caches.
  Their survival indicates abnormal process termination or non-empty residual
  content; normal process cleanup only `rmdir`s empty directories.

The requested convention is therefore **requested but not implemented**.

## Authoritative documentation consulted

These sources distinguish caches from installed dependencies and build outputs:

- npm cache/config and install behavior:
  https://docs.npmjs.com/cli/v10/using-npm/config#cache and
  https://docs.npmjs.com/cli/v10/commands/npm-cache
- Yarn Classic cache:
  https://classic.yarnpkg.com/en/docs/cli/cache
- pnpm store and store path:
  https://pnpm.io/cli/store and https://pnpm.io/store-path
- pip cache command and caching topic:
  https://pip.pypa.io/en/stable/cli/pip_cache/ and
  https://pip.pypa.io/en/stable/topics/caching/
- Python virtual environments (environment-local installed packages):
  https://docs.python.org/3/library/venv.html
- Cargo environment variables (`CARGO_HOME`, registry/git caches, target dir):
  https://doc.rust-lang.org/cargo/reference/environment-variables.html
- Go build cache and module cache:
  https://go.dev/doc/faq#go-build-cache and https://go.dev/ref/mod
- Gradle directory layout (user-home caches versus project `.gradle`):
  https://docs.gradle.org/current/userguide/directory_layout.html
- Maven lifecycle/repository behavior:
  https://maven.apache.org/guides/introduction/introduction-to-the-lifecycle.html
- CMake binary/source directory separation:
  https://cmake.org/cmake/help/latest/manual/cmake-buildsystem.7.html#binary-and-source-dir
- Ninja build files:
  https://ninja-build.org/manual.html
- NuGet global packages and HTTP cache:
  https://learn.microsoft.com/en-us/nuget/consume-packages/managing-the-global-packages-and-cache-folders
- Meson setup/build commands:
  https://mesonbuild.com/Commands.html

## Recommended follow-up tasks

1. **Implement stable worktree ownership:** path
   `.task-worktrees/<id>-worktree`, registry lookup by ID, and a repository
   worktree lock. Add migration for existing `<id>-PROGRESSING` and legacy
   `<id>-slug>` paths; migration must refuse ambiguous IDs (not-the-news 143).
2. **Fix archival and cleanup:** schedule DONE expiry from `DoneAt`, repair the
   event/list auto-archive paths, remove worktrees before deleting checked-out
   refs, never force-remove dirty worktrees, and make cleanup idempotent.
3. **Add cleanup ledgers/approval for the measured retained worktrees:** the
   123 completed/rejected task worktrees and about 1.25 GiB identified here need
   per-task evidence of merge state, dirty state, backup ref, and explicit
   approval before mutation.
4. **Introduce isolated build outputs:** adapt Hammer projects to accept
   `/tmp/<project>/<worktree-id>/<branch-hash>/build`, with deterministic cleanup
   and per-directory locks. Do not claim the convention exists until tests prove
   it.
5. **Adopt tool-owned shared caches selectively:** configure npm/pnpm/Yarn/pip/
   Cargo/Gradle/Maven/NuGet cache locations, but do not symlink writable
   dependency trees. Add a lockfile/content hash to detect branch drift.
6. **Resolve duplicate store records:** hammer-factory 684, not-the-news 135/59,
   and task-ID 143's two registered paths.
7. **Add cross-project disk reporting:** `tasks status --all` should report
   retained completed worktrees, cache/build bytes, and missing canonical cache
   targets without mutating them.
8. **Add crash recovery:** journal active promotions/cleanups and reclaim stale
   temporary worktrees/directories on startup under locks.

## Disk pressure

The filesystem began this audit at 100% capacity with 253,952 bytes free. During
the read-only inspection, external activity freed space; the final snapshot was
about 4.8 GiB free (89% used). The evidence commands themselves did not delete
repository data. This audit created only the two small files under
`audit/task-717/` in the dedicated worktree.

## Validation status

No full-repository validation was run, as instructed. This was a read-only
research task; the only verification performed was JSON parsing, artifact size
checks, and a final protected-file hash/diff check.
