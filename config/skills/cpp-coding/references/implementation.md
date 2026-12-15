# C++ implementation checks

## Headers and interfaces

- Include the declarations used by the header directly. Check that the header compiles when included first so transitive includes cannot hide missing dependencies. Keep implementation-only headers in the source file where possible.
- Use a forward declaration when the interface works with an incomplete type and the surrounding code follows that pattern. A base class, by-value member, or inline operation may require a complete definition.
- Before changing a public signature, inspect callers, overload resolution, and any compatibility guarantees for that target. Keep the patch compatible with the project's configured language standard.

## Control flow and failures

- Validate inputs at the boundary that has enough context to report the problem. Keep the main path easy to follow by returning early on failures when it reduces nesting.
- Use the component's normal exceptions, result type, or error code for recoverable problems. Assert internal invariants. Put required operations before the assertion so a release build still executes them.

## Data structures and verification

- Choose containers using ordering requirements, expected sizes, lookup cost, and iterator or reference invalidation. Before specializing a hot path, establish why the existing container misses the requirement.
- Build the changed target using the project's configured toolchain. Exercise a normal case and the relevant failure or boundary behavior. In review, cite the affected caller and the condition that exposes the issue.

Source basis — LLVM Coding Standards and LLVM Programmer's Manual.
