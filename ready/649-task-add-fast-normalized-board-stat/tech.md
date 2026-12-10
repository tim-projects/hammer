Add a read-only `hammer tasks status` command optimized for agents. The fast path must perform one local store inventory, one local `git worktree list` lookup, and direct reads of `meta.json` plus `criteria.md` only. It must not invoke `tasks doctor`, `hammer guard scan`, Git fetch/push, validation, or read unrelated Markdown sections. Keep `tasks show --all` output and behavior unchanged because the Kanban board parses it. Keep the existing `tasks list -j` top-level state-key shape for compatibility, but correct its classification so review artifact directories are not fake REVIEW tasks and corrupt task records remain visible with explicit fallback fields. `doctor` and `guard` remain the opt-in deep-drill commands and are not called by the fast status path.

Use a small shared store inventory because `tasks list` and `tasks status` must agree on which paths are tasks and on corrupt-record fallback identities. A task record is a directory containing `meta.json`. Numeric directories directly under `review/` are review artifacts, not tasks. A directory in another state without readable `meta.json` is retained as a corrupt task candidate with an identity derived from its folder name. The inventory reports local facts only: unreadable or missing metadata, missing canonical `Id`/`Br`, declared-state versus folder-state mismatch, and duplicate numeric IDs. It does not assess branches, remotes, worktrees, patches, or refs.

The `tasks status -j` response must use this stable data contract:

```json
{
  "success": true,
  "messages": [],
  "data": {
    "schema_version": 1,
    "generated_at": "2026-12-10T08:00:00Z",
    "summary": {
      "task_count": 434,
      "counts_by_state": {"BACKLOG": 154, "PROGRESSING": 3},
      "active_task_ids": [431, 537, 588],
      "blocked_task_ids": [],
      "issue_task_ids": [614, 616]
    },
    "tasks": [
      {
        "id": 537,
        "title": "Add the vNext release regression suite and release checklist",
        "type": "task",
        "state": "PROGRESSING",
        "folder_state": "PROGRESSING",
        "state_matches": true,
        "priority": 1,
        "branch": "537-PROGRESSING",
        "path": ".tasks/progressing/537-task-add-the-vnext-release-regressi",
        "parent": 521,
        "blocked_by": [],
        "blockers_satisfied": true,
        "criteria": {"completed": 0, "total": 10},
        "gates": {
          "tests_passed": false,
          "regression_check": false,
          "reviewed": false,
          "approved": false
        },
        "worktree_path": null,
        "next_action": "Complete the remaining acceptance criteria, then run tests.",
        "integrity": {"status": "ok", "codes": []}
      }
    ],
    "issues": [
      {
        "code": "STATE_MISMATCH",
        "task_id": 614,
        "path": ".tasks/provisioning/614-issue-fix-forced-task-promotion-skip",
        "detail": "Record declares DONE but is stored under PROVISIONING.",
        "next_step": "Run ./hammer tasks doctor 614 for repair details."
      }
    ]
  }
}
```

`summary.active_task_ids` contains tasks in BACKLOG, READY, PROGRESSING, TESTING, REVIEW, STAGING, PR, or PROVISIONING. `summary.blocked_task_ids` contains tasks whose linked blockers are not DONE or ARCHIVED. `summary.issue_task_ids` contains every task with a local integrity issue. `next_action` is a concise fact-derived instruction, not a command that mutates the board. `issues` contains only cheap local inventory findings; branch/ref and worktree integrity remain in `hammer guard scan -j`, while record repair details remain in `hammer tasks doctor -j`.