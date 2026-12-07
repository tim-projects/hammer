1. Modify ProdReadyCheckHook.execute() to handle missing check.py gracefully
2. Add fallback to run configured validation tools (ruff/pytest/pyright) directly from .tasks/config.yaml when check.py is absent
3. Add regression test for repo without check.py completing DONE transition
4. Update documentation if needed
