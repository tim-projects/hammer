Observed while promoting Hammer task 1 in `~/git/hammer-agent`, a C11/Meson project whose canonical checks are `make lint` and `make tests`.

The installed task validator lives in `~/git/tasks-ai/check.py` and `tasks_ai/validation.py`. Its command table currently maps lint to tools such as ruff, pylint, eslint, and golangci-lint; test to pytest, go test, cargo test, and npm test; typecheck to mypy, pyright, and tsc; and format to ruff, prettier, and rustfmt. The promotion hook calls the validator with `all`, so a C/Meson repository needs a project-local or generically configurable command adapter.

The failed promotion reported missing `repo.lint`, `repo.test`, `repo.type_check`, and `repo.format` configuration even though the project's `make lint` and `make tests` both passed.
