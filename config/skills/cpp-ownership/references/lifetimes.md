# Ownership and invalidation cases

| Case | What to check |
| --- | --- |
| Resource acquired before a possible early return or exception | Give the resource to an owning object immediately. Use the existing RAII type or a deleter that matches the acquisition API. |
| Unique ownership moves to a caller or callee | Represent the transfer with an owning value or a `std::unique_ptr`. A pointer or reference works for borrowing when the surrounding API guarantees the lifetime. |
| Multiple parts of the program extend lifetime | Use shared ownership only where each owner needs to keep the object alive. Check for cycles and choose a weak reference for non-owning links when appropriate. |
| View, iterator, or reference survives a call | Identify the backing object and every operation before the later read. Destruction, reallocation, and erasure can invalidate borrows. Consult the specific type's guarantees before assuming a move preserves them. |
| Callback runs later or on another thread | Check captures, cancellation, and destruction order. Capture an owning value when it must survive independently. Synchronize shared mutable state separately from lifetime. |

A `std::string_view` constructed from a temporary `std::string` does not extend the string's lifetime. A function that computes text and returns it for later use can return an owning `std::string`. A view into caller-owned storage is appropriate only where the view's consumption fits that storage's lifetime.

Source basis — C++ Core Guidelines on resource management and Abseil Tip of the Week 180, Avoiding Dangling References.
