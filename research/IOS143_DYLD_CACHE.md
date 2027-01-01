# iPhone10,6 / iOS 14.3 shared-cache acquisition plan

Target: iPhone10,6 (GSM iPhone X, board d221ap), iOS 14.3 build 18C66.
Purpose: obtain exact system binaries for offline, read-only DYLD/Objective-C compatibility analysis.
This document is not an installation or restore guide.

## Exact firmware identity

- Product identifier: iPhone10,6
- Build: 18C66
- Version: 14.3
- IPSW filename: `iPhone10,3,iPhone10,6_14.3_18C66_Restore.ipsw`
- SHA-256: `b2abd55946a527d00b60877389e3725960bd4ecf9cbd88981d5f54099dbf527d`
- SHA-1: `c87cd9b31fd8adcd779cdcd7ac9eb15d33883cfc`

Reference: https://ipsw.me/download/iPhone10%2C6/18C66/

The IPSW is unsigned today. This blocks an ordinary signed restore, not archival/static analysis. Do not attempt a restore as part of this research.

## Correct acquisition and extraction route

The current `blacktop/ipsw` CLI supports extracting a dylib directly from an IPSW or URL; a separate manual cache-extraction step is not required for this first pass. Its command source defines:

```text
ipsw dyld extract <DSC|IPSW|URL> <DYLIB>
```

and explicitly supports `--device` and `--arch` for firmware inputs.

After downloading the exact IPSW and verifying its SHA-256, use commands in this form:

```sh
ipsw info iPhone10,3,iPhone10,6_14.3_18C66_Restore.ipsw
ipsw dyld extract iPhone10,3,iPhone10,6_14.3_18C66_Restore.ipsw /usr/lib/libobjc.A.dylib --device iPhone10,6 --arch arm64 --objc
ipsw dyld extract iPhone10,3,iPhone10,6_14.3_18C66_Restore.ipsw /System/Library/Frameworks/Foundation.framework/Foundation --device iPhone10,6 --arch arm64
```

Repeat for the remaining images below. Check `ipsw dyld extract --help` for the installed release's exact option spelling. If the tool cannot resolve the requested device/architecture pair, stop rather than silently selecting another cache.

Tool source: https://github.com/blacktop/ipsw/blob/master/cmd/ipsw/cmd/dyld/dyld_extract.go
Tool overview: https://github.com/blacktop/ipsw

## Initial image inventory

Extract or inspect from the same exact firmware/cache:

- `/usr/lib/libobjc.A.dylib`
- `/System/Library/Frameworks/Foundation.framework/Foundation`
- `/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation`
- `/usr/lib/libSystem.B.dylib`
- `/System/Library/Frameworks/Intents.framework/Intents`
- `/System/Library/PrivateFrameworks/FrontBoard.framework/FrontBoard`
- `/System/Library/PrivateFrameworks/ContactsFoundation.framework/ContactsFoundation`
- DYLD itself and closure-related system components from the same firmware image

This list follows the dependency set and runtime lookups in Fugu14's `PwnClosure.swift`; it is a starting inventory, not proof every image is needed by an eventual A11 design.

## Read-only checks

1. Confirm the shared-cache magic, architecture, UUID, platform, and format.
2. Confirm the cache is the arm64 cache selected for iPhone10,6, not an arm64e cache from another device.
3. Resolve the iOS 14.3 offsets used by Fugu14 for `objc_invoke` and `selector`; verify that they point to the intended code/data in this exact cache.
4. Inspect the Objective-C method implementation and bind/fixup structures used by the closure generator.
5. Inventory pointer-authentication instructions, authenticated pointer formats, and arm64e-only assumptions in the payload path. Absence of PAC instructions in one extracted image is not a compatibility proof.
6. Determine whether the closure file format and launch path are accepted by the iOS 14.3 arm64 dyld runtime.
7. Record every unknown as unsupported; do not turn missing evidence into a compatibility pass.

## Closure format: what source inspection establishes

The independent `blacktop/ipsw` DYLD package has a parser/model for launch closures, image records, typed closure attributes, bind fixups, chained fixup targets, Objective-C fixups, and related structures. This confirms that closure files are structured binary objects that can be inspected offline.

It does **not** establish that a closure emitted by Fugu14 is accepted by the exact iOS 14.3 arm64 dyld, nor that its Objective-C/ROP payload executes correctly on A11. Parser support is not runtime compatibility.

Relevant parser source: https://github.com/blacktop/ipsw/blob/master/pkg/dyld/closure.go

## Important limits

- A successful IPSW extraction or cache parse does not prove a generated closure will execute.
- Matching iOS-version offsets do not prove architecture compatibility.
- The Fugu14 kernel exploit and PAC/PPL bypass remain separate from this closure investigation and are not an A11 privilege provider.
- No closure should be installed, no system path should be replaced, and no account database should be edited during this phase.
- The next deliverable should be a read-only compatibility report with evidence and explicit pass/fail/unknown results.

## Status

The exact firmware identity and correct direct-from-IPSW extraction syntax are documented. The IPSW/cache has not yet been downloaded or analyzed in this repository session. No device has been modified.
