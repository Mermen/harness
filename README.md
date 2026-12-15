# Harness for OpenCode v1

[English](README.md) | [Russian](README.ru.md)

Harness runs OpenCode 1.19.6 with a shared engineering configuration. The `harness` command forwards ordinary OpenCode arguments and starts in the current project directory.

## Installation

Use Linux with Bash, Python 3, and OpenCode 1.19.6 in `PATH`. The `task-run` command also requires Git. To use OpenRouter, run `opencode auth login --provider openrouter` or set `OPENROUTER_API_KEY`.

To use the model the prompts were developed with, set `model` to `openrouter/deepseek/deepseek-v4.1-flash-1214` in your local OpenCode configuration. If OpenCode reports `Model not found`, refresh the catalog with `opencode models openrouter --refresh`.

During development, run `/path/to/harness/bin/harness` from any project. To install from this repository, run the installer.

```bash
./install.sh
```

The installer copies the release to `${XDG_DATA_HOME:-$HOME/.local/share}/harness/releases` and places `harness` in `~/.local/bin`. Add that directory to `PATH` or run `~/.local/bin/harness` directly. Set `HARNESS_BIN_DIR` to choose another launcher directory.

To publish a new local release, increment `VERSION` and run the installer again. The installer checks the release files against a checksum manifest before activation. Installing the same version activates the verified saved copy. To roll back, run `install.sh` from a separate checkout of the desired tag, such as `v0.5.0`.

## Configuration

- `config/agents/` holds team folders. OpenCode uses agent identifiers of the form `<team>/<role>`. The agent Markdown metadata defines the role's permissions.
- `config/skills/<name>/SKILL.md` holds instructions for a repeatable procedure.
- OpenCode loads the model, providers, MCP, and custom language servers from its usual configuration files, such as `~/.config/opencode/opencode.jsonc` or the project's `opencode.jsonc`. Supply credentials through environment variables or OAuth.
- The launcher passes the harness defaults and skill reference permissions in memory through `OPENCODE_CONFIG_CONTENT`. An explicit caller override takes precedence over those defaults.

Use English for repository files. Maintain the Russian translation in `README.ru.md`.

The [prompting guide](docs/deepseek-prompting.md) covers DeepSeek V4.1 Flash 1214 and includes a handoff example and sources.

Inspect the effective setup from a project with `harness debug config`, `harness agent list`, `harness debug skill`, or `harness mcp list`.

The launcher enables OpenCode's LSP tool, and every engineering role can use it for code navigation. For C++ projects, install `clangd` and make the project's `compile_commands.json` or `compile_flags.txt` available to it. Inspect the available tool permissions with `harness debug agent engineering/explorer`.

All engineering roles can use OpenCode's `grep`. OpenCode evaluates `read` permissions for direct file reads and `grep` permissions for search expressions, so search results can include files subject to direct-read restrictions.

## C++ and Python skills

The coder and reviewer load the skill for the language they are changing and any specialized skill the task calls for. Local materials under each skill's `references/` directory ship with it. Project conventions take precedence over general guidance.

| Skill | When to use it |
| --- | --- |
| [`cpp-coding`](config/skills/cpp-coding/SKILL.md) | C++ implementation and review, including conventions, headers, errors, and checks drawn from LLVM. |
| [`cpp-ownership`](config/skills/cpp-ownership/SKILL.md) | Ownership, lifetime, and invalidation, based on the C++ Core Guidelines and Abseil. |
| [`llvm-development`](config/skills/llvm-development/SKILL.md) | llvm-project and LLVM APIs, including IR, passes, build targets, lit, and FileCheck. The tester can also load this skill. |
| [`python-coding`](config/skills/python-coding/SKILL.md) | Python implementation and review, including errors and regression tests, based on PEP 8, Google, CPython, and Django. |
| [`python-api`](config/skills/python-api/SKILL.md) | Public interfaces, typing, and docstrings, based on PEP 8, PEP 257, Google, and Django. |

## Engineering team

`harness` opens `engineering/orchestrator`. The orchestrator reads the project, clarifies the task, and delegates to six specialists. Its tools permit inspection and delegation. The coder owns implementation.

### Explore an idea with Grill Me

In `harness` or `harness task-create`, write `grill me about adding report exports`. The [`grill-me` skill](config/skills/grill-me/SKILL.md) asks one question at a time and provides a reasoned recommendation. The interactive orchestrator uses the agreed decisions to plan the work. The Task Creator records them in the task document.

### Prepare and run a task autonomously

From your project, start `harness task-create`. Discuss the task with `engineering/task-creator`. It saves an English Markdown file with the goal, scope, acceptance criteria, and checks. The `save_task` tool creates `tasks/` at the Git worktree root or, in a directory without Git, in the working directory.

Run the task from the same Git worktree.

```bash
harness task-run tasks/my-task.md
```

Each run snapshots the task file and creates a separate Git worktree from the current `HEAD` commit. Uncommitted edits stay in the original worktree. Commit any changes the task depends on before running it.

The autonomous orchestrator delegates implementation to the coder and verification to the tester and reviewer. Review covers modified and deleted files and new files that Git does not ignore. The final JSON report goes to stdout. Exit code `0` means `Completed`, `3` means `Partial`, and `4` means `Blocked`. Code `1` indicates an execution or report validation error, and `2` indicates an input error.

`task-run` runs without interactive approvals. It denies the team's sensitive-file and external-directory approval rules, and OpenCode automatically rejects approval requests that still arise. If the run ends without a valid final report, the launcher attempts one continuation in the same session and worktree. A second invalid report is an execution error.

In the TUI, open `/agents`, select `engineering/autonomous-orchestrator`, and ask it to execute a task file. Harness automatically rejects permission requests for the selected agent and its subagents with feedback to continue through permitted alternatives. Other agents retain normal interactive approvals. The TUI works in the current checkout. Use `task-run` for an isolated worktree, report validation, and session recovery.

The command prints the worktree and log paths to stderr. Under `${XDG_DATA_HOME:-$HOME/.local/share}/harness/runs/`, each run keeps its worktree, task snapshot, OpenCode session database, `events.jsonl`, and validated `report.json`. After saving the changes you want to keep, remove a clean run worktree with `git worktree remove`.

### Subagents

| Subagent | Responsibility |
| --- | --- |
| `engineering/coder` | Implements changes, writes tests where needed, and fixes defects. |
| `engineering/tester` | Runs tests and builds, reports failures and unverified scenarios. |
| `engineering/reviewer` | Independently reviews changes and reports concrete defects. |
| `engineering/explorer` | Finds entry points, related files, and existing solutions. |
| `engineering/product-manager` | Clarifies the user scenario, scope, and acceptance criteria. |
| `engineering/tech-lead` | Designs the solution and plans implementation and verification. |

## Harness tests

Integration tests run OpenCode 1.19.6 against a local model fixture and require no OpenRouter key.

```bash
python3 -B -m unittest discover -s tests -v
```
