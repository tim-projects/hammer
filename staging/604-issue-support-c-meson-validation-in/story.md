As a maintainer of a C project built with Meson, I need Hammer's task pipeline to run the repository's native validation commands so that a task with passing lint and tests can move from PROGRESSING to TESTING.

The current validator recognizes common Python, JavaScript, Go, and Rust tools but cannot configure `make lint`/`make tests` or equivalent project-local C/Meson commands. This blocks valid task promotion even when the repository's real checks pass.
