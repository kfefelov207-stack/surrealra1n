# Fugu14 persistence port assessment: A11 / iPhone10,6

Target under investigation: iPhone10,6 (A11, arm64), iOS 14.3 (18C66).

Reference project: Linus Henze's Fugu14 (MIT), archived upstream:
https://github.com/LinusHenze/Fugu14

## Confirmed upstream facts

The Fugu14 README explicitly says:
- The released implementation targets arm64e devices (iPhone XS and newer) on iOS 14.3–14.5.1.
- arm64 devices are not supported by the released implementation.
- The author considered the untether theoretically portable to arm64, potentially by installing it through checkra1n, but says code changes are required.
- The code was written specifically for arm64e; the README does not claim that an A11 port exists.

Relevant source inspection:
- `arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift`: has iOS 14.3/14.4 shared-cache offsets, but its existence does not establish A11 compatibility.
- `arm/shared/KernelExploit/Sources/KernelExploit/offsets.swift`: `Device.current()` maps iPhone11,* and selected iPads to XS/11/12 profiles. iPhone10,6 falls through to `.Unknown`. The kernel exploit also contains PAC/PPL-oriented gadget and kernel-offset discovery.
- `arm/shared/KernelExploit/Sources/KernelExploit/MemoryAccess.swift`: obtains kernel memory access through the Fugu14 DriverKit/UC path and then performs kernel image/offset discovery. This is not a drop-in checkm8 A11 primitive.
- `arm/iOS/jailbreakd/Sources/jailbreakd/untether/installUntether.swift`: installs persistent DYLD closure files and helper binaries, including analyticsd and ReportCrash-based stages. This is the persistence installer, not a generic bootloader patch.
- `arm/iOS/jailbreakd/Sources/jailbreakd/untether/closures.swift`: constructs the KeybagClosure and PSClosure stages used by that persistence route.

## What this means for surrealra1n

The plausible research direction is to investigate whether Fugu14's *persistence/closure mechanism* can be separated from its arm64e-only exploit chain and paired with an A11-capable bootstrap supplied by the existing checkm8/pwn flow.

This is only a research hypothesis. It is not yet demonstrated that the Fugu14 closure technique works on A11, that its kernel stage can be replaced safely, or that its offsets and launch chain match iOS 14.3 on iPhone10,6.

Do not copy the Fugu14 project wholesale, and do not transplant its kernel exploit or offsets into surrealra1n under an A11 label.

## Required porting work

1. Trace the exact DYLD closure execution path and identify which operations are architecture-independent versus arm64e/PAC-specific.
2. Identify the minimum kernel primitives the persistence stage needs, and map each to an A11-capable primitive (or prove that it does not need one).
3. Audit every hard-coded shared-cache, kernel, and structure offset against the exact iPhone10,6 / 18C66 images.
4. Build a non-destructive compatibility probe first. It must report unsupported conditions and must not write to the system volume.
5. Only after the probe is validated, implement an isolated A11 backend behind an explicit device/build allowlist.
6. Keep a recovery route and a clear disable mechanism before any persistence installation is attempted.

## Safety / status

No Fugu14 code has been copied into this repository. No device has been modified. No persistence installer is implemented here.

Status: architecture and persistence-path research only. A11 untethered support remains unimplemented and unverified.
