---
name: llvm-development
description: Work on llvm-project or code that uses LLVM APIs. Apply the checkout's conventions, check LLVM IR and pass contracts, and select focused build and lit tests.
---

# Develop with LLVM

Identify the LLVM revision and affected subsystem. Prefer the checkout's documentation and neighboring code for exact signatures, semantics, and build targets. For downstream code, use its configured LLVM version and test setup.

Read only the local material relevant to the task.

- [LLVM API contracts](references/api-contracts.md) for borrowed types, diagnostics, and error propagation.
- [IR and pass changes](references/ir-and-passes.md) for IR semantics, verifier checks, and analysis preservation.
- [Build and regression tests](references/testing.md) for selecting targets, running lit, and writing FileCheck checks.

Validate behavior with binaries from the relevant build. For an IR transformation, verify both structural validity and the behavior the patch is meant to preserve or change.
