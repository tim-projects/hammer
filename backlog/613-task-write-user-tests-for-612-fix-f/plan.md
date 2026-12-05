1. 1. Reproduce the 31 failures on an unmodified base with `python3 -m ruff` available to subprocess checks.
2. 2. Group failures by missing tool executable, stale review fixture, stale pipeline fixture, or real implementation regression.
3. 3. Repair the smallest responsible fixture, command resolution, or implementation without bypassing safety gates.
4. 4. Run the affected suites and then `./hammer check all`.