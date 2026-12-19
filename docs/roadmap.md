# Harness work plan through 1.0

A checked item means implementation and a local check are complete. Release tags require a separate release decision. Terra implements the runner and launcher changes. Luna verifies each milestone in disposable repositories. The maintainer reviews diffs, docs and release evidence.

## 0.7 — Reliable execution

- [x] R1 Check required and optional tools, version mismatch and missing configuration with doctor. Report both versions offline.
- [x] R2 Compare the complete installed inventory and hashes. Reject extra plugins and links. Reinstall after MCP use and preserve the previous launcher on failure.
- [x] R3 Enforce a shared wall clock deadline and terminate the process group. Retain the snapshot and event log on interruption.
- [x] R4 Add an inactivity limit and configurable continuation count. Test silence, progress, invalid reports and exhausted budgets.
- [x] R5 Reject stale or failed verification after the last edit. Exercise malformed reports and missing file inventory.
- [x] R6 Run quick unit checks separately from the local model suite. Cover JSONC, Git paths, formatting, signals and installation.
- [x] R7 Extract common Git and report helpers. Centralize version and role/skill declarations. Detect drift without granting new permissions automatically.

## 0.8 — Run lifecycle

Depends on R2–R5. Preserve existing exit codes and machine-readable stdout.

- [x] L1 Persist ID, repository, base, times, status, attempts and termination reason atomically, including failed runs.
- [x] L2 List runs and show metadata and reports. Handle missing reports, old runs and concurrent writers.
- [x] L3 Show a complete patch including new, deleted, renamed, binary and unusual paths.
- [x] L4 Apply after checking base, destination and conflicts. Verify a failed apply leaves both trees intact.
- [x] L5 Resume a stopped session with its snapshot and database. Prevent concurrent resume and cleanup.
- [x] L6 Preview cleanup and remove only explicitly selected inactive, clean worktrees. Retain unsaved work.
- [x] L7 Document sensitive logs. Provide retention by age with a preview and explicit opt-in.
- [x] L8 Document worktree boundaries and offer optional process isolation. Verify filesystem boundaries in a disposable project.

## 0.9 — Agent quality

Depends on L1 and R5. Keep the existing roles and require explicit selection of reduced verification.

- [x] A1 Define stable task IDs, acceptance IDs, required checks and a change requirement. Preserve plain Markdown.
- [x] A2 Match required IDs against the final report. Reject omissions, duplicates and unmet change requirements.
- [x] A3 Collect structured tester and reviewer verdicts. Reject unresolved findings and failed checks even when tool calls completed.
- [x] A4 Implement fast, standard (default) and thorough profiles. Check actual delegation order and required roles.
- [x] A5 Use concise handoffs with files, decisions, checks and risks. Verify independent review against Git.
- [x] A6 Add debugging and testing skills with focused references. Verify discoverability and role permissions.
- [x] A7 Add refactoring, performance, CMake, Python packaging and C++ concurrency procedures. Validate triggers and references.
- [x] A8 Derive elapsed time, retries, role calls, review rounds and file counts. Report cost and tokens only when available.
- [x] A9 Define repeatable evaluation cases. Compare quality, duration, retries and cost on the same model and revision.

## 1.0 — Compatibility and release

- [x] S1 Freeze task, event summary and report schemas with versioned examples and compatibility fixtures.
- [x] S2 Document architecture, command reference, permissions, recovery, upgrade and rollback in the English and Russian guides.
- [x] S3 Test the pinned OpenCode version and test a candidate locally in a separate checkout. Record compatibility results.
- [x] S4 Exercise create → run → inspect → apply → verify → clean in a fresh installation. Repeat with conflicts, interruption and concurrent runs.
- [ ] S5 Review test evidence, known limitations and migration notes. Update VERSION and publish only when authorized.

## Remaining acceptance work

| Item | Already available | Next evidence required |
| --- | --- | --- |
| S5 | [Local upgrade and rollback](interfaces.md) | Release approval, final version and publication |

The current source version remains 0.6.9. A checked milestone item does not imply a published release. A3 validates structured negative verdicts. Legacy free-text responses remain compatible and require human review. L8 constrains filesystem writes and leaves reads and networking available.

## Local verification commands

```bash
bin/harness doctor
shellcheck bin/harness install.sh scripts/check-python
scripts/check-python
python3 -B -m unittest discover -s tests -v
git diff --check
```

The test run uses temporary projects and local model fixtures. For scope and limitations see [interfaces](interfaces.md).

See the [local model trials](evaluation.md), [compatibility results and migration notes](interfaces.md).
