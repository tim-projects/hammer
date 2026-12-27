# Task 691 — authoritative task/code dependency impact matrix

Audit date: 2026-12-15<br>
Source revision: `d31aa13f0b0ba27e2361ce2e2a0390f596575f42`<br>
Board snapshot generated at: `2026-12-16T05:21:30Z`<br>
Snapshot manifest: `audit/task-691/board-snapshot.json`<br>
Scope: read-only repository and board analysis; no task/code runtime behavior changed.

## 1. Decision summary

The breaking split has two different implementation domains:

1. **New pipeline domain** — implement the final `task-workflow` as a physically separate time-management lifecycle, and implement `code-workflow` as the existing implementation pipeline. This requires workflow registry, state, gate, hook, creation, routing, read-surface, CLI, and documentation changes.
2. **Legacy migration domain** — transform existing code-work records without changing their identity, content, relationships, folder names, branches, worktrees, Git refs, or history. This requires a standalone, dry-run-first script plus narrowly scoped compatibility-marker handling.

The current implementation does **not** yet provide separate behavior per registered workflow. `tasks_ai/workflows.py` assigns every workflow the same default transition set, `tasks_ai/pipeline.py` chooses gates only by target physical state, and `tasks_ai/cli.py` registers the same hooks for every record. Renaming the two workflow identities alone would therefore not create the approved task/code separation.

### Required final identities

- New time-management record: `Ty=task`, `Wf=task-workflow`, `Wv=1`.
- Code record: `Ty=code`, `Wf=code-workflow`, `Wv=1`.
- `generic-task-workflow` and `code-delivery-workflow` must not remain in the final registry.
- Other registered type workflows are outside this task/code change.

## 2. Classification and change ownership

| Classification | Meaning |
|---|---|
| **P** | Required by the new task/code pipeline. |
| **M** | Required only for safe legacy migration. |
| **P+M** | Required by the new contract and by records crossing the migration boundary. |
| **U** | Unaffected or only a compatibility/documentation consequence. |
| **R** | Risk or non-code constraint that downstream implementation must honor. |

## 3. Authoritative impact matrix

### 3.1 Workflow registry and dispatch

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| A01 | `tasks_ai/workflows.py:97-123` | Registry defines `task` as `generic-task-workflow` and `code` as `code-delivery-workflow`. The task definition uses `_code_stage` and code-pipeline-shaped stages. | P+M | Replace with `task-workflow` and `code-workflow`; define genuinely distinct task stages/transitions/artifacts/gates and preserve the code pipeline contract. | Registry identity tests and every routing consumer change. |
| A02 | `tasks_ai/workflows.py:71-94` | `_definition()` gives every workflow the same `DEFAULT_ALLOWED_TRANSITIONS` unless transitions are explicitly supplied. Stage declarations do not drive runtime gates. | P | Supply per-workflow transition matrices and make runtime dispatch consume workflow-owned transitions and gates. | A workflow-specific illegal-transition test must fail before the new task workflow is considered complete. |
| A03 | `tasks_ai/workflows.py:204-222` | `WORKFLOW_REGISTRY` and `workflow_by_identity()` are metadata-authoritative. | P+M | Keep one final definition per public type; resolve only the final identities. | Registry uniqueness/version tests. |
| A04 | `tasks_ai/workflows.py:225-248` | `workflow_for_metadata()` is the central metadata router. It rejects partial `Wf/Wv` but falls back to type when **both** are absent (`:234-235`), and defaults missing `Ty` to `task` (`:235`). | P+M | For `Ty=task`, both absent must be a migration-required error, not a fallback; missing `Ty` must never become task. Preserve fail-closed behavior for partial, unknown, and mismatched values. | Existing invalid-workflow tests must add missing-both and missing-`Ty` variants and assert no mutation. |
| A05 | `tasks_ai/workflows.py:251-257` | `workflow_metadata()` persists selected identity/version on create and conversion. | P | Return `task-workflow@1` for `task`, `code-workflow@1` for `code`. | Create/modify persistence tests. |
| A06 | `tasks_ai/constants.py:78-79` | Public types already include all eight values. | U | Keep the type set unchanged. | Existing eight-type choice test remains valid. |
| A07 | `tasks_ai/constants.py:80-105` | One global `STATE_FOLDERS`/`PIPELINE_STAGES` list contains only implementation-pipeline states. | P | Add the approved physical time-management states (`TEMPLATE`, `PLANNED`, `SCHEDULED`, `ACTIVE`, `DONE`, `CANCELLED`, `BLOCKED`) in a workflow-specific model; do not overload code-only states. | Board folder, move, doctor, list, status, and cleanup tests. |
| A08 | `tasks_ai/constants.py:106-146` | One global transition map is used as the fallback for every workflow. | P | Replace fallback with workflow-owned transition data for task and code; leave unrelated types unchanged. | Cross-type transition matrix tests. |

### 3.2 Creation and modification

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| B01 | `tasks.py:122-130`; `tasks_ai/commands/create.py:20-42` | `create` defaults to `Ty=task`; the help lists types but not their distinct meanings. | P | Default remains the public `task` type, but it must now create a time-management record with `task-workflow@1`. Update help to distinguish task from code. | All default-create tests must stop assuming code-pipeline behavior. |
| B02 | `tasks_ai/commands/create.py:108-181` | Primary record persists `Ty`, `Br`, record version, and registry-selected `Wf/Wv` under the store lock. | P+M | Keep atomic creation; persist final task/code identities and task time-management metadata for `task`. | Creation metadata and rollback tests. |
| B03 | `tasks_ai/commands/create.py:135-140,255-347` | Every non-epic create allocates two IDs and creates a second `Ty=task` “Write user tests” record. This silently turns code-like work into legacy task work and would manufacture time-management records after the split. | P | Type-specific pairing is required. Recommended final contract: `task` creates one time-management record; `code` keeps the companion but the companion is `Ty=code`/`code-workflow`; epic remains one record. Confirm this pairing policy in the task/workflow implementation before release. | `tests/test_epic_task_type.py:64-73`, `tests/test_lazy_task_creation.py:68-122`, `tests/test_pairing.py:27-53`, and every default-create test. **Highest hidden-dependency risk.** |
| B04 | `tasks_ai/commands/create.py:262-298,336-337` | Companion naming, parent ID, branch, metadata, and output hard-code `task`. | P | Derive companion type/workflow from the parent contract; never label a code companion as a time-management task. | Pairing and companion metadata tests. |
| B05 | `tasks_ai/commands/modify.py:63-80` | Type conversion uses metadata `Ty` and replaces `Wf/Wv`, but does not update historical folder name. | P+M | Conversion must select final workflows, validate task-specific metadata, and have an explicit historical-name compatibility policy. | Conversion tests must check identity, workflow, folder, relationships, and content. |
| B06 | `tasks_ai/commands/modify.py:116-134` | Research/notes/progress mutation is workflow-neutral. | U | Preserve content mutation semantics. | No task/code-specific change except new metadata validation if required. |
| B07 | `tasks_ai/commands/modify.py:135-287` | Review, audit, proof, regression-check, and approval metadata are implemented as universal task-record fields. | P | Reject or hide code-only review/approval operations for `task-workflow`; retain them for `code-workflow`. | Task workflow must not require `Rc`, `Reviewed`, `Ap`, patches, or PR approval. |

### 3.3 Move and pipeline routing

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| C01 | `tasks_ai/pipeline.py:30-42` | Enabled gates depend only on target physical state, so code gates apply regardless of workflow. | P | Make gate selection workflow-aware; task workflow must omit testing/review/PR/provisioning/audit/approval gates. | One code-only target transition must be rejected for `task-workflow`. |
| C02 | `tasks_ai/pipeline.py:44-51`; `tasks_ai/commands/move.py:113-121` | Move resolves legal transitions from persisted workflow metadata. | P | Keep metadata-authoritative routing but supply and enforce the final per-workflow transition matrix. | Missing/partial/unknown metadata must block before folder or metadata mutation. |
| C03 | `tasks_ai/pipeline.py:53-77` | Duplicate transition check exists in `PipelineService` and `move_logic`; errors default the next state to `PROGRESSING`. | P | Remove workflow-irrelevant fallback and report the actual task-workflow next action. | Transition error tests. |
| C04 | `tasks_ai/pipeline.py:79-268` | Gate implementation is code-pipeline-specific: stage refs, audit integrity, main divergence, PR/provisioning ancestry, mandatory verification. | P | Gate by workflow. Task workflow requires only task-specific gates; code workflow retains this implementation. | Separate task and code gate suites. |
| C05 | `tasks_ai/commands/move.py:123-149` | PR approval/exit and provisioning merge execute before the general forbidden-transition check for any record in those states. | P | Make these blocks explicitly code-workflow-only and impossible for task states. | A malformed task cannot trigger PR provisioning logic. |
| C06 | `tasks_ai/commands/move.py:151-189` | General transition and pipeline-gate validation is shared. | P | Dispatch through the resolved workflow and reject unsupported target states without mutation. | Illegal code-state transition regression for task. |
| C07 | `tasks_ai/commands/move.py:191-274` | All exit hooks and Git merge transitions run for every record. | P | Select code-only hooks/merges only for code workflow; task moves must use task lifecycle actions. | Ensure task move creates no branch/worktree/ref when the task contract does not require it. |
| C08 | `tasks_ai/commands/move.py:275-330` | Physical state-folder move and metadata update are shared. | P | Support task-specific physical folders/states atomically while retaining state/metadata consistency. | Every state-folder pair and interrupted move test. |
| C09 | `tasks_ai/pipeline.py:367-394` | Demotion/promotion index uses the global `PIPELINE_STAGES`. | P | Use the resolved workflow’s state order. | Task demotion/promotion tests. |

### 3.4 Naming and worktrees

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| D01 | `tasks_ai/utils.py:170-185` | Branch derivation is already type-independent (`<id>-PROGRESSING`); folder derivation embeds type (`<id>-<type>-<slug>`). | P+M | Keep canonical branch derivation unchanged. New records use final folder type. Migrated legacy records retain historical folder names. | Naming tests must distinguish canonical new names from preserved migrated names. |
| D02 | `tasks_ai/utils.py:307-319` | `parse_filename()` defaults an unparseable name to `task`; type consumers use it as a fallback. | P+M | Never use a filename fallback to classify workflow or migrate. Missing/ambiguous metadata must fail closed. | Malformed/partial metadata tests. |
| D03 | `tasks_ai/task_service.py:12-61` | Numeric-ID resolution scans folders and then metadata; duplicate selection can be heuristic. | P | Resolution may locate a record but must not assign workflow semantics from its folder. | Duplicate-ID and type-conflict tests. |
| D04 | `tasks_ai/worktree_manager.py:26-81,120-210` | Worktree ownership is keyed by numeric ID and branch, not type; task worktrees are created on demand. | P+M | New code records retain current worktree behavior. Task-workflow records should not require implementation worktrees. Migration must not invoke or alter this manager. | Code worktree suite remains; task suite asserts no accidental code worktree. |
| D05 | `tasks_ai/commands/mount.py:7-30` | `mount` always creates/synchronizes a Git worktree. | P | Make mount workflow-aware or reject it for a workflow that does not use code worktrees. | Task mount behavior test. |
| D06 | `tasks_ai/commands/unarchive.py:8-61` | Unarchive directly creates a worktree and moves the folder without normal pipeline routing. | P+M | Route through workflow rules; never create/move worktrees as part of standalone metadata migration. | Unarchive and migration non-interference tests. |

### 3.5 Review, audit, verification, and approval

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| E01 | `tasks_ai/commands/review.py:77-211`; `tasks_ai/commands/audit.py:9-88`; `tasks_ai/commands/verify.py:6-45` | Review/audit/verify are keyed to the implementation `REVIEW` state and patch diffs, with no workflow check. | P | Permit only for workflows that own patch review; task workflow must reject these operations without creating artifacts. | Task workflow code-artifact absence tests. |
| E02 | `tasks_ai/pipeline_hooks.py:278-309` | Entering REVIEW resets patch-review metadata and instructs the code review flow. | P | Make hook registration workflow-specific. | Task transition cannot enter REVIEW. |
| E03 | `tasks_ai/pipeline_hooks.py:513-573` | PR patch refresh and REVIEW diff generation are code-only. | P | Register only for code workflow. | Task board remains free of patch artifacts. |
| E04 | `tasks_ai/pipeline_hooks.py:902-975` | Early-state cleanup deletes review artifacts and resets code gates. | P | Apply only to workflows that own those artifacts; task cleanup must not erase unrelated task metadata. | Round-trip task metadata test. |
| E05 | `tasks_ai/pipeline_hooks.py:947-975` | Missing patch artifacts are regenerated for any task entering STAGING/DONE. | P | Code-only. | Task does not trigger regeneration. |
| E06 | `tasks_ai/approval.py` (all approval entry points); `tasks_ai/pipeline.py:270-355` | Approval and PR/provisioning validation are code-delivery behavior. | P | Keep for code workflow; reject for task workflow. | PR-approval cross-type test. |

### 3.6 List, show, status, current, and relationships

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| F01 | `tasks_ai/store_inventory.py:65-127` | Inventory resolves type from metadata then filename fallback and resolves workflow through `workflow_for_metadata()`. | P+M | Type/workflow output must be metadata-authoritative; missing/partial task metadata must be reported as invalid without a task fallback. | Missing-`Ty` and missing-workflow inventory tests. |
| F02 | `tasks_ai/commands/list.py:7-51` | List reports `type`, `workflow`, and version from inventory but does not explicitly label legacy migration state. | P+M | Report final workflow identity/version and a migration-required issue for legacy records before migration. | List compatibility test. |
| F03 | `tasks_ai/commands/show.py:10-41,84-160` | Show uses metadata `Ty` first, workflow resolver second, and prints `invalid` when resolution fails. | P+M | Preserve raw metadata, print exact final workflow, and expose migration-required state without guessing. | Show legacy/new discrimination test. |
| F04 | `tasks_ai/commands/status.py:23-105,108-202` | Status next actions and gate flags are implementation-pipeline-centric (`Run validation`, `Review patches`). | P | Render task-specific states, next actions, recurrence/time metadata, and gates. | Task status snapshot test. |
| F05 | `tasks_ai/commands/current.py:8-54` | Current reports metadata type and branch but no workflow. | P | Include workflow/version and task time metadata; avoid implying a code branch/worktree is required. | Current task output test. |
| F06 | `tasks_ai/commands/link.py:7-48`; `tasks_ai/commands/unlink.py:7-51` | Blocker relationships store the target **folder name**, while IDs are also resolved numerically. | M | Migration must not rename folders; therefore existing `Bl` strings remain valid and `Pt`/`Bl` values must be byte-preserved. | Before/after relationship equality test. |
| F07 | `tasks_ai/commands/delete.py:10-78`; `tasks_ai/commands/checkpoint.py:6-31` | Delete/unlink/checkpoint are not workflow-semantic, but delete invokes move to REJECTED. | P | Ensure REJECTED is legal for task workflow and deletion preserves the task/code distinction. | Task delete/checkpoint test. |

### 3.7 Doctor, cleanup, guards, and hooks

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| G01 | `tasks_ai/commands/doctor.py:40-74` | Doctor rejects old slug branches and treats records without `Wf/Wv` through the resolver fallback. | P+M | Report legacy task records as migration-required. Preserve historical branches exactly as required by the migration contract. | Doctor legacy marker and branch-preservation tests. |
| G02 | `tasks_ai/commands/doctor.py:135-178` | Doctor derives expected branch from metadata type and expected folder from metadata, but accepts **any** metadata/folder type mismatch by retaining the folder type (`:151-154`). | P+M | Tighten mismatch acceptance: preserve a historical folder only when the exact compatibility marker proves the migration. | Unmarked mismatch must be reported, not silently accepted. |
| G03 | `tasks_ai/commands/doctor.py:202-282` | Doctor can move/rewrite folders and repair metadata. | M | Migration itself must not call Doctor. Doctor may repair non-migration issues, but must never rewrite a migrated record’s historical folder/branch during migration verification. | Source-mutation verification. |
| G04 | `tasks_ai/commands/cleanup.py:26-36,38-111` | Cleanup blocks the whole board if any inventory record has `INVALID_WORKFLOW`, then removes Git branches/worktrees. | P | Distinguish task cleanup semantics from code cleanup; invalid legacy records must block only unsafe operations or provide a precise migration-required result. | Task cleanup test and legacy pre-migration behavior test. |
| G05 | `tasks_ai/guard_engine.py:43-49` | Guard branch convention accepts all eight public type slugs plus stage branches. | P+M | New code names are already accepted. Migration does not rename refs, so old task-derived branches must be assessed against the preserved branch, not rewritten. | Guard non-interference test. |
| G06 | `tasks_ai/guard_engine.py:58-100` | Guard cache schema has no task type or workflow column. | U | Do not add migration-specific cache mutation. The cache remains disposable and reconstructible from Git. | Guard cache rebuild suite remains independent of metadata migration. |
| G07 | `tasks_ai/cli.py:109-174` | The same global hooks are registered for all records, including validation, worktrees, review, PR, production, cleanup, and progress. | P | Replace with workflow-aware hook registration/dispatch or per-workflow hook sets. | Every hook must have task/code applicability coverage. |
| G08 | `tasks_ai/pipeline_hooks.py:61-147` | Guard/repair hooks are generic but assume implementation states and metadata. | P | Guard remains shared where structural; repair semantics become workflow-aware. | Task demotion repair test. |
| G09 | `tasks_ai/pipeline_hooks.py:163-213` | Validation hook requires code worktree, synchronization, and repository checks. | P | Code workflow only. | Task workflow does not invoke repository validation. |
| G10 | `tasks_ai/pipeline_hooks.py:331-510,651-807,809-1006` | Worktree, production, cleanup, sync, main protection, and missing-worktree behavior are implementation-specific. | P | Code workflow only unless the task contract explicitly defines an equivalent. | Task workflow must not mutate Git/worktrees. |
| G11 | `tasks_ai/hooks.py:10-33` | Hook registry keys hooks only by physical state, not workflow. | P | Extend dispatch to include workflow identity; state-only registration is insufficient. | Cross-workflow hook isolation test. |

### 3.8 CLI help, templates, and documentation

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| H01 | `tasks.py:122-168` | Create/modify type choices are current, but help does not explain task vs code semantics. | P | Document `task` as time management and `code` as implementation delivery. | CLI help coverage test. |
| H02 | `tasks.py:214-235` | Move help presents one implementation pipeline for every type. | P | Present workflow-specific legal states and gates. | Help snapshot test. |
| H03 | `tasks_ai/help_text.py:1`; `tasks_ai/constants.py:181` | Agent guidance describes one global implementation pipeline. | P | Explain final task/code workflows and task-specific states; other workflow help may remain concise. | Agent guidance/help test. |
| H04 | `tasks_ai/workflows.py:97-202` | Workflow definitions are the repository’s only template-like workflow templates; no standalone template directory exists. | P | Treat these definitions as the templates and make their contracts real. | Registry contract tests. |
| H05 | `README.md:1-14,49-74,119-147,172-199` | README presents Hammer as one code pipeline and says types are only task/issue/docs/epic. | P | Update user-facing type list and explain task vs code workflows. | Documentation/help coverage test. |
| H06 | `README.md:129-132` | README says normal tasks/issues retain automatic paired user-test tasks. | P | Publish the final type-specific pairing policy. | README content test. |
| H07 | `docs/spec-worktrees.md:31-88,302,433,496` | Spec describes one canonical implementation pipeline and hook map. | P | Add the task/code routing boundary and identify code-only worktree behavior. | Spec review. |
| H08 | `docs/TROUBLESHOOTING.md:38-110,157-213,304-338` | Troubleshooting assumes all tasks need validation, worktrees, review, and merge. | P | Add task-workflow next steps and code-workflow-only diagnostics. | Documentation review. |
| H09 | `docs/VNEXT_MIGRATION.md:1-16,65-166,353-403` | This is the older **store-layout/record-version** migration, not the new task/code migration. It performs Git renames/commits, which the new standalone script must not do. | R | Keep distinct; do not reuse its Git-mutating procedures for task/code migration. | Prevent accidental requirement contamination. |
| H10 | `AGENTS.md` (entire file) | Repository guidance describes one implementation pipeline. Tracked main content and the separately protected dirty-root user edit are different byte scopes; neither was changed by this audit. | R | Preserve the tracked main blob and protected root byte-for-byte. Any future wording update must be separately authorized and must not be part of the migration script. | Tracked main-content SHA-256: `694199e8799982368964380749114f7ddb85f06e15b0d83c7f999387956d2f85`; protected-root SHA-256: `e41bc0b924dad5066f14acb5a641ffc284e1c5d4656830046b86f68a1e80d34e`. |

### 3.9 Tests and fixtures

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| I01 | `tests/test_workflow_registry.py:26-72,104-172` | Registry tests assert the current route, but the mismatch literal is `code-delivery-workflow`; missing-both metadata is not tested. | P+M | Update final identities; add task missing-both, partial, missing-`Ty`, unknown, and mismatched no-mutation cases. | Direct registry suite. |
| I02 | `tests/test_task_662_user_tests.py:16-25,61-160` | User test map expects `generic-task-workflow` and `code-delivery-workflow`; invalid variant uses the old code identity. | P+M | Replace expected identities and preserve fail-closed/doctor/cleanup coverage. | Direct user suite. |
| I03 | `tests/test_epic_task_type.py:16-35,54-103` | Default helper uses `task`; normal task/issue pairing expects three task-named folders; conversion to epic expects metadata replacement without folder rename. | P | Update pairing expectations for task/code; retain epic single-record behavior. | Pairing and conversion suite. |
| I04 | `tests/test_lazy_task_creation.py:38-58,68-139` | Default create is assumed to create a primary and a task companion with no Git state. | P | Assert final type-specific count/types and no accidental code Git state for task. | Creation suite. |
| I05 | `tests/test_pairing.py:27-53` | Default create expects a task-named implementation folder. | P | Use explicit type and assert code companion naming/workflow. | Pairing suite. |
| I06 | `tests/test_task_naming_user.py:45-62,73-102` | Default create expects `<id>-task-...` folder and `<id>-PROGRESSING` worktree. | P | Use explicit type; split new canonical naming from migrated historical naming. | Naming suite. |
| I07 | `tests/test_backlog_to_rejected.py:14-65` | Default-created record must have `Ty=task`; rejection path exercises implementation metadata. | P | Keep type assertion but ensure task rejection is task-workflow legal and no code-only gate is required. | Task rejection suite. |
| I08 | `tests/test_dev_isolation.py:180-207` | Hand-written real-store fixture has `Ty=task` but no `Wf/Wv`. | P+M | Make explicit final code or legacy-marker fixture according to scenario; missing-both task must no longer resolve silently. | Dev isolation suite. |
| I09 | `tests/test_repo_provisioning.py:69-127` | Hand-written PR/provisioning fixture uses `Ty=task` without `Wf/Wv`. | P+M | Change to final code metadata or an explicitly marked legacy code fixture. | Provisioning suite. |
| I10 | `tests/test_synthetic_audit_patch_removal_user.py:79-95` | REVIEW patch fixture uses `Ty=task` without `Wf/Wv`. | P+M | Use code workflow metadata because the scenario is code patch review. | Audit patch suite. |
| I11 | `tests/test_vnext_migration_guide_user.py:110-134` | Old store-layout migration fixture uses `Ty=task` without `Wf/Wv` and later enters the code pipeline. | P+M | Treat as legacy code fixture with explicit marker; do not conflate with standalone task/code migration. | Existing vNext guide suite remains valid. |
| I12 | `tests/test_generate_task_inventory.py:18-75`; `scripts/generate_task_inventory.py:55-61,151-225` | Inventory uses `record_type="task"` as an audit-record category, and type falls back from `Ty` to a limited folder set. | U | Keep `record_type` meaning (it is not the public `Ty`); remove any inference used for migration selection. | Inventory/dependency-audit suites remain stable. |
| I13 | `tests/test_generate_dependency_audit.py:17-112`; `scripts/generate_dependency_audit.py:852-892` | Dependency audit uses `record_type="task"` and public `type` only as audit evidence. | U | Do not rewrite historical audit artifacts solely because public task semantics change. | Historical artifact tests remain stable. |
| I14 | `tests/test_all_transitions.py:22-87`; `tests/test_tasks.py:239-1302`; `tests/test_robustness.py:159-1858`; `tests/test_worktree_system.py:105-352` | Large suites create default task records and exercise implementation pipeline, worktrees, patches, PR, and provisioning. | P | Introduce a code-record fixture for code-pipeline assertions; add a separate task-workflow suite. Do not bulk-replace strings without classifying each scenario. | Broad regression surface; run focused suites first, then full suite. |
| I15 | `tests/test_status_reporting.py:29-212`; `tests/test_show_all.py:14-24`; `tests/test_show_complete.py:14-42` | Read-surface fixtures create default task records and assert type/workflow-shaped output. | P | Make expected workflow and task metadata explicit. | List/show/status consistency suite. |
| I16 | `tests/test_cli_endpoints.py:20`; `tests/test_cli_robustness.py:30-54`; `tests/test_error_reporting.py:41`; `tests/test_usage_next_steps.py:14` | CLI create/error tests inherit the default type’s semantics. | P | Update expected messages only where task/code behavior intentionally differs. | CLI endpoint/error suite. |
| I17 | `test_pairing_logic.py:4-16`; `test_create_logic.py:4-15` | Standalone helper scripts hard-code `task` as implementation type and duplicate naming logic. | P | Update or remove as obsolete helper fixtures; do not use them as the naming authority. | Validator/file-reference checks. |

### 3.10 Additional production consumers identified by task 692

| ID | File:lines | Current dependency/evidence | Class | Required disposition | Test impact / risk |
|---|---|---|---|---|---|
| K01 | `tasks_ai/git_service.py:343-352` | `get_next_logical_state()` derives the next promotion target from the global code `PIPELINE_STAGES`. | P | Use the resolved workflow's state order; task workflow must not inherit code promotion targets. | Workflow-specific next-state test. |
| K02 | `tasks_ai/utils.py:600-688` | `perform_move()` and blocker-path lookup use global `STATE_FOLDERS` for physical placement and discovery. | P+M | Resolve physical folders from workflow-owned state models; metadata-only migration must not call either function. | Task physical-move and blocker-resolution tests. |
| K03 | `tasks_ai/task_id_allocator.py:11-29` | Record high-water discovery scans only global `STATE_FOLDERS`; new task physical states must still participate in ID allocation. | P | Scan every workflow-owned physical state folder and preserve canonical metadata `Id` authority. | Cross-state ID allocation test. |
| K04 | `tasks_ai/guard_engine.py:266-310` | Remote and local task maps filter records through global `STATE_FOLDERS`. | P+M | Include task physical states in structural discovery, but apply code-only branch/worktree anomaly rules only to code workflow. | Task and code guard-map isolation tests. |
| K05 | `tasks_ai/audit.py:8-175` | Patch generation, freshness checks, hashing, and audit verification are code-review artifacts. | P | Code workflow only; task workflow must neither generate nor require patch audits. | Task artifact-absence test. |
| K06 | `tasks_ai/review_paths.py:7-31` | Canonical review patch, audit, diff, and receipt paths are code-review artifacts. | P | Code workflow only; task workflow must not create or resolve these paths. | Task path-isolation test. |
| K07 | `tasks_ai/cli_engine.py:91-99` | `find_task()` searches every global `STATE_FOLDERS` location before resolving metadata. | P+M | Search all workflow-owned physical folders, but never infer workflow identity from the folder found. | Duplicate and cross-workflow resolution test. |
| K08 | `tasks_ai/__init__.py:1` | The package exports `TasksCLI`, the entry point through which all workflow-aware resolution and creation behavior is reached. | U | Keep the public export stable; route the exported CLI through the final workflow-aware implementation without changing this module's runtime behavior in the audit task. | Existing import and CLI contract tests. |
| K09 | `tasks_ai/cli.py:516-546` | `_clear_delete_marks()` sweeps all global state folders to remove workflow-neutral delete markers. | P | Sweep all workflow-owned physical folders; preserve metadata-only delete-marker semantics. | Cross-state delete-marker test. |
| K10 | `tasks_ai/cli.py:563-613` | `_auto_archive()` scans the global `DONE` folder and uses code-pipeline archive timing. | P | Select archive policy from workflow-owned DONE semantics; code retains current grace-period behavior. | Task/code archive-policy test. |
| K11 | `tasks_ai/cli.py:806-949` | Store initialization creates every global `STATE_FOLDERS` directory. | P | Create all workflow-owned physical state folders; task folders must not trigger code worktrees or Git state. | Fresh task/code store initialization test. |
| K12 | `tasks_ai/cli.py:1132-1170` | Reconcile scans global state folders and moves records whose metadata state disagrees with their physical folder. | P+M | Use workflow-owned folders; accept historical mismatches only when the exact compatibility marker proves the migration. | Unmarked mismatch and marked migration tests. |
| K13 | `tasks_ai/cli.py:1222-1229` | Archive-all starts only from the global `DONE` folder. | P | Select the resolved workflow's DONE/archive source; task and code archive policies remain distinct. | Workflow-specific archive-all test. |
| K14 | `tasks_ai/cli.py:1410-1417` | Undo restores a record to the global physical folder for its metadata state. | P | Restore to the workflow-owned physical folder without changing identity, relationships, or metadata. | Cross-workflow undo test. |
| K15 | `tasks_ai/cli.py:1459-1475` | Store-data detection treats any entry in global state folders as task data. | P | Recognize task data in all workflow-owned physical folders while excluding code-only artifacts. | Fresh and populated store detection tests. |
| K16 | `tasks_ai/watch.py:13-39,107-124`; `tasks_ai/commands/move.py:368` | Lifecycle monitoring maps only the global implementation states to watch statuses and publishes after every transition. | P | Resolve task-specific state mappings from the workflow model; preserve monitoring as an optional, non-blocking side effect for both workflows. | Task/code watch-status isolation and transition non-interference tests. |
| K17 | `tasks_ai/commit_whitelist.py:10-139`; `tasks_ai/git_service.py:430-444,507-523`; `repo.py:465-560,732-737,810-811` | Default-branch whitelist commits and merge handling are code-pipeline promotion infrastructure. | P | Code workflow only; task workflow must not invoke default-branch commits or code merge handling, and metadata-only migration must remain Git-non-interfering. | Code whitelist promotion and task non-interference tests. |

### 3.11 Board records and artifacts

| ID | Evidence | Finding | Class | Required disposition |
|---|---|---|---|---|
| J01 | `audit/task-691/board-inventory.jsonl:1-599`; `audit/task-691/board-snapshot.json` | At the timestamped snapshot, the board had **599 physical records** across all states; **447** were non-archived. These are evidence counts, not invariant totals or migration caps. | R | Board migration/discovery must scan the supplied board at execution time, not trust a filtered CLI listing or this snapshot count. |
| J02 | `audit/task-691/board-inventory.jsonl` (classification `legacy_task_candidate`) | At the timestamped snapshot, **333** records matched the legacy task-origin predicates: 317 had `Ty=task` with both `Wf/Wv` absent, and 16 had `Ty=task`, `Wf=generic-task-workflow`, `Wv=1`. | M | At migration execution time, recompute the exact candidate set from each record's metadata using the section 4 predicates; do not treat 333 as a fixed count or cap. |
| J03 | `audit/task-691/board-inventory.jsonl` (classification `code_workflow_candidate`) | At the timestamped snapshot, **4** records matched `Ty=code`, `Wf=code-delivery-workflow`, `Wv=1` (tasks 691, 693, 699, and 701). | M | At migration execution time, recompute the exact candidate set from each record's metadata using the section 4 predicates; do not treat 4 as a fixed count or cap. |
| J04 | `audit/task-691/board-inventory.jsonl` (classification `missing_type`) | **188** physical records have no `Ty`; 65 are non-archived. Their folders often say `task`, but folder inference is not an approved migration predicate. | R | Reject from the exact migration and report for separate disposition; never guess them into code. |
| J05 | `audit/task-691/board-inventory.jsonl` (classifications `other_type_missing_workflow`, `other_type_with_workflow`) | 72 non-task/code records have absent workflow metadata and 2 have their unrelated issue workflow metadata. Other type workflows are unaffected by this split. | U | Do not migrate them in the task/code script. Their existing fallback policy is outside task 691’s scope. |
| J06 | `audit/task-691/board-inventory.jsonl` | Every physical record currently uses `Br=<id>-PROGRESSING`; no current record stores a slug branch in metadata. | M+R | Preserve `Br`; do not rename branches or worktrees. |
| J07 | `audit/task-691/board-inventory.jsonl` | No current record has partial `Wf/Wv`, unknown workflow identity, or a type/workflow mismatch. | R | The script still must reject those states in fixtures and future boards. |
| J08 | `audit/task-587/*`; `audit/task-588/*`; `audit/task-589/*`; `audit/task-681/*` | Prior audit artifacts are immutable evidence and use historical type terminology. | U | Do not rewrite them merely to match the new public workflow names. |
| J09 | `list.json:1-1300` | Root `list.json` is a historical board snapshot containing task records. | U | Do not treat it as the live board or as a migration source. |

## 4. Exact metadata predicates

The predicates below are the authoritative selection contract. They use metadata only. Folder names, titles, branch names, record IDs, and CLI listing output are **not** selection inputs.

### 4.1 Final-record predicates

```text
NEW_TIME_MANAGEMENT_TASK:
  Ty == "task"
  Wf == "task-workflow"
  Wv == 1
  LegacyOrigin is absent

FINAL_CODE:
  Ty == "code"
  Wf == "code-workflow"
  Wv == 1
  LegacyOrigin is absent
```

A migrated record may have the same final `Ty/Wf/Wv` plus the marker below. The marker must not affect workflow routing.

### 4.2 Migration predicates

```text
LEGACY_TASK_CANDIDATE:
  Ty == "task"
  AND (
    (Wf is absent AND Wv is absent)
    OR
    (Wf == "generic-task-workflow" AND Wv == 1)
  )

OBSOLETE_CODE_CANDIDATE:
  Ty == "code"
  AND Wf == "code-delivery-workflow"
  AND Wv == 1
```

The predicates define mutually exclusive candidate sets and are the only records the script may transform. The migration must recompute those sets from each record's metadata at execution time; the timestamped ledger and counts are evidence snapshots, not invariant totals or migration caps.

### 4.3 Explicit compatibility marker

Use one exact metadata field on every transformed record:

```json
"LegacyOrigin": {
  "Type": "task",
  "Workflow": "generic-task-workflow"
}
```

for task-origin records, and:

```json
"LegacyOrigin": {
  "Type": "code",
  "Workflow": "code-delivery-workflow"
}
```

for records whose obsolete identity is being renamed.

The marker is provenance, not routing. Current tooling must understand it in this exact form:

- `LegacyOrigin.Type == "task"` permits a final `Ty=code` record to retain a historical `<id>-task-...` folder.
- Any other marker value, missing required marker member, or marker on an otherwise mismatched record is invalid and must be reported.
- New records do not carry the marker.

This explicit marker is needed because `tasks_ai/commands/doctor.py:151-154` currently accepts every metadata/folder type mismatch, not just historically migrated ones.

### 4.4 Fail-closed table

| Record shape | Classification | Action |
|---|---|---|
| `Ty=task`, `Wf=task-workflow`, `Wv=1`, no marker | New task | Untouched by migration. |
| `Ty=code`, `Wf=code-workflow`, `Wv=1`, no marker | Final code | Untouched by migration. |
| `Ty=task`, both `Wf/Wv` absent | Legacy task | Exact migration candidate. |
| `Ty=task`, `Wf=generic-task-workflow`, `Wv=1` | Legacy task | Exact migration candidate. |
| `Ty=code`, `Wf=code-delivery-workflow`, `Wv=1` | Obsolete code identity | Exact migration candidate. |
| `Ty=task`, exactly one of `Wf/Wv` absent | Partial | Reject; do not guess. |
| `Ty=task`, `Wf=task-workflow`, `Wv!=1` | Unknown version | Reject. |
| `Ty=task`, `Wf=generic-task-workflow`, `Wv!=1` | Mismatched version | Reject. |
| `Ty=task`, unknown `Wf` | Unknown identity | Reject. |
| `Ty=task`, `Wf` owned by another type | Type/workflow mismatch | Reject. |
| `Ty=code`, `Wf=code-workflow`, `Wv!=1` | Unknown version | Reject. |
| `Ty=code`, exactly one of `Wf/Wv` absent | Partial | Reject. |
| `Ty` absent | Missing type | Reject; do not infer from folder. |
| `Ty` unknown | Unsupported type | Reject. |
| Invalid JSON/non-object metadata | Malformed | Reject before mutation. |

Runtime routing after the split must also fail closed for missing/partial task workflow metadata. It must not use the current `workflow_for_metadata()` both-absent fallback for `Ty=task`.

## 5. Standalone migration safety contract

The script required by task 693 must satisfy every item below. These are concrete acceptance requirements, not optional guidance.

### 5.1 Boundary and operation constraints

1. **Standalone:** standard-library Python only; no import of `tasks_ai`, no `hammer` subprocess, and no dependency on Hammer internals.
2. **Explicit board:** require an explicit board path. Validate that it is a board directory and that expected state folders are visible. Do not default to the current repository or a shared store.
3. **No Git operations:** the script must not invoke Git; must not create, rename, delete, merge, push, fetch, checkout, commit, amend, reset, rebase, or prune refs/worktrees; must not read Git state as a selection input.
4. **No branch/worktree renaming:** only `meta.json` may change. `Br`, folder name, folder location, branch refs, worktree registration, and worktree paths remain byte-for-byte/structurally unchanged.
5. **No history rewrite:** never rewrite existing commits, blobs, refs, or task-store history. The script makes no commit; the operator reviews the resulting store diff separately.
6. **No broad delete/move:** do not move records between state folders and do not delete folders or artifacts.

### 5.2 Dry-run and exact selection

1. Dry-run is the default. Apply requires an explicit apply flag and an explicit board path.
2. Produce a deterministic plan before apply, sorted by board-relative path and record ID.
3. Each plan row states record path, before hash, exact predicate class, intended metadata delta, after hash, and disposition.
4. The plan includes separate candidate, untouched, and rejection ledgers. A rejection must state the failed predicate and required operator action.
5. Selection uses only the predicates in section 4 and is recomputed from metadata at execution time. A folder parsed as `task` never makes a record a candidate; a title containing “code” never makes a record a candidate. Snapshot counts are evidence only and must not cap or otherwise constrain the execution-time candidate set.
6. Unknown, partial, ambiguous, malformed, duplicate-ID, or mismatched metadata is rejected fail-closed and never guessed.

### 5.3 Backup, atomicity, and rollback

1. Before any apply write, create a verified backup outside the live state folders containing every target `meta.json` byte-for-byte, plus a manifest of original hashes and a machine-readable rollback journal.
2. Apply while holding the board’s shared `.hammer-lock` using an advisory file lock compatible with Hammer’s store lock. Dry-run must not create the lock file.
3. Write each replacement to a temporary file in the same directory, flush and `fsync` it, then atomically replace `meta.json`. Never write partial JSON in place.
4. Journal each step (`planned`, `backed_up`, `written`, `verified`, `rolled_back`, `complete`) so an interruption can be diagnosed and rolled back.
5. On an apply error, restore already-written files from the backup atomically, verify restored hashes, and exit nonzero with the rollback result.
6. Rollback must restore the exact original metadata bytes; it must not synthesize a “modernized” replacement.

### 5.4 Idempotency and preservation

1. A second dry-run after a successful apply reports zero candidates and no rejected selected records.
2. A second apply is a no-op.
3. Preserve byte-for-byte all Markdown parts, `activity.log`, review receipts, audits, proof, hash files, and sibling artifacts.
4. Preserve `Id`, `Ti`, `St`, `Br`, `Pr`, `Pt`, `Bl`, `Rr`, governance flags, and unknown metadata fields.
5. Preserve relationship values exactly. Because folders are not renamed, blocker references that store folder names remain valid.
6. Only the allowed metadata delta is applied:
   - task candidate: `Ty task→code`, `Wf→code-workflow`, `Wv→1`, add exact `LegacyOrigin`.
   - code candidate: `Wf code-delivery-workflow→code-workflow`, `Wv→1` (retain `Ty=code`), add exact `LegacyOrigin`.
7. Verify post-apply hashes and compare before/after inventories for IDs, content hashes, state folders, relationships, branches, and worktree-related paths.

### 5.5 Required audit output

The script must emit a reviewable report containing:

- board path and script version;
- dry-run/apply mode;
- candidate/untouched/rejected counts and sorted rows;
- before/after SHA-256 for every changed file;
- backup path and backup manifest hash;
- rollback-journal path;
- relationship/content preservation verification;
- proof that no Git command or Git path mutation occurred.

## 6. Required test impact

### 6.1 New task pipeline tests

- Create one default `task` record and assert `task-workflow@1`, task metadata, and no accidental code companion/worktree/review artifacts.
- Create one explicit `code` record and assert `code-workflow@1` plus final companion policy.
- Assert task legal transitions for every approved edge.
- Assert representative code-only transitions (`TESTING`, `REVIEW`, `STAGING`, `PR`, `PROVISIONING`) fail for task without mutation.
- Assert task does not require repository validation, patch review, approval, PR, or production provisioning.
- Assert TODO/activity/template/occurrence metadata and recurrence behavior.
- Assert list/show/status/current/doctor/cleanup consistently identify task workflow and task next actions.
- Assert guards and hooks are not merely registered globally but are selected by workflow.

### 6.2 Migration script tests

- Every state folder and both workflow-transition classes.
- Missing-both legacy task metadata; obsolete generic task identity; obsolete code identity.
- Partial, unknown-version, unknown-identity, type mismatch, missing `Ty`, malformed JSON, and duplicate-ID rejection fixtures.
- Exact selection: unrelated types, final task/code, and missing-type records remain untouched.
- Dry-run default and explicit apply authorization.
- Idempotency and second-run zero-candidate report.
- Atomic write failure/interruption and rollback-to-original-hash.
- Content, artifact, ID, state, relationship, folder, `Br`, branch, and worktree preservation.
- Git non-interference: no Git executable available to the script is sufficient, plus a sentinel repository whose refs/worktrees/status remain unchanged.

### 6.3 Existing suites requiring intentional updates

- `tests/test_workflow_registry.py`
- `tests/test_task_662_user_tests.py`
- `tests/test_epic_task_type.py`
- `tests/test_lazy_task_creation.py`
- `tests/test_pairing.py`
- `tests/test_task_naming_user.py`
- `tests/test_backlog_to_rejected.py`
- `tests/test_dev_isolation.py`
- `tests/test_repo_provisioning.py`
- `tests/test_synthetic_audit_patch_removal_user.py`
- `tests/test_vnext_migration_guide_user.py`
- `tests/test_all_transitions.py`
- `tests/test_tasks.py`
- `tests/test_robustness.py`
- `tests/test_worktree_system.py`
- `tests/test_status_reporting.py`
- `tests/test_show_all.py`
- `tests/test_show_complete.py`
- `tests/test_cli_endpoints.py`
- `tests/test_cli_robustness.py`
- `tests/test_error_reporting.py`
- `tests/test_usage_next_steps.py`

The exact task-record creation inventory is preserved in `audit/task-691/create-call-sites.txt`: 123 Python `create`/`create_task` call sites and 121 CLI `create` argument sites across the current source revision. Each default or implicit-default call is a candidate for semantic review, not a blind string replacement.

## 7. Risk register

| Risk | Severity | Evidence | Mitigation |
|---|---|---|---|
| Automatic companion creation manufactures legacy code work | Critical | `tasks_ai/commands/create.py:135-347` | Implement and test type-specific pairing before changing identities. |
| Registry names change without behavior changing | Critical | `tasks_ai/workflows.py:71-94`; `tasks_ai/pipeline.py:30-42`; `tasks_ai/cli.py:109-174` | Make transitions, gates, and hooks workflow-owned before declaring split complete. |
| Missing workflow metadata silently becomes a task | Critical | `tasks_ai/workflows.py:234-235` | Remove task fallback and test missing-both/missing-`Ty`. |
| Folder inference causes wrong migration of 188 missing-type records | Critical | Board inventory; `tasks_ai/utils.py:307-319` | Metadata-only exact predicates and rejection ledger. |
| Doctor silently accepts any metadata/folder mismatch | High | `tasks_ai/commands/doctor.py:151-154` | Require exact `LegacyOrigin` marker for historical-folder exception. |
| Migration renames branches/worktrees or rewrites history | High | Approved migration contract | Standalone metadata-only script; no Git subprocess; hash and path preservation checks. |
| Task workflow inherits code validation/review/provisioning hooks | High | Global hook registration and state-only gates | Workflow-aware hook/gate dispatch plus cross-type denial tests. |
| Default-create regression suite changes behavior unintentionally | High | 244 exact creation sites in `create-call-sites.txt` | Classify code-pipeline fixtures versus new task fixtures; run focused then full suite. |
| Shared task-store lock is not honored by migration | High | Hammer lock at `tasks_ai/utils.py:136-158` | Use the same `.hammer-lock` advisory lock during apply. |
| Legacy board is partially migrated | High | Timestamp snapshot had 337 predicate matches and 188 missing-type records | Recompute candidates from metadata at execution time; use deterministic plan, all-or-nothing rollback, idempotency, and explicit rejection report. |
| Root `list.json` or `hammer tasks list` is mistaken for the full board | Medium | Timestamp snapshot had 599 physical and 447 non-archived records | Scan the supplied board directory directly at execution time; treat published counts as evidence only. |
| Old `docs/VNEXT_MIGRATION.md` Git-renaming procedure is reused | Medium | `docs/VNEXT_MIGRATION.md:120-166` | Label that guide as store-layout migration only; give task/code migration its own guide. |
| Existing code records become invalid during a staged release | Medium | Timestamp snapshot had four `code-delivery-workflow` records | Recompute obsolete-code candidates at execution time; coordinate runtime release and board migration under maintenance; do not leave old identity in final registry. |

## 8. Dependency-aware implementation sequence

1. **Freeze the audit contract** (task 691/692): accept the exact predicates, marker, pair-policy decision, and migration safety contract in section 4/5.
2. **Implement the final registry and task workflow** (task 663/664): add `task-workflow` and `code-workflow`, workflow-owned transitions/gates, task physical states, and task metadata. Do not leave old identity as a silent fallback.
3. **Implement workflow-aware dispatch and read surfaces** (task 663): pipeline gates, hooks, create/modify, move, list/show/status/current, doctor/cleanup, mount/worktrees, help, and board rendering. Add cross-type isolation tests before migrating records.
4. **Implement the standalone migration script** (task 693/694) in parallel after step 1. It can be developed against fixtures without touching the live board.
5. **Update code-pipeline fixtures and documentation** (remaining workflow children plus task 677): make code scenarios explicitly create `Ty=code`; publish task/code help and migration guide without changing historical audit artifacts.
6. **Maintenance-window board migration**: deploy the final runtime and script together, stop board writers, take an independent board backup, run script dry-run, review every candidate/rejection, apply, then verify hashes and relationships. The script itself still makes no Git commit.
7. **Independent validation** (task 696 and task 677): verify exact coverage, idempotency, rollback, no Git mutation, task/code pipeline isolation, and all read surfaces.
8. **Release only after old workflow identities are absent**: assert `generic-task-workflow` and `code-delivery-workflow` are absent from the registry, production code, public help, and live board metadata.

## 9. Focused consistency checks performed

These checks were read-only and produced `audit/task-691/verification.json`:

- exact literal search for `generic-task-workflow` and `code-delivery-workflow`;
- repository-wide semantic search for task defaults, type fallbacks, pairing, workflow resolution, review/patch/provisioning behavior, naming, and hooks;
- metadata-only classification of every physical board record;
- board count reconciliation between physical files and CLI-visible records;
- source mutation check for protected `AGENTS.md` and tracked repository files outside the audit directory.

No runtime, registry, task metadata, branch, worktree, or Git history was changed by task 691.
