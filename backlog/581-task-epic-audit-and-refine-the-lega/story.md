# Current Task: Full Task Board Audit and Refinement Plan

## Objective

Perform a full, read-only audit of every task in this project, then produce a proposed refinement of the board into a small, prioritized set of epics with clear dependencies and cleanup recommendations.

The audit must determine:

- Which task records are broken, malformed, duplicated, orphaned, or otherwise impossible to operate.
- Which tasks are obsolete legacy work that is no longer required.
- Which tasks were superseded by later fixes or implementations.
- Which completed work has no current value and can safely be removed or archived.
- Which active tasks represent real remaining work and should be retained.
- Which tasks should be grouped into coherent epics.
- The correct priority and dependency order for each retained epic and task.

This is a planning and audit task only. No task state, metadata, directory, branch, commit, or worktree may be changed until the audit report has been reviewed and explicitly approved.

## Required Safety Steps

1. Back up the complete repository before beginning the audit.
2. Store the backup under `/tmp/`, using a timestamped directory that preserves the repository name.
3. Verify the backup exists and contains the expected repository data before relying on it.
4. Do not modify the source repository during the audit.
5. Do not delete, move, rename, archive, edit, or deduplicate any task yet.
6. Do not create, update, link, unlink, or promote tasks yet.
7. Do not change branches, commits, worktrees, remotes, or the task-store configuration.
8. If the audit reveals that the task store itself needs repair, document the exact repair and continue auditing with read-only commands where possible.

The backup must protect both the task-store repository and any repository/worktree data needed to understand task history. Record the exact backup path and verification result in the audit report.

## Audit Scope

Audit every task state represented by the project:

- Backlog
- Ready
- Progressing
- Testing
- Review
- Staging
- PR
- Provisioning
- Done
- Archived
- Rejected
- Blocked
- Legacy or compatibility states exposed by the current CLI
- Malformed, orphaned, duplicate, or unknown records that may not appear cleanly in normal state listings

Include at least:

- Task metadata and version fields.
- Title, type, priority, state, branch, parent, and blocker relationships.
- Creation and completion timestamps.
- Progress, notes, plan, research, criteria, and verification artifacts.
- Activity and audit history where available.
- Git branches, commits, worktrees, and patch references associated with each task.
- Evidence of implementation in the current codebase and git history.
- Evidence that a task was superseded, duplicated, rejected, abandoned, or implemented elsewhere.
- Tasks that are blocked only because their dependency metadata is stale.
- Tasks represented in multiple state locations or with inconsistent IDs and titles.
- Tasks whose records use legacy schemas and were deliberately not migrated during the breaking-version transition.
- The historical relationship between legacy tasks and the current vNext design.

Use the codebase and git history as evidence, not titles alone. A task title such as “fix bug” does not prove the task is obsolete, and a completed task does not prove its work is still relevant.

## Classification Model

Assign every audited task to exactly one proposed classification:

1. **Keep active** — real, relevant remaining work with a clear outcome.
2. **Keep as completed evidence** — useful completed work whose record should remain for history or traceability.
3. **Archive** — valid historical work that is complete or superseded but should not appear in the active board.
4. **Remove as broken** — malformed, impossible, duplicated, orphaned, or internally inconsistent records with no useful historical value.
5. **Remove as obsolete legacy** — old work made unnecessary by the current breaking versions and deliberately superseded by the vNext direction.
6. **Supersede** — a task whose intended outcome exists elsewhere; replace it with an explicit link to the surviving task or epic.
7. **Needs decision** — ambiguous evidence requiring a product or architecture decision before removal.

For every proposed removal, record:

- Task ID, title, and current location.
- Classification and confidence level.
- Concrete evidence for removal.
- Whether the underlying problem still exists.
- Whether the work exists in the codebase, git history, or a later task.
- Related/surviving task or epic, if any.
- Dependencies or references that must be repaired first.
- Whether removal is safe, conditional, or requires explicit approval.

Never classify a task as removable solely because its record is old, malformed, duplicated, or located in a legacy state.

## Epic Refinement

Propose a compact board organized around a small number of outcome-oriented epics. Each epic should:

- Represent a coherent business or engineering outcome rather than an implementation detail.
- State the problem it solves and the measurable completion condition.
- Include its child tasks, blockers, dependencies, and explicit exclusions.
- Identify tasks that are currently duplicates and should be consolidated.
- Identify tasks that belong in another epic or should be deleted.
- Define the required order of execution.
- Include acceptance criteria and release-validation requirements.

Likely epic boundaries must be derived from the audit rather than assumed in advance. The final proposal should optimize for:

- Minimal active backlog.
- Clear ownership and dependencies.
- No duplicate epics or duplicate child tasks.
- No stale blocker relationships.
- Release-oriented epics rather than “fix one command” groupings.
- Explicit treatment of legacy compatibility and breaking-version migration work.

## Deliverables

Produce a standalone audit report containing:

1. **Executive summary** — overall board health, task counts, major findings, and recommended disposition.
2. **Audit method and safety record** — commands/areas inspected, backup path, backup verification, and confirmation that no source state was altered.
3. **Inventory** — complete task inventory with IDs, titles, states, classifications, and evidence.
4. **Broken-task findings** — malformed, duplicate, orphaned, and inconsistent records with proposed remediation.
5. **Legacy-task findings** — tasks made obsolete by vNext and their relationship to surviving work.
6. **Superseded-work findings** — tasks whose outcomes are implemented by later work.
7. **Dependency audit** — stale, circular, missing, or contradictory blocker relationships.
8. **Proposed epic structure** — prioritized epics with child tasks, dependencies, acceptance criteria, and exclusions.
9. **Proposed cleanup batch plan** — ordered, reviewable batches specifying exactly what would be removed, archived, superseded, or retained.
10. **Open decisions** — only decisions that require human judgment.
11. **Risks and rollback plan** — safeguards for the eventual cleanup phase.

Include machine-readable supporting output where useful, such as CSV or JSON tables with one row per task. Supporting output must not replace the human-readable report.

## Completion Criteria

The audit is complete when:

- A verified backup exists under `/tmp/` and its path is recorded.
- Every discoverable task and malformed record has been inventoried and classified.
- Every proposed removal has evidence and a surviving replacement or a clear justification.
- The proposed epic structure covers all retained active work.
- Dependency problems and stale relationships are documented.
- A staged cleanup plan identifies the safest order of future mutations.
- No task, branch, worktree, commit, or repository file was altered by the audit, except for the creation of this `current-task.md` and the separately requested audit-report artifacts after their paths are approved.

## Explicit Non-Goals

- Do not perform the cleanup in this task.
- Do not modify task acceptance criteria.
- Do not decide product behavior merely to make a legacy task fit the new design.
- Do not rewrite history or delete branches during the audit.
- Do not convert every old task into a new task; aggressively remove obsolete and superseded records in the proposed plan.
