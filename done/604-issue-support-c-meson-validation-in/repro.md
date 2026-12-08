1. 1. In a C/Meson repository, configure the canonical project checks (for example `make lint` and `make tests`) in the repository's task configuration.
2. 2. Ensure the commands pass.
3. 3. Run `hammer tasks move <id> PROGRESSING` and then `hammer tasks move <id> TESTING`.
4. 4. Observe that the transition fails with missing `repo.lint`, `repo.test`, `repo.type_check`, and `repo.format` tool errors instead of running the configured project commands.
5. 5. Confirm the repository's real lint and test commands pass independently, showing that only the task validator cannot represent the project.