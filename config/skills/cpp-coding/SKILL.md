---
name: cpp-coding
description: Implement or review everyday C++ changes, including control flow, headers, error handling, and focused build and test checks.
---

# Write and review C++

Check the target's C++ standard and the surrounding code. Follow the project's formatter, naming, and error conventions. Keep headers self-contained and check callers before changing a public signature.

Use guard clauses when they make prerequisites clearer. Report invalid input through the existing error mechanism and reserve assertions for internal invariants. Build the affected target and run focused tests for the changed behavior.

Read [Headers, errors, containers, and checks](references/implementation.md) when changing a header, an error path, or a container, or when choosing verification scope.
