# A11 untethered boot work

Target: iPhone10,6 (GSM), iOS 14.3 (18C66)
Base: pwnerblu/surrealra1n v2.2.3
Base commit: c2106bd7bf454e6995493379db502f5ca5239e42

## Goal and acceptance test

The goal is a genuine untethered boot after a full power-off: power on the iPhone X without connecting it to a computer and reach the installed iOS system.

A restore completing, a tethered boot, a semi-tethered boot, or a boot requiring USB/host-side commands does not satisfy this test.

## Verified v2.2.3 source map

The following points were checked against the complete `surrealra1n.sh` at tag `2.2.3`:

- Device identification: lines 1418-1419 map iPhone10,3/iPhone10,6 to `iphone10b`; lines 1483-1487 identify iPhone10,6 as GSM iPhone X, board `d221ap`, board short name `d22`.
- A11 DFU/pwn: `pwn_device()` is at lines 1739-1783. For iPhone10,3/iPhone10,6 it sends the script to the device with `irecovery -f surrealra1n.sh` after gaster pwn/reset.
- iOS 14.3 iBSS/iBEC restore patching: `prepatch_ibssibec_fr()` is at lines 2102-2161. The iPhone X IPSW URL is selected at lines 2114-2115. The code decrypts iBSS/iBEC, patches them with iBoot64Patcher, applies the `-n` NVRAM patch, and repackages IMG4.
- Important restore limitation: `restore_with_blobs()` explicitly rejects iPhone10,3/iPhone10,6 at lines 2192-2195 with “iPhone X is not supported yet.” This path cannot be treated as an available iPhone X restore implementation.
- Existing tethered boot: `just_boot()` is at lines 3367-3425. For iPhone10* it runs `dfu_helper_a11`, `pwn_device`, then sends `iBSS.img4` using `irecovery -f` and exits at lines 3402-3405. That is explicitly host-assisted and is not untethered.
- Boot-file generation: `prepare_boot_files()` is at lines 3427-3514. For iPhone10* it applies an additional iBSS patch with `iBoot64Patcher ... -l -b "-v"` at lines 3473-3475. This is not evidence of persistence after power loss.
- The script contains no function named `local_boot_patch()` or `get_unlock_nvram_patch()` in this tag.

## Engineering conclusions

1. The current A11 boot path is tethered: it relies on a computer to enter DFU/pwn and transmit iBSS over USB.
2. The current boot-file pipeline only prepares artifacts for that host-assisted path. The extra `-l` iBSS patch is not evidence of persistence after power loss.
3. The restore-with-blobs route is explicitly blocked for iPhone X in this version. Do not use it as the foundation for the target device without implementing and validating a separate restore path.
4. A12/A13 Liter8 and donor-restore code is not an A11 implementation and must not be transplanted by renaming functions.
5. Fugu14 provides a concrete persistence research lead: its README says the untether may theoretically be portable to arm64, but its released code is arm64e-specific. The exact A11 porting blockers are documented in [research/FUGU14_A11_PORT.md](research/FUGU14_A11_PORT.md). This is a hypothesis to investigate, not proof of compatibility.

## Work items

- [x] Map the v2.2.3 iPhone X identification, pwn, restore-patch, boot-file, and just-boot paths.
- [x] Identify and inspect a published iOS 14 persistence implementation with an explicit arm64 portability note (Fugu14).
- [ ] Determine whether Fugu14's DYLD-closure persistence mechanism can be separated from its arm64e-specific exploit chain on A11.
- [ ] Identify A11-compatible primitives and validate all iPhone10,6 / 18C66 offsets.
- [ ] Build a non-destructive A11 compatibility probe.
- [ ] Design an A11-specific implementation isolated from A12/A13 code.
- [ ] Add fail-closed checks for unsupported devices/builds.
- [ ] Validate with separate restore, normal reboot, and cold-boot tests.
- [ ] Document recovery and failure modes.

## Status

Research scaffold. No untethered implementation exists in this branch yet. Do not use this branch to restore or boot a device until an implementation and recovery procedure have been tested.
