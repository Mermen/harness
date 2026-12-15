# LLVM IR and pass changes

## Check the transformation

- Check the local LLVM Language Reference for the exact operations, types, attributes, and flags involved. Consider dominance, PHI predecessor edges, and poison or undef behavior where the transformation changes definitions, use sites, or evaluation conditions.
- Keep flags and metadata only when their guarantees hold on the replacement. Check behavior at boundary inputs and add a negative case when the transform must decline to apply.
- Run the verifier on changed IR. With `opt -verify-each`, the pass pipeline verifies structural invariants after each pass. A verifier pass does not establish semantic equivalence. Use targeted regression tests for the intended behavior.

## Check the pass pipeline

- Match the pass level and pipeline syntax used by the checkout. Use the intended pipeline in tests, especially when nesting or pass placement affects behavior.
- Return the appropriate `PreservedAnalyses` for the actual mutation. If you keep an analysis valid by updating it, verify the update paths for each mutation. If the analysis may be stale, invalidate it.
- If an optimization should run in a standard pipeline, test that path in addition to invoking the pass directly when the surrounding suite distinguishes them.

Source basis — LLVM Language Reference, opt command guide, Writing an LLVM Pass, and New Pass Manager documentation.
