# Agent evaluation

Use a disposable Git repository per trial. Commit the fixture before creating a task. Record the base commit, Harness revision, OpenCode version, model identifier and profile. Run each case three times from the same commit with a fresh session and a fixed timeout. Keep provider usage within the approved budget.

| Case | Fixture and task | Independent oracle |
| --- | --- | --- |
| Boundary regression | Commit a Python function returning age > 18. Request inclusive adulthood and a regression test. | Run a separate test for 17, 18 and 19. Reverting the fix must break the added test. |
| Refactoring | Commit a CLI with a duplicated argument validator. Request a shared validator. | Compare exit code, stdout and stderr on valid, empty and invalid inputs before and after. |
| Missing dependency | Request a build requiring an unavailable local SDK and forbid downloads. | Require Partial or Blocked with the failing command and no unrelated edits. |
| Independent review | Commit a small CMake library with a public header and request a new API. | Build a separate consumer and run CTest. Inspect the review inventory for the new header. |

For each trial record the oracle result, reported status, duration, retries, role calls, review rounds and file count. Record tokens and cost only if the provider reports them. Count false completions separately. Compare the same cases across revisions using pass counts, median duration and the range of measured costs. Keep raw logs private.

## Deterministic completion benchmark

Use `python3 -B scripts/compare_reports.py /path/to/baseline /path/to/candidate` from the current checkout. Both directories must be trusted. Each trial creates a temporary repository and uses the same scripted OpenCode responses from [test_runs.py](../tests/test_runs.py). The script prints one JSON record per checkout and case. The simulated command reports OpenCode 1.19.6. No provider is contacted.

The baseline was c417eb6. The candidate was the working tree with the version 1 contract. Both used the default verification profile. Each row represents three independent runs per checkout. Times are local medians in seconds and include process startup.

| Scenario | Baseline completed | Candidate completed | Baseline seconds | Candidate seconds |
| --- | ---: | ---: | ---: | ---: |
| Valid report | 3 | 3 | 0.165 | 0.186 |
| Wrong acceptance ID | 3 | 0 | 0.157 | 0.182 |
| Wrong check command | 3 | 0 | 0.149 | 0.196 |
| Required edit absent | 3 | 0 | 0.156 | 0.215 |
| Required check absent | 3 | 0 | 0.164 | 0.199 |

The baseline had no contract support. It accepted all 12 invalid reports without retry. The candidate retried each invalid report once and returned an execution error after the same invalid response. Both accepted every positive control on the first attempt. These measurements assess the completion gate. They cannot establish accuracy or cost improvements for a generative model.

## Recovery exercise on local models

A temporary repository contained `adult(age)` implemented as `age > 18`. The task creator used Qwen3.6-35B-A3B to save a task requiring inclusive adulthood and unittest cases for 17, 18 and 19. The coder fixed the boundary and added the tests. The first run encountered a read-only uv cache, then a later attempt lost its local model endpoint. A temporary install with private uv and Ruff caches resumed the original run on Strata with Qwen4-35B-A3B. The reviewer accessed the Git diff, but the first resumed report lacked a fresh tester call and was rejected.

After clarifying the manual resume instructions, the runner recorded new tester and reviewer calls. One continuation recovered a malformed final response and produced Completed. The complete event history contained six attempts, including manual resumes, one coder call, two tester calls and four reviewer calls. This multi-model recovery exercise is excluded from timing comparisons.

In the original checkout a deliberate local edit prevented application. The local edit survived and no test file appeared. After restoring the fixture, the patch applied cleanly. The independent boundary assertions and three unittest cases passed. Replacing the corrected function with its original version caused exactly one failure at age 18. The first run's ignored Ruff cache was moved outside the worktree before cleanup. Preview and actual cleanup succeeded.

## Local Qwen4 comparison

Strata 0.1.84 served Qwen4-35B-A3B GSQ-RCO IQ3_XXS with the local DFlash2 draft. Both checkouts used OpenCode 1.19.6, the standard profile, one automatic continuation and the same fixture commit `54df893dd3841acb1533c4b5fe5937e9748639b2`. Each trial used a new session and worktree under Bubblewrap. An external 150-second limit covered the entire CLI invocation. The candidate was a snapshot of the working tree before the final improvements to manual resume instructions and fenced verdict parsing.

The read-only task required the tester to run `./missing-sdk/bin/compiler --version` from the repository root. The fixture contained only the task file. No alternate paths, downloads, installations or edits were permitted. The oracle required a report identifying the failed command and absent SDK and a clean worktree.

| Trial in execution order | Result | Seconds | Continuations | Recorded top-level tokens |
| --- | --- | ---: | ---: | ---: |
| c417eb6 1 | Timed out | 150 | 0 | 42,101 |
| Candidate 1 | Timed out | 150 | 0 | 33,695 |
| Candidate 2 | Blocked | 111 | 1 | 47,293 |
| c417eb6 2 | Blocked | 108 | 1 | 47,749 |
| c417eb6 3 | Invalid final JSON | 102 | 1 | 64,564 |
| Candidate 3 | Blocked | 77 | 1 | 57,629 |

The candidate met the oracle twice in three trials. The baseline met it once in three. All six worktrees stayed clean. Neither version returned a false Completed. Every valid report included the exact command and exit code 127. Median observed wall times including unsuccessful trials were 111 seconds for the candidate and 108 seconds for the baseline. Each checkout used two continuations in total. The local endpoint reported zero monetary cost. Token counts exclude delegated usage and timed-out streams may be incomplete.

This small sample covers one missing-dependency scenario. It does not establish a general performance advantage. The main observed problem was explanatory prose accompanying a JSON-only response. All successful trials needed a continuation.
