# iPhone10,6 / iOS 14.3 shared-cache acquisition plan

Target: iPhone10,6 (GSM iPhone X, board d221ap), iOS 14.3 build 18C66.
Purpose: obtain exact system binaries for offline, read-only DYLD/Objective-C compatibility analysis.
This document is not an installation or restore guide.

## Exact firmware identity

The target firmware is:

- Product identifier: iPhone10,6
- Build: 18C66
- Version: 14.3
- IPSW filename: `iPhone10,3,iPhone10,6_14.3_18C66_Restore.ipsw`
- SHA-256: `b2abd55946a527d00b60877389e3725960bd4ecf9cbd88981d5f54099dbf527d`
- SHA-1: `c87cd9b31fd8adcd779cdcd7ac9eb15d33883cfc`

The IPSW is unsigned today. That only means it cannot be normally restored through Apple's standard restore flow; it does not prevent archival/static analysis of the firmware. Do not attempt a restore as part of this research.

Reference: https://ipsw.me/download/iPhone10%2C6/18C66/

## Acquisition and extraction route

The `blacktop/ipsw` project documents extracting a shared-cache image directly from an IPSW, and supports selecting the device when a firmware contains multiple device variants.

On a research workstation, the intended workflow is:

1. Acquire the exact IPSW above and verify its SHA-256 before extraction.
2. Use a current `ipsw` release to inspect the archive and extract its DYLD shared cache.
3. Select the iPhone10,6 / arm64 cache explicitly; do not accidentally analyze the arm64e cache from a different device variant.
4. Extract only the required images for initial analysis, rather than dumping the entire cache.

The current documented command family is:

```sh
ipsw download ipsw --version 14.3 --device iPhone10,6
ipsw dyld extract <exact-18C66-ipsw> libobjc.A.dylib --device iPhone10,6 --arch arm64
```

If the downloader resolves a different build, stop and use the exact IPSW filename/build and verify its digest. Do not accept a version-only match as proof of build identity.

Tool reference: https://blacktop.github.io/ipsw/docs/guides/dyld/

## Initial image inventory

The first pass should extract or inspect:

- `/usr/lib/libobjc.A.dylib`
- `/System/Library/Frameworks/Foundation.framework/Foundation`
- `/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation`
- `/usr/lib/libSystem.B.dylib`
- `/System/Library/Frameworks/Intents.framework/Intents`
- `/System/Library/PrivateFrameworks/FrontBoard.framework/FrontBoard`
- `/System/Library/PrivateFrameworks/ContactsFoundation.framework/ContactsFoundation`
- DYLD itself and the closure-related system components from the same firmware image

This list follows the dependency set and runtime lookups in Fugu14's `PwnClosure.swift`; it is a starting inventory, not proof that each image is required by the final A11 design.

## Read-only checks to perform

1. Confirm the shared-cache magic, architecture, UUID, platform, and format.
2. Confirm that the cache is the arm64 cache for iPhone10,6 and not an arm64e cache from an unrelated device.
3. Resolve the iOS 14.3 shared-cache offsets used by Fugu14 for `objc_invoke` and `selector`; verify whether they point to the intended instructions/data in this exact cache.
4. Inspect the Objective-C method implementation and bind/fixup structures used by the closure generator.
5. Inventory pointer-authentication instructions, authenticated pointer formats, and arm64e-only assumptions in the payload path. Do not infer safety from the absence of PAC instructions in one extracted image.
6. Determine whether the closure file format and launch path are accepted by the iOS 14.3 arm64 dyld runtime.
7. Record every unknown as unsupported; do not turn missing evidence into a compatibility pass.

## Important limits

- A cache parse or successful image extraction does not prove a generated closure will execute.
- Matching iOS-version offsets do not prove architecture compatibility.
- The Fugu14 kernel exploit and PAC/PPL bypass remain separate from this closure investigation and are not an A11 privilege provider.
- No closure should be installed, no system path should be replaced, and no account database should be edited during this phase.
- The next deliverable should be a read-only compatibility report with evidence and explicit pass/fail/unknown results.

## Status

Acquisition procedure and exact firmware identity documented. The IPSW/cache has not yet been downloaded or analyzed in this repository session. No device has been modified.
