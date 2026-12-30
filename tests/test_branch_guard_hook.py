import os
import shutil
import subprocess
import tempfile
from pathlib import Path

HOOK_SOURCE = Path(__file__).resolve().parents[1] / ".githooks" / "post-checkout"


def _make_repo():
    tmp = tempfile.mkdtemp()
    repo = Path(tmp) / "repo"
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-m",
            "init",
        ],
        check=True,
        capture_output=True,
    )
    shutil.copy(HOOK_SOURCE, repo / ".git" / "hooks" / "post-checkout")
    os.chmod(repo / ".git" / "hooks" / "post-checkout", 0o755)
    return repo


def _checkout(repo, name, env_extra=None):
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        ["git", "-C", str(repo), "checkout", "-b", name],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def test_hook_blocks_nonconformant_branch():
    repo = _make_repo()
    result = _checkout(repo, "badname")
    assert result.returncode != 0
    assert "naming convention" in result.stderr


def test_hook_allows_hammer_branch():
    repo = _make_repo()
    result = _checkout(repo, "badname", {"HAMMER_INTERNAL_CALL": "1"})
    assert result.returncode == 0


def test_hook_allows_conformant_branch():
    repo = _make_repo()
    result = _checkout(repo, "735-task-something")
    assert result.returncode == 0


def test_hook_allows_conformant_stage_branch():
    repo = _make_repo()
    result = _checkout(repo, "735-PROGRESSING")
    assert result.returncode == 0


def test_hook_allows_plain_switch():
    repo = _make_repo()
    result = subprocess.run(
        ["git", "-C", str(repo), "checkout", "main"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
