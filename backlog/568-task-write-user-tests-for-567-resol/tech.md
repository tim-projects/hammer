Post-task-533 `unref` scan findings covered by this task (4 public-looking APIs):

- `tasks_ai/context.py`: `ProjectContext.resolve_worktree_path`
- `tasks_ai/git_service.py`: `GitService.sync_pipeline`
- `tasks_ai/pipeline.py`: `PipelineService.check_transition`
- `tasks_ai/worktree_manager.py`: `WorktreeManager.get_worktree_branch`

These have no in-repository callers, but their public-looking names may be used by downstream plugins or scripts. Before removal, search supported docs, packaging surfaces, and compatibility policy. Retire them explicitly if unsupported, or add a real supported caller and remove the baseline entry when they remain justified.
