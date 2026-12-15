# LLVM API contracts

Use the local component's diagnostics and error interfaces. For revision-specific details in llvm-project, consult the checkout's Coding Standards and Programmer's Manual under `llvm/docs`. Check the declared API and its existing callers.

| Type | Contract to check |
| --- | --- |
| `llvm::StringRef` | Read-only view of bytes. The view does not own storage and does not guarantee a trailing null byte. Keep the backing owner alive through each use. |
| `llvm::ArrayRef<T>` | Read-only view of contiguous elements. Pass it for immediate use when backing storage stays alive. Prefer owned storage for retained results and members that need an independent lifetime. |
| `llvm::Twine` | Transient string construction. Pass it to a consumer that materializes or uses it within the call. Use `std::string` or other owned storage when text must survive that expression. |
| `llvm::Error` and `llvm::Expected<T>` | Handle or propagate errors. For an `Expected<T>` failure, extract the error with `takeError()` before returning or reporting it. Preserve context that helps diagnose the failure. |

Use assertions for internal invariants and return errors for invalid input or environmental failure. Preserve the library boundary and follow the subsystem's convention for where user-facing diagnostics are produced.

Source basis — LLVM Coding Standards and LLVM Programmer's Manual.
