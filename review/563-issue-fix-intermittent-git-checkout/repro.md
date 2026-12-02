1. 1. In a task worktree, run `./hammer tasks move <id> PROVISIONING` or `./hammer check all` to run the pinned suite.
2. 2. In the full-suite run, observe `tests/hammer_test_base.py` execute `git checkout --detach` and exit 128 during fixture setup.
3. 3. Run the reported failing test alone with `python3 -m pytest -q <test-path>` and observe it passes.
4. 4. Repeat the full suite; observe the same setup failure can occur in a different endpoint test.