# Python implementation checks

## Defaults and resources

- Initialize mutable defaults per call with a sentinel or use a dataclass field factory. Test the sentinel with identity so explicit empty inputs retain their meaning. If `None` is a valid supplied value distinct from omission, use a separate sentinel.
- Use `with` or `async with` where a resource already supports a context manager. For manual ownership, put cleanup in `finally` so it also runs on exceptions. Preserve async cancellation and avoid broad recovery around awaits.
- Keep I/O and CLI side effects in the project's established entry point. Reuse its fixtures and dependency injection instead of introducing a new testing convention.

## Errors and regression tests

- Catch the expected exception around the operation that may raise it. When translating to an application exception, preserve the cause with `raise NewError(...) from exc` when it is useful for diagnosis.
- Test the original trigger and the expected observable result. A test of error translation should exercise the failed operation and assert the resulting exception or public error response.
- Use existing helpers for temporary files, fixed time, and controlled external calls when those dependencies affect reproducibility. Run the focused suite with the project's normal runner and environment.

Source basis — PEP 8, Google Python Style Guide, CPython Developer's Guide, and Django's unit-testing guide.
