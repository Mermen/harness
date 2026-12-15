# Build and regression tests for llvm-project

## Use the right build

- Find the configured CMake build directory and enabled LLVM projects and targets. Build the affected tool or library before running tests so the lit configuration and binaries come from the same build.
- Use the checkout's own test configuration and nearby tests to choose the invocation. A typical focused run uses `<build>/bin/llvm-lit -v <test-path>`. Use unit tests for isolated library logic and component-specific check targets for broader coverage where justified.
- In downstream code, use the downstream runner and verify against the supported LLVM version. Record the command and any missing component or target.

## Keep test intent visible

- Reduce the input to the behavior under test. Follow nearby `RUN:` lines and use the registered substitutions for tools and temporary files.
- Use `CHECK-LABEL` to divide independent scopes and named captures for values that can be renumbered. Use adjacency and negative checks only where adjacency or absence is part of the behavior.
- If a test already uses generated checks, follow its update-script convention with the intended binaries. Inspect and explain the check diff after regeneration.

Source basis — LLVM Testing Infrastructure Guide, lit command guide, and FileCheck command guide.
