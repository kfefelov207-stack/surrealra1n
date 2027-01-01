# A11 closure payload: concrete PAC and fixup blockers

Target: iPhone10,6 (A11 / arm64), iOS 14.3 (18C66).
Pinned reference: LinusHenze/Fugu14 at 7cba721b6d62555dd0c0b47416ee103ee112576e.

This audit follows the actual closure-memory write path. It narrows the next porting task beyond the earlier high-level statement that Fugu14 is arm64e-oriented.

## Confirmed source-level dependencies

### 1. Fake Objective-C object construction injects authenticated pointers

In `arm/shared/ClosurePwn/Sources/ClosurePwn/DyldClosure/ClosureMemoryPool.swift`:

- `ClosureMemoryDescriptor` carries a `PACKey`.
- `ClosureMemoryDescriptor.class(offset:className:)` hardcodes `.DA(context: 0x6ae1, derived: true)` for Objective-C class references.
- `writeInto(closure:)` splits descriptors into PAC and non-PAC groups. Any PAC descriptor is required to be 8-byte aligned.
- For PAC descriptors, `pacDescToBindPatterns` serializes an `authBind` target with key/diversity/address-diversity metadata.
- The generated chained-fixup start record writes pointer format `1`, annotated in the source as `DYLD_CHAINED_PTR_ARM64E`.

Pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/DyldClosure/ClosureMemoryPool.swift

### 2. PwnClosure uses both class-authentication and IA-authentication descriptors

In `PwnClosure.swift`'s fake invocation construction:

- The `NSObject` class field is created with `.class(...)`, which routes to the DA-authenticated descriptor above.
- The `dlsym` function pointer is explicitly tagged with `.IA(context: 0, derived: false)`.

The relevant code is in the fake-object construction near lines 696–705 of the pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift#L696-L705

This means the PAC dependency is not isolated to Fugu14's kernel exploit. It is embedded in the closure payload's object and function-pointer representation.

### 3. The normal no-PAC serialization branch exists, but is not yet an A11 port

`ClosureMemoryPool.writeInto` does have a branch for zero PAC descriptors: it emits ordinary bind-fixup patterns and returns before constructing the authenticated chained-fixup metadata.

That is a useful seam for an architecture-specific backend, but it does not prove that the complete Fugu14 payload works on arm64. The current payload still asks for PAC descriptors through `.class(...)` and the explicit IA-tagged `dlsym` field. Other closure generation and Objective-C runtime assumptions also remain unvalidated.

## Engineering consequence

Do not try to make the existing payload "A11-compatible" by changing a single pointer-format constant.

The next implementation should separate three things that are currently coupled:

1. **Pointer representation:** plain arm64 pointers versus authenticated arm64e pointers.
2. **Closure fixup encoding:** ordinary bind fixups versus authenticated chained fixups.
3. **Payload object layout:** Objective-C fake objects and invocation structures must use the target ABI's actual pointer representation.

For an A11 backend, the first safe milestone is a read-only serializer/probe that:
- rejects any descriptor requesting a PAC key;
- emits no authenticated chained-fixup records;
- records every pointer field and its intended fixup kind;
- verifies alignment, bounds, and duplicate/overlapping writes;
- reports unsupported if any payload field still requires PAC.

Do not silently downgrade an authenticated pointer to an ordinary pointer. Each field must be justified against the arm64 runtime and exact iOS 14.3 shared cache.

## What this does not establish

- It does not establish that iOS 14.3 dyld accepts a proposed arm64 closure.
- It does not establish that the Objective-C invocation payload can be made to execute on A11.
- It does not establish a persistence trigger, a privilege provider, or a recovery path.
- It does not provide an installer and must not be used to modify the phone.

## Immediate next target

Audit the full fake-object and ROP payload construction for every pointer field, classify each as data pointer, selector, class reference, function pointer, or fixup metadata, and identify which ones can be represented with ordinary arm64 binds. Only then implement a separate arm64 serializer with tests; keep the existing arm64e path unchanged.


## Additional chained-fixup assumptions found in the serializer

A closer read of the same pinned `ClosureMemoryPool.swift` shows that the authenticated-fixup path also synthesizes a deliberately minimal chained-starts structure:

- `page_size` is hard-coded to `0x4000` (16 KiB).
- `pointer_format` is hard-coded to `1` (`DYLD_CHAINED_PTR_ARM64E`).
- `page_count` is hard-coded to one.
- `segment_offset` is set directly to the first pointer's `chainStart`; the source itself comments that this is technically wrong but works in its tested setup.
- The generated starts payload is allocated as 64 bytes, while the written segment-size field is `0x18`.

These are not generic properties of all launch closures. They are implementation assumptions in Fugu14's serializer and must be checked against the exact iOS 14.3 arm64 dyld consumer before any port attempts to emit equivalent metadata. In particular, changing only `pointer_format` would leave the page geometry, chain-start interpretation, and authenticated target representation unresolved.

Pinned source:
https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/DyldClosure/ClosureMemoryPool.swift
