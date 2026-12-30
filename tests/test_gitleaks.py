import json
import os
import shutil
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tasks_ai.gitleaks import (
    GitleaksError,
    GitleaksScanner,
    GitleaksUnavailable,
)
from tasks_ai.pipeline_hooks import SecretScanHook


class FakeScanner:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def scan_range(self, base_ref, head_ref):
        self.calls.append(("history", base_ref, head_ref))
        if self.error:
            raise self.error
        return self.result

    def scan_tree(self, tree_path):
        self.calls.append(("tree", tree_path))
        if self.error:
            raise self.error
        return self.result


class FakeCLI:
    def __init__(self, repo_root):
        self.context = SimpleNamespace(main_repo_root=repo_root)
        self.git = SimpleNamespace(
            get_default_branch=lambda: "main",
            branch_exists=lambda ref: True,
            run=lambda *args, **kwargs: SimpleNamespace(returncode=0),
        )
        self.next_steps = []
        self.writes = []
        self.logs = []

    def log(self, message):
        self.logs.append(message)

    def next_step(self, code, **kwargs):
        self.next_steps.append((code, kwargs))
        raise RuntimeError(code)

    def _atomic_write(self, path, task):
        self.writes.append((path, dict(task.metadata)))


class GitleaksScannerTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="gitleaks_scanner_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.binary = os.path.join(self.root, "gitleaks")
        with open(self.binary, "w", encoding="utf-8") as handle:
            handle.write(
                "#!/bin/sh\n"
                'if [ "$1" = version ]; then echo 8.30.1; exit 0; fi\n'
                "printf '%s' \"$GITLEAKS_TEST_REPORT\"\n"
                "exit ${GITLEAKS_TEST_EXIT:-0}\n"
            )
        os.chmod(self.binary, 0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.root}{os.pathsep}{os.environ.get('PATH', '')}",
            "GITLEAKS_TEST_REPORT": "[]",
        }

    def scanner(self):
        with open(
            os.path.join(self.root, "pyproject.toml"), "w", encoding="utf-8"
        ) as handle:
            handle.write(
                "[tool.tasks_ai.gitleaks]\n"
                f'binary = "{self.binary}"\n'
                'version = "8.30.1"\n'
            )
        return GitleaksScanner(self.root)

    def test_clean_task_history_passes(self):
        captured = {}

        def run(command, **kwargs):
            captured["command"] = command
            if command[-1] == "version":
                return subprocess.CompletedProcess(command, 0, "8.30.1\n", "")
            return subprocess.CompletedProcess(command, 0, "[]", "")

        with (
            patch.dict(os.environ, self.env, clear=True),
            patch("tasks_ai.gitleaks.subprocess.run", side_effect=run),
        ):
            result = self.scanner().scan_range("main", "699-PROGRESSING")
        self.assertEqual(0, result.count)
        self.assertIn("main..699-PROGRESSING", captured["command"])
        self.assertNotIn("--all", captured["command"])

    def test_detected_task_secret_returns_sanitized_finding(self):
        report = json.dumps(
            [
                {
                    "RuleID": "github-pat",
                    "File": "config.py",
                    "StartLine": 7,
                    "Fingerprint": "abc:config.py:github-pat:7",
                    "Secret": "super-secret-value",
                    "Match": "token=super-secret-value",
                }
            ]
        )
        env = {**self.env, "GITLEAKS_TEST_REPORT": report, "GITLEAKS_TEST_EXIT": "2"}
        with patch.dict(os.environ, env, clear=True):
            result = self.scanner().scan_range("main", "699-PROGRESSING")
        self.assertEqual(1, result.count)
        self.assertEqual(("github-pat",), result.rules)
        self.assertNotIn("super-secret-value", repr(result))

    def test_configured_home_path_is_expanded(self):
        home = os.path.join(self.root, "home")
        binary = os.path.join(home, "tools", "gitleaks", "gitleaks")
        os.makedirs(os.path.dirname(binary))
        shutil.copy2(self.binary, binary)
        with open(
            os.path.join(self.root, "pyproject.toml"), "w", encoding="utf-8"
        ) as handle:
            handle.write(
                "[tool.tasks_ai.gitleaks]\n"
                'binary = "~/tools/gitleaks/gitleaks"\n'
                'version = "8.30.1"\n'
            )
        with patch.dict(os.environ, {"HOME": home}, clear=True):
            scanner = GitleaksScanner(self.root)
        self.assertEqual(binary, scanner.binary_path)

    def test_missing_binary_is_reported_as_unavailable(self):
        env = {**self.env, "HOME": self.root, "PATH": self.root}
        os.rename(self.binary, os.path.join(self.root, "not-gitleaks"))
        with (
            patch.dict(os.environ, env, clear=True),
            self.assertRaises(GitleaksUnavailable) as raised,
        ):
            self.scanner().scan_range("main", "699-PROGRESSING")
        self.assertEqual("GITLEAKS_UNAVAILABLE", raised.exception.code)

    def test_scanner_error_fails_closed(self):
        env = {**self.env, "GITLEAKS_TEST_EXIT": "2"}
        with (
            patch.dict(os.environ, env, clear=True),
            self.assertRaises(GitleaksError) as raised,
        ):
            self.scanner().scan_range("main", "699-PROGRESSING")
        self.assertEqual("GITLEAKS_SCAN_FAILED", raised.exception.code)

    def test_detected_provisioning_secret_scans_tree_mode(self):
        report = json.dumps(
            [{"RuleID": "aws-key", "File": "deploy.env", "StartLine": 2}]
        )
        env = {**self.env, "GITLEAKS_TEST_REPORT": report, "GITLEAKS_TEST_EXIT": "2"}
        captured = {}

        def run(command, **kwargs):
            captured["command"] = command
            if command[-1] == "version":
                return subprocess.CompletedProcess(command, 0, "8.30.1\n", "")
            return subprocess.CompletedProcess(command, 2, report, "")

        with (
            patch.dict(os.environ, env, clear=True),
            patch("tasks_ai.gitleaks.subprocess.run", side_effect=run),
        ):
            result = self.scanner().scan_tree(self.root)
        self.assertEqual(1, result.count)
        self.assertIn("dir", captured["command"])

    def test_repository_configuration_supports_rules_and_baselines(self):
        with open(
            os.path.join(self.root, ".gitleaks.toml"), "w", encoding="utf-8"
        ) as handle:
            handle.write("[extend]\nuseDefault = true\n")
        with open(
            os.path.join(self.root, ".gitleaks-baseline.json"), "w", encoding="utf-8"
        ) as handle:
            json.dump([], handle)
        captured = {}

        def run(command, **kwargs):
            captured["command"] = command
            if command[-1] == "version":
                return subprocess.CompletedProcess(command, 0, "8.30.1\n", "")
            return subprocess.CompletedProcess(command, 0, "[]", "")

        with (
            patch.dict(os.environ, self.env, clear=True),
            patch("tasks_ai.gitleaks.subprocess.run", side_effect=run),
        ):
            self.scanner().scan_range("main", "699-PROGRESSING")
        self.assertIn("--config", captured["command"])
        self.assertIn("--baseline-path", captured["command"])

    def test_scan_always_redacts_and_does_not_persist_output(self):
        secret = "super-secret-value"
        report = json.dumps(
            [{"RuleID": "github-pat", "Secret": secret, "Match": secret}]
        )
        env = {**self.env, "GITLEAKS_TEST_REPORT": report}
        captured = {}

        def run(command, **kwargs):
            captured["command"] = command
            if command[-1] == "version":
                return subprocess.CompletedProcess(command, 0, "8.30.1\n", "")
            return subprocess.CompletedProcess(command, 0, report, "")

        with (
            patch.dict(os.environ, env, clear=True),
            patch("tasks_ai.gitleaks.subprocess.run", side_effect=run),
        ):
            self.scanner().scan_range("main", "699-PROGRESSING")
        self.assertIn("--redact=100", captured["command"])
        self.assertNotIn(secret, repr(captured))
        self.assertNotIn("report.json", os.listdir(self.root))


class SecretScanHookTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="gitleaks_hook_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.cli = FakeCLI(self.root)
        self.task = SimpleNamespace(
            metadata={"Id": 699, "Br": "699-PROGRESSING"}, parts={}
        )

    def test_clean_history_allows_promotion(self):
        result = SimpleNamespace(count=0, rules=(), findings=())
        scanner = FakeScanner(result=result)
        with patch("tasks_ai.pipeline_hooks.GitleaksScanner", return_value=scanner):
            SecretScanHook().execute(self.cli, self.task, "STAGING", "PR", self.root)
        self.assertEqual([], self.cli.next_steps)
        self.assertEqual([("history", "main", "699-STAGING")], scanner.calls)

    def test_missing_binary_warns_and_continues(self):
        scanner = FakeScanner(
            error=GitleaksUnavailable(
                "GITLEAKS_UNAVAILABLE",
                "Gitleaks was not found at /home/example/tools/gitleaks/gitleaks.",
            )
        )
        with (
            patch("tasks_ai.pipeline_hooks.GitleaksScanner", return_value=scanner),
        ):
            SecretScanHook().execute(self.cli, self.task, "STAGING", "PR", self.root)
        self.assertEqual([], self.cli.next_steps)
        self.assertEqual(1, len(self.cli.logs))
        self.assertIn("WARNING: Gitleaks scan skipped", self.cli.logs[0])

    def test_scanner_execution_error_remains_actionable(self):
        scanner = FakeScanner(
            error=GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "The Gitleaks scanner failed without a usable finding report.",
            )
        )
        with (
            patch("tasks_ai.pipeline_hooks.GitleaksScanner", return_value=scanner),
            self.assertRaises(RuntimeError),
        ):
            SecretScanHook().execute(self.cli, self.task, "STAGING", "PR", self.root)
        code, kwargs = self.cli.next_steps[0]
        self.assertEqual("GITLEAKS_SCAN_FAILED", code)
        self.assertIn("usable finding report", kwargs["detail"])

    def test_detected_task_secret_blocks_without_exposing_value(self):
        secret = "super-secret-value"
        result = SimpleNamespace(count=1, rules=("github-pat",), findings=())
        scanner = FakeScanner(result=result)
        with (
            patch("tasks_ai.pipeline_hooks.GitleaksScanner", return_value=scanner),
            self.assertRaises(RuntimeError),
        ):
            SecretScanHook().execute(self.cli, self.task, "STAGING", "PR", self.root)
        code, kwargs = self.cli.next_steps[0]
        self.assertEqual("GITLEAKS_SECRET_DETECTED", code)
        self.assertNotIn(secret, repr(kwargs))
        self.assertEqual(1, self.cli.writes[0][1]["Gitleaks"]["finding_count"])

    def test_detected_provisioning_secret_blocks(self):
        result = SimpleNamespace(count=1, rules=("aws-key",), findings=())
        scanner = FakeScanner(result=result)
        with (
            patch("tasks_ai.pipeline_hooks.GitleaksScanner", return_value=scanner),
            patch.object(
                SecretScanHook,
                "_scan_provisioning_tree",
                return_value=result,
            ),
            self.assertRaises(RuntimeError),
        ):
            SecretScanHook().execute(
                self.cli, self.task, "PROVISIONING", "DONE", self.root
            )
        code, kwargs = self.cli.next_steps[0]
        self.assertEqual("GITLEAKS_SECRET_DETECTED", code)
        self.assertEqual("provisioning tree", kwargs["scope"])


if __name__ == "__main__":
    unittest.main()
