"""User-level tests for config content preservation during targeted edits.

Companion to task 721 ("Preserve configuration content during targeted edits").

These tests exercise the public ``tasks config`` command path
(``tasks_ai.commands.config.run``, the implementation behind ``tasks config
set`` and ``tasks config detect --save``) against isolated config files and
assert the user-visible contract that task 721 must deliver:

* a targeted edit changes only the requested value;
* unrelated keys, comments, ordering, scalar style, schema shape and file
  permissions survive;
* flat ``repo.lint`` and nested ``repo: {lint: ...}`` forms resolve to one
  logical path without creating ambiguous mixed values;
* conflicting mixed representations fail closed, byte-for-byte unchanged;
* malformed YAML, duplicate keys, non-mapping roots and unsupported input
  fail closed without mutating the file;
* writes are atomic and preserve the original file mode.
"""

from __future__ import annotations

import os
import stat
import tempfile

import yaml

from tasks_ai.commands import config as config_cmd


class _FakeCLI:
    """Stand-in for TasksCLI sufficient to drive the config command.

    Only the attributes and methods the config command actually touches are
    provided, so these tests stay independent of the heavy CLI constructor
    and of any store/git machinery.
    """

    def __init__(self, tasks_path, as_json=False, detected=None):
        self.tasks_path = tasks_path
        self.as_json = as_json
        self.messages = []
        self.finished = None
        self.errored = None
        self._detected = detected or {}

    def log(self, message):
        self.messages.append(message)

    def finish(self, data):
        self.finished = data

    def error(self, code, **kwargs):
        self.errored = (code, kwargs)

    def _detect_tools(self):
        return dict(self._detected)


def _write_config(tasks_path, content):
    os.makedirs(tasks_path, exist_ok=True)
    config_path = os.path.join(tasks_path, "config.yaml")
    with open(config_path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return config_path


def _read_config(tasks_path):
    with open(os.path.join(tasks_path, "config.yaml"), "r", encoding="utf-8") as handle:
        return handle.read()


def _parse_config(tasks_path):
    with open(os.path.join(tasks_path, "config.yaml"), "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _run_set(tasks_path, key, value, as_json=False):
    cli = _FakeCLI(tasks_path, as_json=as_json)
    config_cmd.run(cli, action="set", key=key, value=value)
    return cli


def _run_detect_save(tasks_path, detected, as_json=False):
    cli = _FakeCLI(tasks_path, as_json=as_json, detected=detected)
    config_cmd.run(cli, action="detect", save=True)
    return cli


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


# ---------------------------------------------------------------------------
# Flat scalar edit: unrelated content survives
# ---------------------------------------------------------------------------


def test_set_preserves_unrelated_mapping_keys_and_values():
    """Setting one flat key leaves every other key and value untouched."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(
            tmp,
            "repo.lint: ruff\nrepo.test: pytest\nstore_version: 1\nother: kept\n",
        )
        cli = _run_set(tmp, "repo.test", "shell: focused-test")
        assert cli.errored is None
        saved = _parse_config(tmp)
        assert saved["repo.lint"] == "ruff"
        assert saved["repo.test"] == "shell: focused-test"
        assert saved["store_version"] == 1
        assert saved["other"] == "kept"


# ---------------------------------------------------------------------------
# Comments, ordering and scalar style (round-trip preservation)
# ---------------------------------------------------------------------------


def test_set_preserves_comments_and_scalar_style():
    """A targeted edit must not strip comments or rescalar unrelated values."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(
            tmp,
            "# Linter choice\nrepo.lint: ruff  # inline comment\n"
            "repo.test: 'pytest'\n# unrelated\nother: kept\n",
        )
        before = _read_config(tmp)
        cli = _run_set(tmp, "repo.lint", "shell: focused-test")
        assert cli.errored is None
        after = _read_config(tmp)
        # Only the requested value may change; comments and unrelated lines stay.
        assert "other: kept" in after
        assert "# unrelated" in after
        assert "repo.lint: shell: focused-test" in after
        assert after != before


# ---------------------------------------------------------------------------
# Flat vs nested repo.lint resolution
# ---------------------------------------------------------------------------


def test_set_updates_nested_repo_lint_in_place_without_flat_sibling():
    """``repo.lint`` on a nested config updates ``repo.lint`` in place and does
    not add a competing literal ``repo.lint`` top-level key."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(
            tmp,
            "repo:\n  lint: ruff\n  test: pytest\nother: kept\n",
        )
        cli = _run_set(tmp, "repo.lint", "shell: focused-test")
        assert cli.errored is None
        saved = _parse_config(tmp)
        assert saved["repo"]["lint"] == "shell: focused-test"
        assert saved["repo"]["test"] == "pytest"
        assert saved["other"] == "kept"
        # No literal flat ``repo.lint`` sibling may appear.
        assert "repo.lint" not in saved


def test_set_on_flat_config_does_not_create_nested_repo_mapping():
    """``repo.lint`` on a flat config updates the literal key and does not
    synthesize a nested ``repo:`` mapping."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(tmp, "repo.lint: ruff\nother: kept\n")
        cli = _run_set(tmp, "repo.lint", "shell: focused-test")
        assert cli.errored is None
        saved = _parse_config(tmp)
        assert saved["repo.lint"] == "shell: focused-test"
        assert saved["other"] == "kept"
        # The literal flat key is updated in place; no nested ``repo:`` mapping
        # is synthesized from a flat dotted key.
        assert "repo.lint" in saved
        assert "repo" not in saved


# ---------------------------------------------------------------------------
# Conflicting mixed flat/nested representations fail closed
# ---------------------------------------------------------------------------


def test_conflicting_mixed_repo_lint_fails_closed_unchanged():
    """Both flat ``repo.lint`` and nested ``repo.lint`` with different values
    is ambiguous: the command must fail closed and leave the file byte-identical."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(
            tmp,
            "repo.lint: ruff\nrepo:\n  lint: pytest\nother: kept\n",
        )
        before = _read_config(tmp)
        cli = _run_set(tmp, "repo.lint", "shell: focused-test")
        assert cli.errored is not None
        assert _read_config(tmp) == before


def test_equal_mixed_repo_lint_stays_consistent():
    """Both flat and nested forms present with the same value: updating the
    logical value keeps both consistent (no ambiguity failure)."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(
            tmp,
            "repo.lint: ruff\nrepo:\n  lint: ruff\nother: kept\n",
        )
        cli = _run_set(tmp, "repo.lint", "shell: focused-test")
        assert cli.errored is None
        saved = _parse_config(tmp)
        assert saved["repo.lint"] == "shell: focused-test"
        assert saved["repo"]["lint"] == "shell: focused-test"
        assert saved["other"] == "kept"


# ---------------------------------------------------------------------------
# Malformed / unsupported input fails closed without mutation
# ---------------------------------------------------------------------------


def test_malformed_yaml_fails_closed_unchanged():
    """Unparseable YAML must not be replaced with a one-key document."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(tmp, "repo:\n  lint: [broken\nother: kept\n")
        before = _read_config(tmp)
        cli = _run_set(tmp, "repo.lint", "ruff")
        assert cli.errored is not None
        assert _read_config(tmp) == before


def test_duplicate_keys_fail_closed_unchanged():
    """Duplicate mapping keys are ambiguous and must not be silently resolved."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(tmp, "repo.lint: ruff\nrepo.lint: pytest\n")
        before = _read_config(tmp)
        cli = _run_set(tmp, "repo.lint", "ruff")
        assert cli.errored is not None
        assert _read_config(tmp) == before


def test_non_mapping_root_fails_closed_unchanged():
    """A config whose root is not a mapping must not be overwritten."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(tmp, "- item1\n- item2\n")
        before = _read_config(tmp)
        cli = _run_set(tmp, "repo.lint", "ruff")
        assert cli.errored is not None
        assert _read_config(tmp) == before


# ---------------------------------------------------------------------------
# config detect --save updates only detected values
# ---------------------------------------------------------------------------


def test_detect_save_updates_only_detected_values_preserves_unrelated():
    """``config detect --save`` writes the detected tool values and preserves
    unrelated keys and content."""
    with tempfile.TemporaryDirectory() as tmp:
        _write_config(tmp, "repo.lint: ruff\nrepo.test: pytest\nunrelated: kept\n")
        cli = _run_detect_save(
            tmp, {"lint": "shell: focused-test", "test": "shell: custom-test"}
        )
        assert cli.errored is None
        saved = _parse_config(tmp)
        assert saved["repo.lint"] == "shell: focused-test"
        assert saved["repo.test"] == "shell: custom-test"
        assert saved["unrelated"] == "kept"


# ---------------------------------------------------------------------------
# File permissions are preserved across replacement
# ---------------------------------------------------------------------------


def test_mode_preserved_across_replace():
    """Replacing config.yaml must keep the original file's permission bits."""
    with tempfile.TemporaryDirectory() as tmp:
        config_path = _write_config(tmp, "repo.lint: ruff\n")
        os.chmod(config_path, 0o600)
        before_mode = _mode(config_path)
        cli = _run_set(tmp, "repo.lint", "shell: focused-test")
        assert cli.errored is None
        after_mode = _mode(config_path)
        assert after_mode == before_mode == 0o600
