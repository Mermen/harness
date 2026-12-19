# Task and run interfaces

## Task input

Use a nonempty UTF-8 Markdown file in the current Git checkout. Only committed changes are present in the new worktree. The task itself may be uncommitted. A single optional section headed `## Harness contract` takes one fenced JSON object.

```json
{
  "schema_version": 1,
  "id": "create-file",
  "requires_changes": true,
  "acceptance": {"AC-1": "Create file"},
  "checks": {"T-1": "check"}
}
```

The acceptance map is required and nonempty. Check commands match exactly. Duplicate keys, unknown top-level properties and empty IDs are invalid. The runner supplies task text to the orchestrator. Validation compares IDs and command strings. It cannot establish the truth of model-provided evidence.

## Report version 1

A successful process writes a single validated report to stdout. The same object is saved as report.json. This example shows the model-supplied fields before the runner appends metadata.

```json
{
  "status": "Completed",
  "summary": "Created the requested file.",
  "acceptance": [{"id":"AC-1","criterion":"Create file","status":"passed","evidence":"result.bin exists"}],
  "checks": [{"id":"T-1","command":"check","status":"passed","evidence":"exit 0"}],
  "reviewed_files": ["result.bin"]
}
```

Each result accepts passed, failed, blocked or unverified. Completed requires all listed items to pass, at least one criterion and coverage of the contract. For changed files the runner requires successful verification calls after coding. In standard and thorough profiles it also compares the review inventory against Git. A structured negative verdict invalidates verification. Legacy plain-text subagent output still counts as a completed call. The runner cannot infer a reliable verdict from that text.

| Exit | Result |
| --- | --- |
| 0 | Completed |
| 1 | Execution or validation failure |
| 2 | Invalid input |
| 3 | Partial |
| 4 | Blocked |

The runner adds schema_version (1), task_id (nullable), run_id, task, base_commit, worktree, changed_files, profile and metrics. Attempts include manual resumes. Retries count attempts after the first. Agent calls and review rounds come from task events. Duration accumulates execution seconds. File count reflects the final inventory. Cost and tokens, when available, sum top-level step_finish events and can omit delegated usage.

## Recovery

Run metadata lives in run.json. Lists are scoped to the original checkout. A nonblocking per-run lock excludes simultaneous management operations. A hard kill may leave a Running record after the lock is released. Check the process and event log before resuming. Keep the original checkout and run directory in place.

Only apply completed results whose Git tree still matches the recorded tree. The temporary Git index includes nonignored new files. Review any ignored output and transfer it separately. The patch excludes submodule changes and refuses overlapping local changes. Preserve any manual edits before cleanup.

## Upgrade

Use a fresh release number for modified files. Reinstalling a previously used version verifies the saved copy. During development use bin/harness directly or install into isolated XDG_DATA_HOME and HARNESS_BIN_DIR directories. Roll back by running the desired tag's installer. If run.json is absent, task-list and task-show can read an archived report when the original task file still exists in this checkout. Archived records have archived=true. Their metrics are reconstructed from available events. Missing duration and attempt counts remain null. Resume, diff, apply and cleanup are disabled for archives. If the task path is unavailable, inspect the files manually.

### Version handling

The contract, run metadata, validated report and metrics each use the integer schema_version 1. Omitting the version selects the legacy v1 interpretation. Explicit unsupported versions are rejected when loading these structures. An event summary is stored under metrics. It counts task tool events by role and includes duration_seconds, attempts, retries, review_rounds and file_count. A missing aggregate usage field means unknown usage. Malformed JSON lines are skipped during reconstruction.

Compare the [task](../tests/fixtures/v1/task.md), [event log](../tests/fixtures/v1/events.jsonl) and [report](../tests/fixtures/v1/report.json) with the [legacy report](../tests/fixtures/legacy/report.json). Raw events are owned by OpenCode. Version 1 covers the derived summary.

## Compatibility checks

The pinned version lives in bin/opencode-version. To test a candidate locally, use a disposable checkout, put the candidate executable first in PATH, update bin/opencode-version there and run `python3 -B -m unittest discover -s tests -p test_harness.py -v`. A candidate failure requires inspecting the OpenCode event stream, permission behavior, SDK and formatting hooks before changing the pin. The fixture suites in tests/test_runs.py and tests/test_reliability.py cover contract handling, verification and lifecycle errors. The local model in tests/test_harness.py exercises OpenCode itself.

## Local compatibility and rollback evidence

The supported pin remains OpenCode 1.19.6. Two Linux integration runs against 1.19.5 each passed 15 of 16 tests. In both runs the autonomous TUI stayed at the approval dialog for reading approval.txt instead of rejecting the request and continuing. The 1.19.6 suite completed that case. Keep the current pin.

A disposable install exercised 0.6.9 from c417eb6, a temporary 0.7.0 build from the working tree, rollback through the 0.6.9 installer and reactivation of the temporary build. The launcher resolved to the expected release each time. The 0.7.0 identifier was used only in the temporary copy.

Before upgrading, keep the old installer and any run directories needed for recovery. Use a new release number for a changed installation. Run doctor, inspect the saved task list and verify the Git MCP connection with `harness mcp list`. On first use, allow uv to prepare the MCP environment before enabling write isolation. Isolated runs use private uv and Ruff caches so the normal caches can remain read-only.

A manual resume begins a new verification window. The previous session supplies context. Earlier verification calls cannot certify a worktree that may have changed between invocations. The tester and required reviewer must run again for changed files. Automatic retries within one invocation retain verification events until the next coder call.
