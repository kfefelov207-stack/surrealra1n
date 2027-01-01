# A11 untethered boot work

Target: iPhone10,6 (GSM), iOS 14.3 (18C66)
Base: pwnerblu/surrealra1n v2.2.3
Base commit: c2106bd7bf454e6995493379db502f5ca5239e42

## Scope

This branch is an experimental A11-specific research and implementation branch. The goal is a genuine untethered boot after a full power-off, without a computer or a USB-assisted boot step.

A successful restore, a tethered boot, a semi-tethered boot, and a boot that requires a computer are not equivalent to this goal.

## Initial findings

- The v2.2.3 source has an A11/iPhone X boot path that uses the existing DFU/pwn and recovery tooling.
- The existing A12/A13 untethered implementation in tnix100's project is platform-specific. Its Liter8/APNonce/restore flow must not be copied into an A11 path by renaming functions.
- The presence of A11 helpers such as `dfu_helper_a11` or `pwn_device` does not itself provide persistence across a cold boot.
- Existing restore and boot patches must be analyzed individually; no patch is assumed to implement untethered execution.

## Engineering rules

1. Keep the upstream v2.2.3 behavior intact unless an A11-specific change is required.
2. Isolate A11 behavior behind explicit device-family checks.
3. Do not report untethered support until a full power-off → power-on test succeeds without a host computer.
4. Keep recovery instructions and a known-good restore path documented.
5. Do not reuse A12/A13-specific exploit, nonce, or boot-chain assumptions without proving they apply to A11.

## Work items

- [ ] Map the exact v2.2.3 A11 restore and boot call graph.
- [ ] Identify the boot-chain persistence mechanism required for A11 on iOS 14.3.
- [ ] Verify whether the target build and device have the required signed/available components and exploit primitives.
- [ ] Implement the smallest isolated A11 prototype.
- [ ] Add checks that reject unsupported product types/builds rather than silently proceeding.
- [ ] Test restore, normal reboot, and cold boot separately.
- [ ] Document known failure modes and recovery.

## Status

Research scaffold only. This branch does not yet implement untethered boot and must not be treated as a working downgrade or boot tool.
