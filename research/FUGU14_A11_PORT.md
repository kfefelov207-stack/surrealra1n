# Fugu14 A11 port: deeper compatibility audit

Target: iPhone10,6 (A11 / arm64), iOS 14.3 (18C66).
Reference revision inspected: LinusHenze/Fugu14 master at 7cba721b6d62555dd0c0b47416ee103ee112576e (2021-11-03).

## Executive result

Fugu14 is a useful *persistence design reference*, but its released implementation is not an A11 untether and cannot be dropped into surrealra1n.

The README makes an important distinction:
- Fugu14's app-installing exploit does not work on arm64 devices.
- The author says the untether might theoretically be installed on arm64 (for example through checkra1n).
- The code was written specifically for arm64e and needs changes for arm64.

This does not prove that the persistence mechanism itself is portable. It only establishes that the author considered it theoretically possible.

## Source-level blockers

### 1. Kernel exploit / PAC / PPL chain is not a reusable A11 component

File: `arm/shared/KernelExploit/Sources/KernelExploit/offsets.swift`

Observed:
- `Device.current()` explicitly maps iPhone11,* and selected iPads to XS/11/12 profiles.
- iPhone10,6 reaches `.Unknown`.
- The offset discovery requires PAC-related gadgets (`pacdaGadget`, PAC instruction patterns), PPL dispatch and handler discovery, and kernel structures/functions used by the Fugu14 kernel exploit.
- This is a separate exploit chain, not a generic requirement of every possible DYLD closure persistence design.

Conclusion: do not port this kernel exploit file as-is. The A11 branch must not invoke this Fugu14 arm64e kernel exploit path. If an A11 bootstrap can supply the needed privileges through a separate route, the persistence layer would need a narrowly defined interface to those primitives.

### 2. ClosurePwn contains a second, independent compatibility surface

File: `arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift`

Observed:
- iOS 14.3 and 14.4 use hard-coded shared-cache offsets for `objc_invoke` and `selector`.
- The implementation creates a DYLD launch closure, rewrites Objective-C bind targets, and builds an invocation/ROP payload.
- It assumes particular shared-cache layout, Objective-C runtime behavior, gadget availability, and pointer representations.

Conclusion: the iOS-version offsets alone do not prove A11 compatibility. The closure generation and payload need a separate arm64 audit. A successful build would still not prove that dyld accepts or executes the generated closure on the target device.

### 3. Persistence installer modifies the system environment

File: `arm/iOS/jailbreakd/Sources/jailbreakd/untether/installUntether.swift`

Observed:
- It creates a persistent container and DYLD closure directory.
- It installs generated closure files and helper binaries.
- It changes system executable paths and account database files as part of the launch chain.
- The README warns that mistakes in the untether can bootloop the device and documents recovery boot-args (`no_untether`, `untether_force_restore`).

Conclusion: this installer is not suitable for experimentation on the target phone until the closure path and recovery route are independently validated. The first implementation milestone must not write to the system volume.

## Portability split to investigate

| Layer | Fugu14 status | A11 work |
|---|---|---|
| DYLD closure format and launch path | Used by persistence | Verify arm64 execution and exact iOS 14.3 dyld behavior |
| Closure payload / Objective-C ROP | Built around specific runtime and gadget assumptions | Audit for arm64, pointer-auth assumptions, and gadget availability |
| Kernel exploit + PAC/PPL bypass | arm64e-specific in this tree | Do not reuse; define a separate A11 privilege/bootstrap interface |
| Persistent installer | Writes launch files and alters system paths/accounts | Redesign only after non-destructive validation and recovery plan |

## Proposed architecture for surrealra1n

Keep the existing A11 checkm8/pwn and iBSS/irecovery code separate from a new persistence backend.

The persistence backend should eventually have a narrow contract:
- input: verified target identity/build and a supported privileged execution context;
- probe: inspect required dyld/shared-cache/runtime properties without changing system state;
- install: a later, separately gated operation that writes only after all checks pass;
- recovery: a documented disable/rollback route that is tested before enabling persistence.

No A12/A13 Liter8 or donor-restore code is part of this design.

## Next engineering gate

Before writing an installer:
1. Obtain the exact iOS 14.3 (18C66) dyld shared cache and relevant system binaries for iPhone10,6.
2. Check whether the Fugu14 closure format and Objective-C invocation payload assumptions hold on arm64.
3. Identify an A11 privilege provider independently of Fugu14's PAC/PPL exploit.
4. Implement a read-only compatibility report that exits unsupported if any required fact is unknown.
5. Test closure behavior in a disposable environment before any device-side persistence change.

## Status

This is source research, not a working port. No Fugu14 code has been copied, no boot-chain or system files have been patched by this commit, and no device has been modified.
