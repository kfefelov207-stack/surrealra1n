# A11 closure payload pointer-field classification

Target under investigation: iPhone10,6 / A11 / arm64 / iOS 14.3 (18C66).
Reference source is pinned to Fugu14 commit 7cba721b6d62555dd0c0b47416ee103ee112576e.

This document classifies pointer fields in the actual Fugu14 fake-object and invocation construction paths. It is a source audit, not a claim that the resulting payload is valid on iOS 14.3 arm64.

## Classification

| Field / construction site | Current Fugu14 encoding | Meaning inferred from source | A11 port status |
|---|---|---|---|
| FakeInvocation offset 0 | PAC DA via `.class()` | Objective-C class reference (NSInvocation / NSBlockInvocation) | ABI-sensitive; must verify class-pointer representation on target runtime |
| FakeInvocation offsets 8, 16, 24 | ordinary bind | argument storage, return storage, method signature object references | Candidate ordinary pointer fields; target runtime validation required |
| FakeInvocation offsets 32–64 | zero-filled ordinary values | container, replacement slot, signedTarget, signedSelector, magic | Semantics are exploit-specific; do not infer that zero initialization makes them safe |
| Fake argument storage | ordinary bind for most arguments | argument values, including object/selector/function-like values depending on call site | Mixed semantic types; caller-aware classification required |
| Fake argument storage, index 2 when argument 1 is selector `invokeUsingIMP:` | PAC IA | IMP/function pointer passed to invocation path | Explicit authenticated function-pointer dependency |
| Fake NSArray offset 0 | PAC DA via `.class()` | Objective-C class reference `__NSArrayI` | ABI-sensitive |
| Fake NSMethodSignature offset 0 | PAC DA via `.class()` | Objective-C class reference | ABI-sensitive |
| Fake NSString offset 0 | PAC DA via `.class()` | Objective-C class reference `__NSCFString` | ABI-sensitive |
| Fake NSString offset 8 | ordinary bind to constants 0x10000078c / 0x100000788 | Runtime-specific object metadata / pointer-like value | Unknown; must resolve against exact target runtime |
| ROPInvocation offset 0 | PAC DA via `.class()` | Objective-C class reference `NSBlockInvocation` | ABI-sensitive |
| ROPInvocation selected slot | ordinary `ResolvedSymbolTarget` bind | ROP target placed into invocation object's internal layout | Do not assume ordinary pointer is accepted by A11 Objective-C runtime |
| Closure object-to-object references | ordinary bind | references to allocations inside synthetic closure image | Candidate ordinary data pointers |
| Selector references | ordinary bind / shared-cache target | Objective-C selector references | Candidate ordinary pointer representation; selector ABI and cache mapping still need validation |
| MainEntry and GOT replacement targets | ordinary closure targets | code/data targets redirected by exploit | Control-flow-sensitive; ordinary encoding does not establish runtime acceptability |

## Source evidence

### FakeInvocation and argument storage

Pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/FakeObjects.swift

- `FakeInvocation.toMemoryObject` constructs the class field with `.class(offset: 0, className: cls)`.
- Its argument storage, return storage, and signature references are ordinary descriptors.
- `getArgumentStorage` normally emits ordinary descriptors. It conditionally emits an IA-authenticated descriptor only when argument 1 is selector `invokeUsingIMP:` and argument 2 is then treated as the IMP.
- `FakeArray`, `FakeMethodSignature`, and `FakeNSString` also create class fields through `.class()`.

The conditional IMP case is important: argument storage is not safely classifiable by array position alone. The meaning depends on the invocation selector and call path.

### ROP invocation

Pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift#L712-L749

- ROPInvocation uses a PAC-authenticated class descriptor.
- The selected ROP slot is populated with `ropTarget` as an ordinary `ResolvedSymbolTarget`.
- The target is written into an internal NSBlockInvocation-shaped object. The source comments identify nearby fields as `signedTarget` and `signedSelector`, so this must not be interpreted as proof that an unsigned pointer is accepted by the A11 runtime. The exploit's object-layout assumptions need separate verification.

### Serializer behavior

Pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/DyldClosure/ClosureMemoryPool.swift

- The no-PAC path emits ordinary bind fixup patterns and returns.
- If any PAC descriptor exists, the serializer builds authenticated chained fixups and sets pointer format to `DYLD_CHAINED_PTR_ARM64E`.
- The class helper hardcodes DA authentication with diversity 0x6ae1 and address diversity enabled.
- The implementation therefore couples fake-object construction to the arm64e authenticated-fixup path.

## Porting rules derived from this audit

1. Preserve semantic field types in the port. A generic `ResolvedSymbolTarget` is insufficient to decide whether a field is an object pointer, selector, IMP, code target, integer, or serialized metadata.
2. Keep the existing arm64e behavior untouched. Add a separate arm64 backend rather than changing the meaning of the existing PAC descriptors.
3. In the first arm64 backend, reject PAC-required fields explicitly. Do not silently drop PAC metadata.
4. Treat Objective-C class references and invocation internal fields as unresolved until checked against the exact iOS 14.3 target runtime.
5. Ordinary binds are candidates only for fields whose runtime contract is established; they are not automatically safe merely because the serializer can encode them.
6. Add validation for bounds, 8-byte alignment where required by the source layout, duplicate offsets, overlapping writes, and unresolved field semantics before emitting any closure.
7. Do not generate or install a persistence closure from this audit. No device-side changes are authorized by these findings.

## Next implementation milestone

Build a standalone, read-only descriptor validator with explicit field kinds and an arm64 policy that fails closed on:
- PAC-authenticated descriptors;
- IMP/function pointers without an established arm64 representation;
- Objective-C class pointers whose target representation has not been validated;
- unknown invocation-internal fields;
- duplicate or overlapping writes.

Only after the validator can classify the complete generated payload should a separate arm64 serializer be implemented and tested against exact iOS 14.3 closure data.


## Additional fixed runtime values in fake Objective-C objects

The pinned `FakeObjects.swift` source exposes two more target-runtime assumptions:

- `FakeNSString` writes an ordinary `.absolute(address:)` target at object offset 8. The value is `0x100000078c` when the UTF-8 payload is shorter than `0x100` bytes, and `0x1000000788` otherwise.
- These values are literal process addresses in the source; they are not looked up by symbol name or represented as a shared-cache-relative target. Their meaning and validity on iPhone10,6 / iOS 14.3 have not been established.
- `FakeMethodSignature` also embeds fixed metadata constants, including `0xe000000000 + argCount` for the argument-count/frame-size word and `0x515100000000` in frame descriptors. They should be treated as opaque Objective-C runtime metadata, not casually reclassified as pointers.

Consequently, a future A11 implementation must not merely replace PAC class references with ordinary binds. It must also resolve or redesign these fixed object-layout values against the target runtime. Until then, `FakeNSString` and the fabricated method-signature objects remain unsupported payload components.

Pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/FakeObjects.swift


## Invocation call-site and ROP-slot audit

A second pass through the pinned `PwnClosure.swift` and `FakeObjects.swift` call sites narrows the invocation assumptions further.

### Conditional IMP signing is exercised by a real call path

`PwnClosure.exportJSInfos()` builds two invocation objects:
- the first uses selector `invoke`;
- the second uses selector `invokeUsingIMP:` and is created with `realNSInvocation: true`.

The second invocation's argument array places the IMP-like target at index 2. `FakeInvocation.getArgumentStorage()` detects the selector at index 1 and marks index 2 with PAC IA (`context: 0, derived: false`). This confirms that the conditional PAC branch is not dead helper logic: the source contains a concrete call site that activates it.

The condition is value-based (the selector target equals the shared-cache selector offset), not merely based on `realNSInvocation`. A port must preserve this call-site semantic distinction and must not globally PAC-sign or globally de-PAC argument index 2.

### ROPInvocation slot arithmetic

`ROPInvocation.toMemoryObject()` accepts a `ropOffset` only when it is at least `0x20` and either below `0x30` or at least `0x48`. It converts the byte offset to a descriptor-array index with `ropOffset >> 3`, grows the synthetic object when the selected slot is beyond the initial nine 8-byte fields, and writes `ropTarget` into that slot as an ordinary `ResolvedSymbolTarget`.

This is a structural exploit primitive, not a generic Objective-C object layout. In particular:
- offsets `0x30` through `0x40` are explicitly excluded;
- the source does not attach PAC metadata to `ropTarget`;
- the accepted upper range is bounded only by the `UInt16` input type and subsequent allocation behavior, not by a target-runtime layout description.

Therefore an A11 port must not reuse the ROP slot policy as-is. It needs a target-specific, explicit slot map and a separately verified representation for the target placed there.

### Additional PAC-bearing object field in the call path

`exportJSInfos()` also creates an object whose field at offset `0x20` points to `dlsym` and is explicitly tagged PAC IA (`context: 0, derived: false`). This is separate from the conditional IMP argument and shows another authenticated function-pointer field in the same closure payload construction.

These findings strengthen the existing fail-closed policy: the A11 prototype must reject both the `invokeUsingIMP:` IMP argument and the `dlsym` field until their arm64 runtime representation is independently established. No PAC descriptor may be silently downgraded to an ordinary bind.

Pinned source locations:
- [`exportJSInfos()` / invocation call sites](https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift)
- [`FakeInvocation.getArgumentStorage()`](https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/FakeObjects.swift)
- [`ROPInvocation.toMemoryObject()`](https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift)
