---
name: python-coding
description: Implement or review everyday Python changes, including resource cleanup, defaults, exceptions, and focused regression tests.
---

# Write and review Python

Check the supported Python versions and the repository's formatter, linter, and test configuration. Follow nearby conventions and use PEP 8 where the project leaves a choice open.

Keep resource lifetimes explicit and keep exception handling narrow. Use project fixtures and check behavior at the boundary where the caller observes it.

Read [Defaults, cleanup, errors, and regression tests](references/implementation.md) when changing state, I/O, exception behavior, or test setup.
