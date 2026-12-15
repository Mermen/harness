# Prompting DeepSeek V4.1 Flash 1214

The harness prompts were developed with `openrouter/deepseek/deepseek-v4.1-flash-1214` through OpenCode 1.19.6. DeepSeek reports that the 1214 checkpoint reduces tool-call round trips by issuing calls in parallel. Its published 1214 coding benchmarks use Claude Code. The earlier V4.1 Flash technical report also compares several harnesses, including OpenCode. Test prompt changes in this harness before drawing conclusions about speed or quality. [DeepSeek 1214 model card](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214) · [DeepSeek V4.1 Flash technical report](https://arxiv.org/html/2609.19969v1#S5.SS3.SSS4) · [OpenRouter model listing](https://openrouter.ai/deepseek/deepseek-v4.1-flash-1214)

## Writing agent and skill prompts

These are conventions for this repository. They apply the model's tool-calling capability to a team that shares one checkout.

- Write English descriptions that tell the orchestrator when to select a role or skill. Keep stable role boundaries and output expectations in the prompt. Put the current objective, constraints, and relevant paths in the task message.
- Give each agent a concrete deliverable with evidence the next role can check. Ask for file references, commands and outcomes, or acceptance criteria. Separate confirmed results from assumptions and blocked checks.
- Group independent searches, file reads, and read-only handoffs when the available tools support parallel calls. Wait for prerequisite results before dependent work. Assign edits in a shared working directory to one agent at a time. [DeepSeek 1214 release notes](https://api-docs.deepseek.com/news/news261214/) · [OpenRouter tool calling](https://openrouter.ai/blog/tutorials/tool-calling/)
- Use the native tools OpenCode supplies. Keep prompt bodies in plain Markdown. DeepSeek's raw chat template and numeric reasoning prefix belong to its encoder. For OpenRouter, reasoning settings and the replay of reasoning blocks across tool calls belong to the API integration. This harness adds no provider-level reasoning override. [DeepSeek 1214 encoding reference](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214/blob/main/encoding/README.md) · [OpenRouter reasoning guide](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)

## Example handoff

```text
Role: engineering/tester
Goal: Verify that an empty import leaves the existing records intact.
Context: The coder changed src/import.ts and tests/import.test.ts.
Acceptance: Empty input returns zero imported records and leaves the record count unchanged.
Deliverable: The command, outcome, and any blocked check or reproducible failure.
```
