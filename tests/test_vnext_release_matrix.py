"""Guard the vNext release regression matrix and its checklist."""

import ast
import json
import os
import re
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATRIX_PATH = os.path.join(PROJECT_ROOT, "tests", "release_matrix.json")
CHECKLIST_PATH = os.path.join(PROJECT_ROOT, "docs", "VNEXT_RELEASE_CHECKLIST.md")

EXPECTED_STATES = {
    "BACKLOG",
    "READY",
    "PROGRESSING",
    "TESTING",
    "REVIEW",
    "STAGING",
    "PR",
    "PROVISIONING",
    "DONE",
    "ARCHIVED",
    "BLOCKED",
    "REJECTED",
}
EXPECTED_WORKFLOWS = {
    "task creation",
    "task listing and inspection",
    "review and SHA-256 approval",
    "PR and provisioning",
    "production completion",
    "repository and validation tools",
    "doctor",
    "cleanup",
    "help",
}
EXPECTED_REMOVED_BEHAVIORS = {
    "version",
    "hash",
    "branch",
    "artifact",
    "patch",
    "command",
}
EXPECTED_SAFETY_GUARANTEES = {
    "concurrency",
    "store locking",
    "task ID allocation",
    "worktrees",
    "doctor",
    "cleanup",
    "help",
    "task 515 concurrent merge",
    "task 515 rejected-push rollback and retry",
}
SKIP_PATTERN = re.compile(
    r"(?:pytest\.mark\.(?:skip|skipif|xfail)|unittest\.skip(?:If)?\b)"
)


class VNextReleaseMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(MATRIX_PATH, encoding="utf-8") as handle:
            cls.matrix = json.load(handle)

    def test_matrix_covers_every_release_area(self):
        self.assertEqual(
            set(self.matrix),
            {
                "pipeline_states",
                "public_workflows",
                "removed_behaviors",
                "safety_guarantees",
            },
        )
        self.assertEqual(set(self.matrix["pipeline_states"]), EXPECTED_STATES)
        self.assertEqual(set(self.matrix["public_workflows"]), EXPECTED_WORKFLOWS)
        self.assertEqual(
            set(self.matrix["removed_behaviors"]), EXPECTED_REMOVED_BEHAVIORS
        )
        self.assertEqual(
            set(self.matrix["safety_guarantees"]), EXPECTED_SAFETY_GUARANTEES
        )

    def test_every_matrix_entry_names_an_existing_black_box_test_file(self):
        for section, entries in self.matrix.items():
            for area, test_files in entries.items():
                with self.subTest(section=section, area=area):
                    self.assertTrue(test_files, f"{section}/{area} has no test")
                    for relative_path in test_files:
                        path = os.path.join(PROJECT_ROOT, relative_path)
                        self.assertTrue(os.path.isfile(path), relative_path)
                        self.assertTrue(
                            relative_path.startswith("tests/test_"),
                            f"{relative_path} is not a black-box test file",
                        )

    def test_matrix_test_files_have_executable_tests_and_no_skips(self):
        files = {
            relative_path
            for entries in self.matrix.values()
            for test_files in entries.values()
            for relative_path in test_files
        }
        for relative_path in sorted(files):
            with self.subTest(path=relative_path):
                path = os.path.join(PROJECT_ROOT, relative_path)
                with open(path, encoding="utf-8") as handle:
                    source = handle.read()
                tree = ast.parse(source, filename=relative_path)
                tests = [
                    node
                    for node in ast.walk(tree)
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name.startswith("test_")
                ]
                self.assertTrue(tests, f"{relative_path} has no executable tests")
                self.assertNotRegex(
                    source,
                    SKIP_PATTERN,
                    f"{relative_path} contains a skipped or expected-failure test",
                )

    def test_checklist_records_the_exact_release_commands(self):
        with open(CHECKLIST_PATH, encoding="utf-8") as handle:
            checklist = handle.read()
        for command in (
            "python3 -m pytest tests/test_vnext_release_matrix.py -q",
            "python3 -m pytest -q",
            "./hammer check all",
            "./hammer tasks --version",
            "./hammer tasks -j list",
            "./hammer tasks doctor",
            "git -C .tasks status --short",
        ):
            with self.subTest(command=command):
                self.assertIn(command, checklist)
        self.assertIn("Result:", checklist)
        self.assertIn("Accepted exceptions:", checklist)

    def test_checklist_names_every_matrix_regression_file(self):
        with open(CHECKLIST_PATH, encoding="utf-8") as handle:
            checklist = handle.read()
        files = {
            relative_path
            for entries in self.matrix.values()
            for test_files in entries.values()
            for relative_path in test_files
        }
        for relative_path in sorted(files):
            with self.subTest(path=relative_path):
                self.assertIn(relative_path, checklist)


if __name__ == "__main__":
    unittest.main()
