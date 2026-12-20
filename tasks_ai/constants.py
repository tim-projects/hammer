import os

import yaml


def load_config(tasks_path):
    config_path = os.path.join(tasks_path, "config.yaml")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r") as f:
                return yaml.safe_load(f) or {}
        except Exception:  # noqa: BLE001
            return {}
    return {}


def get_workflows(tasks_path):
    cfg = load_config(tasks_path)
    return cfg.get("workflows", {})


def save_config(tasks_path, cfg):
    config_path = os.path.join(tasks_path, "config.yaml")
    try:
        with open(config_path, "w") as f:
            yaml.safe_dump(cfg, f)
    except Exception:  # noqa: BLE001, S110
        pass


TASKS_DIR = ".tasks"
TASKS_BRANCH = "tasks"
DEFAULT_BRANCH = "main"
CURRENT_TASK_FILENAME = "current-task.md"
TASKS_GITIGNORE_TEMPLATE = """# Runtime lock
/.hammer-lock

# Local validation and logs
/.last_validation_hash
/log/

# Move transaction scratch (STAGING atomic-move staging copies)
/.ops/

# Python environments and caches
/.venv/
/venv/
__pycache__/
*.py[cod]
.pytest_cache/

# Local scratch and backups
tmp*
*.tmp
*.bak
*.txt

# Task records are persistent data and must be tracked by Git
!*.md
"""
TASKS_GITIGNORE_MANAGED_LINES = frozenset(
    {line for line in TASKS_GITIGNORE_TEMPLATE.splitlines() if line}
    | {
        "tasks/",
        "venv/",
        ".tasks/",
        ".tasks.bak/",
        "*.pyc",
        "*.md",
        "!README.md",
        "!AGENTS.md",
        ".hammer tasks/",
        ".hammer-lock",
        "/.ops/",
        "# User-authored entries",
    }
)
TASK_TYPES = ("task", "code", "issue", "docs", "epic", "test", "cyber", "goal")
CLI_TASK_TYPES = TASK_TYPES
STATE_FOLDERS = {
    "BACKLOG": "backlog",
    "READY": "ready",
    "PROGRESSING": "progressing",
    "TESTING": "testing",
    "REVIEW": "review",
    "STAGING": "staging",
    "PR": "pr",
    "PROVISIONING": "provisioning",
    "DONE": "done",
    "ARCHIVED": "archived",
    "REJECTED": "rejected",
    "BLOCKED": "blocked",
}
BRANCH_REQUIRED_TRANSITIONS = {
    "PROGRESSING": "TESTING",
    "TESTING": "REVIEW",
    "REVIEW": "STAGING",
    "STAGING": "PR",
    "PR": "PROVISIONING",
    "PROVISIONING": "DONE",
}
BRANCH_REQUIRED_STATES = tuple(BRANCH_REQUIRED_TRANSITIONS)
PIPELINE_STAGES = [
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
]
DEFAULT_ALLOWED_TRANSITIONS = {
    "BACKLOG": ["READY", "REJECTED"],
    "READY": ["PROGRESSING", "EPIC"],
    "PROGRESSING": ["TESTING", "BLOCKED", "REJECTED", "EPIC"],
    "TESTING": ["REVIEW", "BLOCKED", "REJECTED", "PROGRESSING"],
    "REVIEW": ["STAGING", "TESTING", "BLOCKED", "PROGRESSING", "REJECTED"],
    "STAGING": [
        "PR",
        "DONE",
        "ARCHIVED",
        "REVIEW",
        "BLOCKED",
        "REJECTED",
        "PROGRESSING",
    ],
    "PR": ["PROVISIONING", "STAGING", "BLOCKED", "REJECTED", "PROGRESSING"],
    "PROVISIONING": ["DONE", "ARCHIVED", "PR", "REJECTED"],
    "DONE": [
        "ARCHIVED",
        "STAGING",
        "PR",
        "PROVISIONING",
        "TESTING",
        "BLOCKED",
        "PROGRESSING",
    ],
    "BLOCKED": [
        "READY",
        "PROGRESSING",
        "TESTING",
        "REVIEW",
        "STAGING",
        "PR",
        "PROVISIONING",
        "DONE",
        "EPIC",
    ],
    "ARCHIVED": ["READY", "TESTING"],
    "REJECTED": ["PROGRESSING", "PR", "PROVISIONING"],
    "EPIC": ["PROGRESSING", "BLOCKED"],
}
ALLOWED_TRANSITIONS = DEFAULT_ALLOWED_TRANSITIONS
KEY_MAP = {
    "Id": "Id",
    "Ti": "Title",
    "St": "State",
    "Cr": "Created",
    "Bl": "BlockedBy",
    "Pr": "Priority",
    "Ar": "ArchivedAt",
    "Tp": "TestsPassed",
    "TpBase": "TestsPassedBase",
    "Rc": "RegressionCheck",
    "Pt": "Parent",
    "Ep": "Epic",
    "Ap": "Approval",
    "ApSha256": "ApprovalPatchSha256Hashes",
    "ApAt": "ApprovedAt",
    "ApBase": "ApprovedBase",
}
ALLOWED_CONFIG_KEYS = {
    "story",
    "tech",
    "criteria",
    "plan",
    "tasks_dir",
    "store_version",
    "repo.lint",
    "repo.lint_secondary",
    "repo.test",
    "repo.type_check",
    "repo.format",
    "repo.skip_user_test_prompt",
    "workflows",
}
AGENT_GUIDANCE = "\nAGENT OPERATIONAL PROTOCOL:\n0. HELP: Always use -j for JSON output. Use tasks <command> -h for any subcommand.\n1. OUTPUT: Always use -j flag for machine-parseable JSON. \n   Schema: {\"success\": bool, \"error\": str|null, \"messages\": [str], \"data\": {}}\n2. TASK REFERENCES: Use the numeric Id (e.g., \"1\") instead of the filename for all operations. \n   Run 'list' to see task Ids alongside titles.\n\n   This bypasses the need for 3 separate move commands.\n3. PIPELINE: BACKLOG -> READY -> PROGRESSING -> TESTING -> REVIEW -> STAGING -> PR -> PROVISIONING -> DONE -> ARCHIVED.\n   PR judges merge viability; PROVISIONING is the shared funnel into the default branch.\n   Promotion refuses a dirty task worktree; commit changes manually before moving.\n4. CREATION: 'create' requires --story, --tech, --criteria, and --plan. \n   --repro is mandatory for --type issue. Titles must be >= 10 chars.\n   Task types are task, issue, docs, and epic. Normal tasks and issues create a paired user-test task; epics create exactly one record.\n 6. REVIEW & REGRESSION CHECK:\n    - When moving to REVIEW, a diff is auto-generated at `.tasks/review/<task_id>.patch`.\n    - Audit the diff for regressions, breaking changes, or unexpected side-effects.\n    - If issues found, move task back to PROGRESSING/TESTING to fix, then re-test.\n    - Once clean, run `tasks modify <id> --regression-check` to set Rc flag.\n    - STAGING/DONE/ARCHIVED transitions require Rc flag (regression check passed).\n 7. PROGRESS: Use 'modify' to update --progress, --findings, or --mitigations.\n    - Updates to the active task automatically sync to 'current-task.md'.\n    - Use '.tasks/progressing/<task_id>/current-task.md' as primary scratchpad.\n 8. SYNC: Use 'checkpoint' to pull git commits and current-task.md into task file.\n    Use 'hammer sync' to keep testing, staging, and main branches aligned.\n  9. ARCHIVING: When moving STAGING -> ARCHIVED:\n     - Branch must be merged to main first (use 'hammer tasks move <id> DONE')\n     - Use 'tasks move <id> ARCHIVED -y' to auto-push and delete branch\n     - Or move to REJECTED if code was not merged\n 10. BACKUP & RESTORE:\n     - The 'tasks' branch (local and remote) serves as a continuous backup of the .tasks worktree.\n     - Archiving a task automatically triggers a save to the remote 'tasks' branch.\n     - Use 'hammer tasks restore' to recover .tasks from backup if lost or corrupted.\n     - Use 'hammer tasks save' to manually create a backup at any time.\n 11. RULES: \n     - All blockers (Bl) in metadata MUST be DONE or ARCHIVED before moving to PROGRESSING.\n     - Use 'list' to find tasks and 'current' to see full metadata/logs.\n 12. ERROR RECOVERY: If a command fails, read the 'error' field in the JSON response. \n     The 'hint' provides actionable next steps.\n"
RETENTION_DAYS = 90
