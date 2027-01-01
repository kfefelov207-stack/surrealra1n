# iOS 14.3 dyld-852.2 launch-closure audit

Target under investigation: iPhone10,6 (iPhone X GSM), iOS 14.3 build 18C66.

Status: source-level audit only. No target IPSW, dyld shared cache, or device runtime has been inspected in this step. This document does not establish that a crafted closure will be accepted or executed on the target.

## Why dyld-852.2

Apple's open-source dyld tag `dyld-852.2` is being used as a versioned reference for closure-format research, not as a verified match for the dyld binary shipped in iOS 14.3 build 18C66. The exact target dyld version must be read from the target firmware/runtime; until then, source-level behavior from this tag is comparative evidence only. The repository tag is preferable to current `main` because closure parsing and runtime behavior evolve.

Primary source:
- https://github.com/apple-oss-distributions/dyld/tree/dyld-852.2
- https://github.com/apple-oss-distributions/dyld/blob/dyld-852.2/dyld3/Closure.h
- https://github.com/apple-oss-distributions/dyld/blob/dyld-852.2/dyld3/Closure.cpp
- https://github.com/apple-oss-distributions/dyld/blob/dyld-852.2/dyld3/ClosureWriter.cpp
- https://github.com/apple-oss-distributions/dyld/blob/dyld-852.2/dyld3/ClosureBuilder.cpp

## Confirmed source facts

### Closure ABI

In `dyld3/Closure.h`, the source declares `kFormatVersion = 10` and a typed-bytes container format. Relevant record types include:
- `launchClosure` (1), `imageArray` (2), `image` (3)
- `bindFixups` (21), `chainedFixupsTargets` (27), `objcFixups` (30)
- closure-level `topImage` (36), `mainEntry` (40), and `startEntry` (41)

The `ResolvedSymbolTarget` representation is an 8-byte tagged union with four target kinds: rebase, shared-cache offset, image number plus offset, and absolute value. The image target allocates 22 bits to image number and 40 bits to offset; shared-cache and absolute forms use 62-bit payloads.

The format is therefore not merely an opaque blob: its top-level entry point and image/fixup records have explicit structure. Fugu14's writer/parser model is recognizably aligned with these source definitions.

### Writer behavior

`dyld3/ClosureWriter.cpp` writes typed records with 4-byte alignment, tracks each record's payload length, and finalizes the container read-only. This describes the normal in-memory writer implementation; it does not mean the kernel or dyld will accept an arbitrary externally written file.

### Objective-C fixups

`dyld3/Closure.cpp` parses Objective-C fixup payloads as a target, an objc-image-info VM offset, protocol and selector counts, followed by corresponding arrays and optional later fields. The parser explicitly handles older payloads ending after the selector-fixup array.

This matters because Fugu14 deliberately changes Objective-C-related closure metadata and disables the image's precomputed Objective-C flags before injecting its own bind patterns. That operation is coupled to the exact closure and Objective-C runtime behavior, not just to the top-level file format.

## Fugu14 mechanism cross-check

Source audited:
- https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift
- https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/iOS/jailbreakd/Sources/jailbreakd/untether/closures.swift
- https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/iOS/jailbreakd/Sources/jailbreakd/untether/installUntether.swift

The iOS offset table in `PwnClosureOffsets.forCurrentVersion()` selects:
- iOS 14.2: `objc_invoke = 0x6D818`, `selector = 0x127C30`
- iOS 14.3/14.4: `objc_invoke = 0x6C38C`, `selector = 0x127C90`
- iOS 14.5/14.6: `objc_invoke = 0x6E800`, `selector = 0x127D30`

The iOS 14.3 pair is therefore already version-specific in Fugu14. It must not be copied blindly into an A11 port: the exact iPhone10,6 shared cache must independently confirm the offsets and the code/data they reference.

Fugu14's closure construction:
1. Creates a launch closure for `/usr/lib/libMTLCapture.dylib` with a dependency set.
2. Adds a synthetic `/usr/lib/dyld` image as a memory pool.
3. Repoints `mainEntry` to the injected image at `objc_invoke`.
4. Alters bind/chained-fixup targets and Objective-C selector-related data.
5. Builds an NSInvocation-based ROP payload in the closure memory pool.

Its simple ROP gadget finder scans for an AArch64 instruction sequence equivalent to:
- load a register from an offset in x0,
- store x1 through that loaded register,
- return.

That is a concrete AArch64 instruction-level dependency. It is not, by itself, evidence that the full exploit works on an A11 device.

### Explicit arm64 limitation in Fugu14

The Fugu14 README is unambiguous: the released project should support arm64e devices (iPhone XS and newer), while arm64 devices are not supported. It says the app-installing exploit does not work on arm64 and that installing the untether on arm64 through another jailbreak is only theoretically possible; changes to the untether are required because the code was written specifically for arm64e.

There is also a concrete pointer-authentication dependency in `PwnClosure.swift`: `exportJSInfos()` creates a memory descriptor for `dlsym` with `pacKey: .IA(context: 0, derived: false)`. This is direct evidence that at least this payload path models an instruction-A-key authenticated pointer. It cannot simply be assumed to work unchanged on A11. We must trace the descriptor serializer and runtime consumer before deciding whether this field can be omitted or needs an arm64-specific representation.

Consequently, the previous wording about potentially reusable generic closure concepts must not be read as a claim that Fugu14's actual closure payload is already arm64-compatible. The README explicitly says it is not.

## What appears portable vs. what is not yet proven

Potentially reusable concepts:
- The generic typed-bytes closure model and entry-point record.
- Image-number/shared-cache/absolute target encoding.
- AArch64 instruction decoding for the simple ROP-gadget pattern, subject to runtime validation.

Not established for iPhone10,6:
- That iOS 14.3 on this device accepts the crafted closure at the same path and launch stage.
- That the relevant dyld cache exposes the same symbols, mappings, and selector data at the Fugu14 offsets.
- That the Objective-C invocation chain behaves identically on A11.
- That the closure's pointer/fixup semantics are safe without arm64e/PAC-specific behavior.
- That a persistent launch trigger can be installed and survive reboot without destabilizing the system.

The generic closure ABI being represented in 64-bit structures is not proof of A11 compatibility. The released Fugu14 payload is explicitly arm64e-specific, so any A11 reuse requires a deliberate port rather than a compile-time architecture toggle. Some underlying dyld data structures may still be shared, but that is a narrower research lead, not evidence that the exploit payload is portable.

## Critical installer distinction

Fugu14's `installUntether.swift` is not a harmless closure writer. It creates persistent directories and symlinks, writes payload binaries and trust caches, changes account database files, marks closure files immutable, and replaces system executables. Its slow and fast installation paths also use different launch mechanisms.

None of this installer is suitable for direct reuse on iPhone10,6. The A11 project must first establish a reliable recovery/disable path and validate the closure mechanism read-only. No installer or filesystem modification is authorized by this audit.

## Next evidence required

1. Obtain the exact iPhone10,6 18C66 IPSW and verify its SHA-256 against the pinned value in `IOS143_DYLD_CACHE.md`.
2. Extract the actual iPhone10,6 arm64 shared cache (not an arm64e cache from another device).
3. Verify the two Fugu14 offsets against the extracted cache and disassemble the referenced routines/data.
4. Identify the exact closure path and loader validation path used by iOS 14.3 on this target.
5. Compare A11 Objective-C runtime behavior and all relevant pointer/fixup encodings.
6. Only after those pass, design a minimal, reversible proof-of-concept. Persistence installation remains a separate later milestone.

## Current conclusion

The Apple dyld-852.2 source confirms that this source snapshot has a structured launch-closure model with an explicit main-entry target and typed fixup records. The Fugu14 README explicitly excludes arm64 and says its untether needs changes for arm64. The exact iOS 14.3 target dyld version and the target cache remain unverified. Nothing here proves that Fugu14's crafted closure payload, ROP chain, or installer can run on A11.

No device was modified. No IPSW or shared-cache binary was downloaded or inspected in this step. No untethered implementation exists yet.
