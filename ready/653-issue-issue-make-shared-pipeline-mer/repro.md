1. 1. Run a task through PR-to-PROVISIONING with no worktree owning provisioning.
2. The pipeline falls back to the shared main checkout even when that checkout has unrelated tracked changes.
3. The merge raises PipelineDirtyTarget only after earlier stages have already consumed substantial time.
4. During PROVISIONING-to-DONE, the production suite can run to completion and only then fail because the default-branch checkout has tracked changes.
5. Separately, task worktree directories remain named <id>-PROGRESSING while the checked-out branch is <id>-PR or another later stage, so directory, branch, metadata, and reported state disagree.