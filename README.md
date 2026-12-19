# Harness for OpenCode v1

[English](README.md) | [Russian](README.ru.md)

Harness runs OpenCode 1.19.6 with a shared engineering configuration. The `harness` command forwards ordinary OpenCode arguments and starts in the current project directory.

## Installation

Use Linux with Bash, Python 3, Git, `uv`, and OpenCode 1.19.6 in `PATH`. To use OpenRouter, run `opencode auth login --provider openrouter` or set `OPENROUTER_API_KEY`.

To use the model the prompts were developed with, set `model` to `openrouter/deepseek/deepseek-v4.1-flash-1214` in your local OpenCode configuration. If OpenCode reports `Model not found`, refresh the catalog with `opencode models openrouter --refresh`.

During development, run `/path/to/harness/bin/harness` from any project. To install from this repository, run the installer.

```bash
./install.sh
```

Run `harness doctor` to check the required commands and OpenCode version. Missing optional formatters and language servers are reported separately. The command exits with code `1` for missing requirements.

The installer rejects unexpected files and symbolic links in the packaged trees. The OpenCode dependency directory, package and lock files and the Git MCP virtual environment are excluded from verification.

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

The launcher enables OpenCode's LSP tool for all engineering roles. Python uses `ty` and C/C++ uses `clangd` by default. Put the corresponding executable in `PATH`. For C++, make the project's `compile_commands.json` or `compile_flags.txt` available to clangd. Inspect the available tool permissions with `harness debug agent engineering/explorer`.

All engineering roles can use OpenCode's `grep`. OpenCode evaluates `read` permissions for direct file reads and `grep` permissions for search expressions, so search results can include files subject to direct-read restrictions.

## Read-only Git MCP

The upstream MCP reference servers are pinned as the `vendor/mcp-servers` Git submodule. The installer initializes it when needed and packages the Git server with its dependency lock. For a fresh development checkout, initialize it with `git submodule update --init` before using `bin/harness`. On the first server launch, `uv` can download the locked dependencies.

Every engineering role can inspect the current Git worktree through `harness_git`. The server offers status, diffs, history, branch and remote information, and a complete list of changed files including nested untracked files. Use the current worktree root for tools with a `repo_path` parameter. In a directory outside Git, the server exposes an empty tool list. Check the connection with `harness mcp list`.

The reviewer uses the Git MCP and the usual inspection tools. Shell access is limited to the coder and tester for implementation, builds, and checks.

## Automatic formatting

OpenCode formats Python and C/C++ source after its edit, write, and patch tools run, including in the TUI and `task-run`. Install Git, `darker[ruff]` 3.0 or later, and `clang-format` for the languages you use. For example, `uv tool install 'darker[ruff]>=3'` installs Darker and Ruff together.

Files present in `HEAD` and tracked in the index are formatted against `HEAD`, including both staged and unstaged changes. Darker uses Ruff for Python and can format the surrounding part of an affected statement. For C/C++, Harness applies only clang-format replacements inside the changed lines. New files, including staged additions, and files outside Git are formatted in full. The formatters use project configuration, such as `ruff.toml`, `pyproject.toml`, or `.clang-format`.

For code written directly by a shell command or generator, the coder runs `python3 "$HARNESS_FORMAT_FILE" -- <file> ...` on the affected source files.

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

Use `harness task-run tasks/my-task.md --timeout 3600` to limit OpenCode to one hour across all attempts. The value is a positive integer in seconds. By default there is no timeout. On timeout Harness stops the OpenCode process group, exits with code `1`, and keeps the worktree and event log.

For changed files, `Completed` requires each path exactly once in the review list. The latest tester and reviewer calls after the last coder call must both have completed successfully. This checks tool execution. Harness cannot independently verify free-form review conclusions.

Each run snapshots the task file and creates a separate Git worktree from the current `HEAD` commit. Uncommitted edits stay in the original worktree. Commit any changes the task depends on before running it.

The autonomous orchestrator delegates implementation to the coder and verification to the tester and reviewer. Review covers modified and deleted files and new files that Git does not ignore. The final JSON report goes to stdout. Exit code `0` means `Completed`, `3` means `Partial`, and `4` means `Blocked`. Code `1` indicates an execution or report validation error, and `2` indicates an input error.

`task-run` runs without interactive approvals. It denies the team's sensitive-file and external-directory approval rules, and OpenCode automatically rejects approval requests that still arise. If the run ends without a valid final report, by default the launcher attempts one continuation in the same session and worktree. A second invalid report is an execution error.

In the TUI, open `/agents`, select `engineering/autonomous-orchestrator`, and ask it to execute a task file. Harness automatically rejects permission requests for the selected agent and its subagents with feedback to continue through permitted alternatives. Other agents retain normal interactive approvals. The TUI works in the current checkout. Use `task-run` for an isolated worktree, report validation, and session recovery.

The command prints the worktree and log paths to stderr. Under `${XDG_DATA_HOME:-$HOME/.local/share}/harness/runs/`, each run keeps its worktree, task snapshot, OpenCode session database, `events.jsonl`, and validated `report.json`. Use `task-clean` to remove a run after preserving the changes.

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

Run `scripts/check-python` from the repository before submitting Python changes. Install ty and uv, then initialize the Git MCP submodule with `git submodule update --init -- vendor/mcp-servers`. The script synchronizes the locked Git MCP environment for import resolution and runs ty with warnings treated as failures, Ruff lint and a formatting check. If Ruff is absent it uses uvx. The checks cover Harness source, utilities and tests. The external MCP submodule maintains its own project configuration.

Fix diagnostics at the source. Inline suppression comments including `noqa`, `ty: ignore` and `type: ignore` fail the local policy test even when the underlying tool would accept them.

Integration tests run OpenCode 1.19.6 against a local model fixture and require no OpenRouter key.

```bash
python3 -B -m unittest discover -s tests -v
```

## Managing runs

Use `harness version` to print the Harness and OpenCode versions. See the [work plan](docs/roadmap.md) and [evaluation protocol](docs/evaluation.md).

From the original checkout, replace `run-ID` with the ID returned by `task-run`.

```bash
harness task-list
harness task-show run-ID
harness task-diff run-ID
harness task-resume run-ID --timeout 1800
harness task-apply run-ID
harness task-clean run-ID --dry-run
harness task-clean run-ID
```

Resume only unfinished runs. Inspect the patch before applying a completed run. Apply writes to the original working tree without committing. Resolve conflicts manually. Cleanup removes the worktree and run data, including logs and the session database. Preserve evidence before cleanup. Use `task-list` and `task-show` to inspect archived reports without run metadata while the original task file still exists in the checkout. Archives are read-only.

A worktree separates edits. Shell commands still run with your account's permissions. Use a disposable environment for untrusted projects. Task snapshots, logs and databases may contain private content or secrets.

### Optional task contract

Use plain Markdown or put this section in the task. Give each required criterion and command a stable ID.

````markdown
## Harness contract
```json
{"requires_changes":true,"acceptance":{"AC-1":"Reject empty names"},"checks":{"T-1":"python3 -m unittest"}}
```
````

Select `--profile standard` (default), `fast` (review optional) or `thorough` (additional exploration and planning). The runner checks report coverage. Independently validate the patch before deployment.

### Limits and retention

Both `task-run` and `task-resume` accept `--idle-timeout 600` (seconds between output lines) and `--max-retries 1` (additional attempts after invalid reports, zero disables them). There is no default inactivity limit. Set limits again on manual resume.

Use `--isolate-writes` with Linux Bubblewrap to mount the host filesystem read-only and allow writes in the run worktree and private runtime directory. The run keeps this option on resume. This changes data and cache paths. Use environment-based credentials and preinstall dependencies. Network access, host reads and inherited environment variables remain available. This mode does not protect secrets.

Preview retention with `harness task-clean --older-than 30 --dry-run`. Omit `--dry-run` to remove eligible completed runs whose metadata was last modified over 30 days ago. Busy runs, ignored files and unapplied changes can prevent deletion. Check stderr for skipped runs.

The launcher builds configuration in `runtime_config.py`. The runner owns process lifetime, `reports.py` validates output and `run_store.py` locks and transfers results through Git. See the [interface reference](docs/interfaces.md).
