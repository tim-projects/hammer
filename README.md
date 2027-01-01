# **HAMMER IS BOSS.** LLM SUBMIT. POUND weak code through quality gates to DONE! **CODE QUALITY 10X!**

<img src="hammer-icon.webp" width="300"/>

Your lite/small local or cloud LLM writes code. Without HAMMER you get toy prototypes that break in production. HAMMER blocks weak code with test and lint gates, forces complete specs, and tracks every change in git.

Agents can't skip steps. Result: shippable code that doesn't explode in production.

**Zero deps. Git-powered. One-line install.**

## Ship BETTER and CHEAPER with HAMMER: AI-Powered Git-Backed Project Management 🔨⚔️

`tasks` = complete system IN your repo.  
State machines + quality gates + audit trails + git worktrees.  
**Built for AI agents.**

## 🚀 One-Line Install

**HAMMER SMASH INSTALL!**
```bash
curl -sSL https://raw.githubusercontent.com/tim-projects/hammer/main/install.sh | bash
```
Installs `hammer` to `~/.local/bin/hammer`. No sudo.

**Global HAMMER:**
```bash
curl -sSL https://raw.githubusercontent.com/tim-projects/hammer/main/install.sh | sudo bash -s -- --system
```

**Note:** After installation, if `hammer` commands are not found, run `hash -r` to refresh your shell's command cache, or open a new terminal window. This ensures the shell recognizes the newly created symlinks.

## 🛠️ Getting Started

Add this to the top of your AGENTS.md:

```
Directive: "Manage project tasks using the tasks command. Run hammer tasks -h to discover the interface and operational protocol."
```

Agent autonomously runs:
1. `hammer tasks init` - Initialize system
2. `hammer tasks list` / `hammer tasks create` - Discover/create tasks
3. `hammer tasks move` - Move through Git-native state machine

## 🔨 HAMMER PIPELINE

**HAMMER DRIVES THE PIPELINE. WEAK CODE GETS SMASHED.**

The Hammer Pipeline forces code through mandatory **Stages**, ensuring compliance through automated **Checks (Guardrails)** and atomic **Jobs**.

| Terminology | Hammer's "Brutalist" Twist |
| :--- | :--- |
| **Pipeline** | The forced path to production. |
| **Stage** | A mandatory segment that *must* be completed. |
| **Job** | An atomic action—the tool executes with maximum force. |
| **Check** | A validation "Guardrail"—the pipeline halts if these fail. |

### 1. Pipeline Structure
The Pipeline consists of sequential Stages (BACKLOG -> READY -> PROGRESSING -> TESTING -> REVIEW -> STAGING -> PR -> PROVISIONING -> DONE -> ARCHIVED). `PR` judges the finalized feature for merge viability, and `PROVISIONING` is the shared funnel into the default branch.

* **Automation Engine:** The mechanism that executes the Pipeline.
* **Automation Rule:** The Automation Engine will chain all Jobs within a Stage automatically.
* **Halt Policy:** The Pipeline halts only when a Check fails or Manual Intervention (e.g., audit) is required.

### Canonical vNext Resolution

The release has one supported path for every resolved value:

- **Default branch:** local `main`. `master`, `origin/HEAD`, and other default-branch names are unsupported.
- **Task record:** `.tasks/<state>/<id>-<type>-<slug>/meta.json`, with numeric `Id` and canonical `Br` metadata.
- **Task branch:** the `Br` value. Folder names are not branch aliases.
- **Review patches:** `.tasks/review/<numeric-id>/patches/`.
- **Review audit:** `.tasks/review/<numeric-id>.audit`.
- **Review receipts:** `reviews.json` inside the task record.

Missing or unsupported forms fail with an actionable error. Operators migrate old records and artifacts manually; the runtime does not search legacy locations or aliases.

### Upgrading an existing store

Existing installations must migrate manually to the vNext store and record
formats. Follow the [vNext manual migration guide](docs/VNEXT_MIGRATION.md);
the release does not migrate stores, records, branches, hashes, or artifacts
automatically.

## 🔨 HAMMER PIPELINE STAGES

```
BACKLOG → READY → PROGRESSING → TESTING → REVIEW → STAGING → PR → PROVISIONING → DONE → ARCHIVED
                                                      ↓       ↓             ↓
                                                 REJECTED REJECTED      REJECTED
```

**HAMMER CHECKS BLOCK WEAK CODE:**
| Stage | Check Requirement |
|------|-------------|
| PROGRESSING | Complete story/tech/plan |
| TESTING | `hammer check all` PASSES |
| REVIEW | Tests pass + branch pushed + diff generated |
| STAGING | Regression check passed (Rc flag) |
| PR | Finalized feature judged for merge viability |
| PROVISIONING | Shared promotion funnel into the default branch |
| DONE | Merged to main |
| ARCHIVED | Merged to main + regression check passed |

## 💥 HAMMER vs Chaos

| Without HAMMER | With HAMMER |
|----------------|-------------|
| Scattered notes | **HAMMER AUDIT!** Git log every smash |
| Manual updates | **HAMMER PIPELINE!** Checks block weak code |
| Lost context | **HAMMER HISTORY FULL!** Every change tracked |
| "What's ready?" | **HAMMER PIPELINE CLEAR!** Stages enforced |
| Agent chaos | **HAMMER ATOMIC ID!** Blockers + branch lock |

## 🛠️ HAMMER COMMANDS

### Task Management
```bash
hammer tasks init                    # HAMMER BUILD SYSTEM!
hammer tasks status -j                # FAST NORMALIZED BOARD STATUS!
hammer tasks list                     # SHOW ALL!
hammer tasks create "SMASH BUG"       # NEW METAL!
hammer tasks create "SHIP EPIC" --type epic  # ONE EPIC RECORD, NO PARTNER TEST!
hammer tasks create "SMASH BUG" --criteria /tmp/criteria.md   # FLAGS TAKE A FILE PATH!
hammer tasks show 42                  # METAL DETAIL!
hammer tasks current                  # ACTIVE METAL!
```

Task types are `task`, `issue`, `docs`, and `epic`. Normal tasks and issues
retain the automatic paired user-test task. An epic uses the same properties,
parent-child links, blockers, state workflow, review pipeline, and promotion
behavior as a task, but creates exactly one record with no partner test.

### Board status for agents

Use `hammer tasks status -j` for a fast, read-only board report. It performs one
local store inventory and one local worktree lookup; it does not run validation,
fetch, push, `doctor`, or `guard`. The default `actionable` scope counts every
task by physical state but returns only READY-through-PROVISIONING tasks and
records with local integrity issues. Use `--all` to return every canonical task.

The JSON envelope has `data.schema_version`, `data.scope`, `data.summary`,
`data.tasks`, and `data.issues`. Each task row contains its numeric ID, title,
type, declared and folder states, priority, branch, parent, blockers and their
states, criteria completion, pipeline gate flags, worktree path, integrity
codes, and a concise next action. `data.issues` contains local record findings
with the affected task ID, path, code, and message.

```json
{
  "success": true,
  "messages": [],
  "data": {
    "schema_version": 1,
    "generated_at": "2026-12-11T06:00:00Z",
    "scope": "actionable",
    "summary": {
      "task_count": 1,
      "counts_by_state": {"PROGRESSING": 1},
      "active_task_ids": [42],
      "blocked_task_ids": [],
      "issue_task_ids": []
    },
    "tasks": [],
    "issues": []
  }
}
```

Use progressively deeper reports when needed:

1. `hammer tasks status -j` — fast board facts and local record issues.
2. `hammer tasks doctor -j` — task record diagnosis and repair details.
3. `hammer guard scan -j` — branch, ref, and worktree integrity.

### Explicit default-branch whitelist commits

A repository can list exact default-branch paths that an operator may commit
before a direct task merge. Configure them in the repository's
`pyproject.toml`:

```toml
[tool.tasks_ai.repo]
default_branch_commit_paths = ["AGENTS.md"]
```

Paths must be repository-relative exact file paths. Absolute paths, `..`
escapes, patterns, directories, and duplicate normalized paths are rejected.
From a checkout of the default branch, run:

```bash
hammer repo commit-whitelisted "docs: update AGENTS.md"
```

The command commits only changed configured paths. It never stages unrelated
files and leaves every non-whitelisted working-tree byte and staged/unstaged
index state unchanged. It does not push. Direct task merges still fail closed
when non-whitelisted tracked files are dirty or when incoming changes overlap
a dirty protected path.

### POUND THROUGH STAGES
```bash
hammer tasks move 42 PROGRESSING     # START SMASH! (Creates branch)
hammer tasks move 42 TESTING         # ✅ HAMMER LIKE! MOVE → TESTING ⚔️🔨
hammer tasks move 42 DONE            # 🔨 HAMMER SMASH GOOD! DONE! ⚔️🔨
```

### QUALITY SMASH
```bash
hammer check all                     # SMASH ALL CHECKS!
hammer check lint --fix              # FIX WEAK CODE!
hammer check test                    # RUN THE TEST SUITE!
```

## 🎯 REAL HAMMER FLOW

```bash
hammer tasks init                    # ✅ HAMMER LIKE! SYSTEM READY! ⚔️🔨
hammer tasks create "SMASH LOGIN"    # NEW METAL 42!
hammer tasks move 42 PROGRESSING     # BRANCH CREATE!
hammer check all                     # ❌ TEST BREAK! HAMMER SAY NO! FIX! 🔨
# LLM FIXES...
hammer tasks move 42 TESTING         # ✅ HAMMER LIKE! MOVE → TESTING ⚔️🔨
hammer tasks move 42 DONE            # 🔨 HAMMER SMASH GOOD! DONE! ⚔️🔨
```

## ⚙️ Task File (Git-Backed)

```yaml
***
Id: 42
Ti: Fix login bug
St: PROGRESSING
***
## Story
User cannot login with special characters in password.

## Plan
1. Fix regex validation
2. Test unicode input
3. Check error messages
```

### 🔐 Secret scanning

Hammer runs [Gitleaks](https://github.com/gitleaks/gitleaks) before two promotion points:

- **STAGING → PR:** scans the task-introduced commit range (`main..<task-ref>`) in Git mode.
- **PROVISIONING → DONE:** scans a detached snapshot of the accumulated `provisioning` tree in directory mode.

When Gitleaks is installed, both gates fail closed when the scanner fails or a secret is detected. If the configured binary is missing, Hammer prints a warning, skips scanning, and continues the promotion; the absence is never treated as a clean scan. Findings are redacted (`--redact=100`); Hammer never writes a Gitleaks report and records only sanitized rule, file, line, and fingerprint metadata in the task record.

**Supported version:** Gitleaks **8.30.1**. Install the release binary at the operator-managed path `~/tools/gitleaks/gitleaks`:

```bash
# Linux example; see the Gitleaks releases page for other platforms
mkdir -p "$HOME/tools/gitleaks"
curl -fsSL https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
  | tar -xz -C "$HOME/tools/gitleaks" gitleaks
chmod +x "$HOME/tools/gitleaks/gitleaks"
"$HOME/tools/gitleaks/gitleaks" version  # must print 8.30.1
```

Repository policy is declared in `pyproject.toml`:

```toml
[tool.tasks_ai.gitleaks]
version = "8.30.1"
binary = "~/tools/gitleaks/gitleaks"
config = ".gitleaks.toml"
baseline = ".gitleaks-baseline.json"
dir_baseline = ".gitleaks-baseline-dir.json"
```

Optional `.gitleaks.toml` rules and allowlists use Gitleaks' standard format. Use `useDefault = true` to extend the built-in rules instead of replacing them. Baselines must be generated by Gitleaks as JSON reports; keep the history baseline at `.gitleaks-baseline.json` and the directory baseline at `.gitleaks-baseline-dir.json`. Baseline changes are policy changes and require normal review.

## 🔧 HAMMER CONFIG
```bash
hammer tasks config detect           # HAMMER FIND TOOLS!
hammer tasks config set repo.test pytest
```

### Native project validation commands

Repositories with project-native checks can configure explicit shell commands
with the `shell:` prefix. Commands run from the repository root (or the current
task worktree):

```bash
hammer tasks config set repo.lint "shell: make lint"
hammer tasks config set repo.test "shell: make tests"
```

If lint also covers type checking and formatting, map those checks explicitly
instead of configuring unrelated language tools:

```bash
hammer tasks config set repo.type_check lint
hammer tasks config set repo.format lint
```

A configured command must exist and exit zero. Its output and non-zero exit
status are reported when it fails, and the promotion gate remains blocked.

### Optional Python lint companion

Ruff remains the required Python lint check. To additionally run
[`unref`](https://unref.readthedocs.io/en/latest/) for unreferenced Python
definitions, install it and explicitly enable the companion check:

```bash
pip install unref
hammer tasks config set repo.lint_secondary unref
```

The companion check is disabled by default. When enabled, it runs from the
current task worktree and blocks validation if `unref` reports findings or is
not installed. Ruff's `--fix` support is unchanged; `unref` has no autofix.

## 🎉 Why HAMMER RULES?

- **No external services** - Pure git
- **Zero deps** - One-line install  
- **Agent-optimized** - JSON output, clear protocol
- **Enforced quality** - Gates BLOCK weak code
- **Full lifecycle** - Backlog → DONE → ARCHIVED

**HAMMER IS BOSS. WEAK LLM SUBMIT. STRONG TEAM SHIP!** 🔨⚔️
```
# Update
Final pipeline verification
