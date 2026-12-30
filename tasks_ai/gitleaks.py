import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

import tomllib

SUPPORTED_GITLEAKS_VERSION = "8.30.1"
DEFAULT_GITLEAKS_BINARY = "~/tools/gitleaks/gitleaks"
GITLEAKS_CONFIG_FILE = ".gitleaks.toml"
GITLEAKS_BASELINE_FILE = ".gitleaks-baseline.json"
GITLEAKS_DIR_BASELINE_FILE = ".gitleaks-baseline-dir.json"


class GitleaksError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__(message)


class GitleaksUnavailable(GitleaksError):
    """The configured scanner is not installed; scanning may be skipped."""


@dataclass(frozen=True)
class GitleaksFinding:
    rule_id: str
    file: str
    line: int
    fingerprint: str


@dataclass(frozen=True)
class GitleaksResult:
    findings: tuple[GitleaksFinding, ...]

    @property
    def count(self):
        return len(self.findings)

    @property
    def rules(self):
        return tuple(sorted({finding.rule_id for finding in self.findings}))


class GitleaksScanner:
    """Run Gitleaks without retaining secret values from its output."""

    def __init__(self, repo_root):
        self.repo_root = os.path.realpath(repo_root)
        self.binary = DEFAULT_GITLEAKS_BINARY
        self.binary_path = os.path.expanduser(self.binary)
        self.declared_version = SUPPORTED_GITLEAKS_VERSION
        self.config_file = GITLEAKS_CONFIG_FILE
        self.baseline_file = GITLEAKS_BASELINE_FILE
        self.dir_baseline_file = GITLEAKS_DIR_BASELINE_FILE
        self._load_policy()

    def _load_policy(self):
        pyproject_path = os.path.join(self.repo_root, "pyproject.toml")
        if not os.path.isfile(pyproject_path):
            return
        try:
            with open(pyproject_path, "rb") as handle:
                data = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "Could not read the repository Gitleaks policy.",
            ) from exc
        policy = data.get("tool", {}).get("tasks_ai", {}).get("gitleaks", {})
        self.binary = str(policy.get("binary", DEFAULT_GITLEAKS_BINARY))
        self.binary_path = os.path.expanduser(self.binary)
        self.declared_version = str(policy.get("version", SUPPORTED_GITLEAKS_VERSION))
        self.config_file = str(policy.get("config", GITLEAKS_CONFIG_FILE))
        self.baseline_file = str(policy.get("baseline", GITLEAKS_BASELINE_FILE))
        self.dir_baseline_file = str(
            policy.get("dir_baseline", GITLEAKS_DIR_BASELINE_FILE)
        )

    def ensure_available(self):
        if self.declared_version != SUPPORTED_GITLEAKS_VERSION:
            raise GitleaksError(
                "GITLEAKS_VERSION_UNSUPPORTED",
                f"Repository policy requires Gitleaks {SUPPORTED_GITLEAKS_VERSION}.",
            )
        executable = shutil.which(self.binary_path)
        if not executable:
            raise GitleaksUnavailable(
                "GITLEAKS_UNAVAILABLE",
                f"Gitleaks was not found at {self.binary_path}.",
            )
        try:
            result = subprocess.run(
                [executable, "version"],
                capture_output=True,
                text=True,
                check=False,
                timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "Could not run the Gitleaks version check.",
            ) from exc
        actual_version = result.stdout.strip().lstrip("v")
        if result.returncode != 0 or actual_version != SUPPORTED_GITLEAKS_VERSION:
            raise GitleaksError(
                "GITLEAKS_VERSION_UNSUPPORTED",
                f"Gitleaks {SUPPORTED_GITLEAKS_VERSION} is required.",
            )
        return executable

    def scan_range(self, base_ref, head_ref):
        return self._run(
            "git",
            self.repo_root,
            log_opts=f"{base_ref}..{head_ref}",
            baseline_file=self.baseline_file,
        )

    def scan_tree(self, tree_path):
        return self._run("dir", tree_path, baseline_file=self.dir_baseline_file)

    def _run(self, mode, source, log_opts=None, baseline_file=None):
        executable = self.ensure_available()
        command = [
            executable,
            mode,
            "--redact=100",
            "--no-banner",
            "--log-level=error",
            "--exit-code=2",
            "--report-format=json",
            "--report-path=-",
        ]
        config_path = os.path.join(self.repo_root, self.config_file)
        if os.path.isfile(config_path):
            command.extend(["--config", config_path])
        baseline_path = os.path.join(
            self.repo_root, baseline_file or self.baseline_file
        )
        if os.path.isfile(baseline_path):
            command.extend(["--baseline-path", baseline_path])
        if log_opts:
            command.extend(["--log-opts", log_opts])
        command.append(source)

        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=300,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "The Gitleaks scan could not complete.",
            ) from exc

        findings = self._parse_findings(result.stdout)
        if result.returncode == 0:
            return GitleaksResult(findings)
        if result.returncode == 2 and findings:
            return GitleaksResult(findings)
        raise GitleaksError(
            "GITLEAKS_SCAN_FAILED",
            "The Gitleaks scanner failed without a usable finding report.",
        )

    @staticmethod
    def snapshot_tree(repo_root, ref):
        """Create a detached worktree snapshot for a tree-mode scan."""
        temp_root = tempfile.mkdtemp(prefix="hammer-gitleaks-")
        worktree_path = os.path.join(temp_root, "tree")
        result = subprocess.run(
            ["git", "worktree", "add", "--detach", worktree_path, ref],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            shutil.rmtree(temp_root, ignore_errors=True)
            raise GitleaksError(
                "GITLEAKS_SCAN_FAILED",
                "Could not create the Gitleaks scan snapshot.",
            )
        return temp_root, worktree_path

    @staticmethod
    def _parse_findings(output):
        try:
            report = json.loads(output)
        except (json.JSONDecodeError, TypeError):
            return ()
        if not isinstance(report, list):
            return ()
        findings = []
        for item in report:
            if not isinstance(item, dict):
                continue
            try:
                line = int(item.get("StartLine", 0))
            except (TypeError, ValueError):
                line = 0
            findings.append(
                GitleaksFinding(
                    rule_id=str(item.get("RuleID", "unknown")),
                    file=str(item.get("File", "unknown")),
                    line=line,
                    fingerprint=str(item.get("Fingerprint", "")),
                )
            )
        return tuple(findings)
