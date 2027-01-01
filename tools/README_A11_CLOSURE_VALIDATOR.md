# A11 closure descriptor validator

A conservative, read-only layout/policy checker for the experimental
arm64 closure work. It does not construct a closure, patch a shared cache,
modify a device, or install persistence.

## Run

From the repository root:

```sh
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 tools/a11_closure_validator.py examples/a11-closure-descriptors.json
```

Exit status is 0 for a layout accepted by the prototype policy and 2 for
rejected input.

## Current policy

- `raw_data/none`: accepted after bounds and alignment checks.
- `closure_object_ref/bind`: accepted as a *serialization candidate* only;
  the tool emits an explicit warning because target-cache mapping and
  iOS 14.3 runtime acceptance have not been established.
- PAC/authenticated fixups, Objective-C class pointers, selectors, IMPs,
  code pointers, and internal invocation fields: rejected.
- Unknown fields/fixups, duplicate/overlapping writes, invalid sizes,
  out-of-bounds writes, and invalid alignment: rejected.

This is deliberately stricter than a general-purpose serializer. Passing
validation means only that the descriptor layout satisfies this prototype
policy. It is not proof of A11 runtime compatibility, a working jailbreak,
or an untethered boot.
