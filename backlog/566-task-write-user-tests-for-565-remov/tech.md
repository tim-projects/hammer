Post-task-533 `unref` scan findings covered by this task (23):

- `check.py`: `get_tool`
- `dev_feature.py`: `dev_feature`
- `guard.py`: `warn`
- `repo.py`: `STATE_FOLDERS`, `SCRIPT_DIR`
- `tasks_ai/cli.py`: `logs_path`, `_generate_review_diff`, `_run_repo`, `get_tool`, `_sync_task_content`, `_has_path`, `_get_git_root`
- `tasks_ai/cli_engine.py`: `repo_script`, `logs_path`, `_tasks_directory_has_data`
- `tasks_ai/cli_io.py`: `get_terminal_width`
- `tasks_ai/commands/unarchive.py`: `run`
- `tasks_ai/commands.py`: `Commands`
- `tasks_ai/constants.py`: `get_workflows`, `RETENTION_DAYS`
- `tasks_ai/guard_engine.py`: `staleness_warn_min`, `_tasks_ref_object`
- `tasks_ai/pipeline_hooks.py`: `VerifyArtifactsHook`

Research showed no in-repository references for these symbols. Task 533 already removed the other obsolete files and duplicate check entrypoints. This task removes only the listed internal/dead symbols and their matching `pyproject.toml` baseline entries.
