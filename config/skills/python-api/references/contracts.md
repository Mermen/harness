# Python interface contracts

## Compatibility

- Review positional and keyword callers before changing argument order, names, or defaults. Confirm whether callers distinguish omitted values from `None` or an empty value.
- Check return shapes, exceptions callers catch, mutation, and whether callers await the result. A superficially compatible signature can still break these behaviors.

## Type annotations

- Use the narrowest input requirement the implementation needs. `Iterable[T]` allows a one-pass iterator. Use a stronger interface when the implementation requires indexing, length, or repeated traversal. If you materialize an iterator, consider the cost and its support for finite inputs.
- Represent possible absence explicitly. Match the repository's syntax and minimum Python version. An annotation describes the contract and does not by itself validate data crossing a runtime boundary.

## Docstrings and checks

- Document caller-visible details such as units, mutation, ordering, meaningful exceptions, and the distinction between an absent and empty result. Leave details already clear from the signature to the signature.
- Use the existing type checker and targeted caller tests. Verify the supported old call as well as the new use case before claiming compatibility.

Source basis — PEP 8, PEP 257, Google Python Style Guide, and Django's coding style guide.
