---
name: cpp-ownership
description: Design or review C++ code that changes resource ownership, borrows a view, stores a callback, or keeps an iterator or reference across mutation.
---

# C++ ownership and lifetime

Trace each resource from acquisition to release. Use values or RAII handles for ownership and use borrows where the owner outlives every use. Return or capture an owning value when the result needs an independent lifetime.

Read [Ownership and invalidation cases](references/lifetimes.md) for smart pointers, views, iterators, or delayed callbacks. Check teardown and failure paths. Run the project's sanitizer-enabled tests when available, and identify the invalidating operation and later use in any review finding.
