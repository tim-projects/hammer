"""Guard the supported public command and entrypoint inventory."""

import importlib.machinery
import importlib.util
import os
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SUPPORTED_ROOT_ENTRYPOINTS = {
    "check.py",
    "guard.py",
    "hammer",
    "repo.py",
    "tasks.py",
}
SUPPORTED_REPO_COMMANDS = {
    "merge",
    "demote",
    "sync",
    "commit",
    "commit-whitelisted",
    "git",
    "status",
    "check-merged",
    "check-merged-testing",
    "branch",
}
SUPPORTED_CHECK_COMMANDS = {
    "lint",
    "test",
    "typecheck",
    "format",
    "debug",
    "all",
}


def load_source(name, relative_path):
    path = os.path.join(PROJECT_ROOT, relative_path)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def subcommands(parser):
    action = next(
        action
        for action in parser._actions
        if type(action).__name__ == "_SubParsersAction"
    )
    return set(action.choices or {})


class TestPublicInventory(unittest.TestCase):
    def test_supported_root_entrypoints_exist(self):
        for relative_path in SUPPORTED_ROOT_ENTRYPOINTS:
            with self.subTest(path=relative_path):
                self.assertTrue(
                    os.path.isfile(os.path.join(PROJECT_ROOT, relative_path))
                )

    def test_hammer_exposes_only_supported_tools(self):
        hammer = load_source("hammer_inventory", "hammer")
        self.assertEqual(set(hammer.TOOLS), {"tasks", "check", "repo", "guard"})

    def test_repo_exposes_only_supported_commands(self):
        repo = load_source("repo_inventory", "repo.py")
        self.assertEqual(subcommands(repo.build_parser()), SUPPORTED_REPO_COMMANDS)

    def test_check_exposes_only_supported_commands(self):
        check = load_source("check_inventory", "tasks_ai/check_wrapper.py")
        self.assertEqual(subcommands(check.build_parser()), SUPPORTED_CHECK_COMMANDS)


if __name__ == "__main__":
    unittest.main()
