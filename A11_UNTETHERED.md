# A11 untethered boot work

Target: iPhone10,6 (GSM), iOS 14.3 (18C66)
Base: pwnerblu/surrealra1n v2.2.3
Base commit: c2106bd7bf454e6995493379db502f5ca5239e42

## Goal and acceptance test

The goal is a genuine untethered boot after a full power-off: power on the iPhone X without connecting it to a computer and reach the installed iOS system.

A restore completing, a tethered boot, a semi-tethered boot, or a boot requiring USB/host-side commands does not satisfy this test.

## Verified v2.2.3 source map

The complete `surrealra1n.sh` at tag `2.2.3` was checked:

- Device identification maps iPhone10,3/iPhone10,6 to `iphone10b`; iPhone10,6 is GSM iPhone X, board `d221ap`, board short name `d22`.
- `pwn_device()` sends the script to iPhone10* over USB after gaster pwn/reset.
- `prepatch_ibssibec_fr()` decrypts and patches iBSS/iBEC for the iPhone X IPSW, including the NVRAM patch.
- `restore_with_blobs()` explicitly rejects iPhone10,3/iPhone10,6 with “iPhone X is not supported yet.”
- `just_boot()` for iPhone10* runs `dfu_helper_a11`, `pwn_device`, sends `iBSS.img4` using `irecovery -f`, and exits. This is tethered.
- `prepare_boot_files()` applies an additional iBSS patch, but that is not evidence of persistence after power loss.
- This tag does not contain functions named `local_boot_patch()` or `get_unlock_nvram_patch()`.

## Fugu14 research result

Fugu14 is a persistence research lead, not a ready-made A11 implementation. Its README explicitly says arm64 devices are unsupported and that the untether itself needs changes because the code was written specifically for arm64e. `PwnClosure.swift` also contains an instruction-A-key pointer-authentication descriptor. The possibility of adapting selected closure concepts through an existing A11 jailbreak remains a research hypothesis, not a working port.

The deeper source audit is in [research/FUGU14_A11_PORT.md](research/FUGU14_A11_PORT.md). It identifies three separate compatibility surfaces: the arm64e kernel/PAC/PPL exploit, the DYLD closure and Objective-C payload, and the system-modifying persistence installer.

## Exact firmware and shared-cache analysis

The target firmware identity, exact digest, direct-from-IPSW extraction syntax, and read-only inspection plan are documented in [research/IOS143_DYLD_CACHE.md](research/IOS143_DYLD_CACHE.md). The extraction command must explicitly select iPhone10,6 and arm64; a version-only or wrong-device cache is not valid evidence.

The next analysis must validate closure and Objective-C assumptions against the exact runtime. A successful extraction is not itself a compatibility result.

## Engineering conclusions

1. Existing A11 boot remains host-assisted.
2. Existing restore-with-blobs is explicitly blocked for iPhone X.
3. A12/A13 Liter8 and donor-restore code is not an A11 implementation.
4. Fugu14's persistence architecture might be reusable only after an independent arm64 and iOS 14.3 audit; its kernel exploit is not a drop-in A11 privilege provider.
5. No system-writing installer should be attempted before a read-only compatibility probe and tested recovery route exist.

## Work items

- [x] Map the v2.2.3 iPhone X identification, pwn, restore-patch, boot-file, and just-boot paths.
- [x] Inspect Fugu14's documented arm64 portability note.
- [x] Audit the Fugu14 kernel-offset, closure-generation, and persistence-installer source paths.
- [x] Identify the exact iPhone10,6 / 18C66 IPSW and record its digest.
- [x] Verify the current ipsw CLI supports direct extraction from an IPSW with explicit device and architecture selection.
- [x] Document closure-format parser structures and their limits as evidence.
- [x] Confirm from Fugu14 README that its released untether is arm64e-specific; identify a PAC-key descriptor in the closure payload.
- [x] Mark dyld-852.2 as a comparative source snapshot, not a verified match for the iOS 14.3 target dyld binary.
- [ ] Obtain and inspect the exact iPhone10,6 / 18C66 dyld shared cache and system binaries.
- [ ] Verify DYLD closure format and Objective-C payload assumptions on arm64.
- [ ] Identify an A11 privilege provider independently of Fugu14's PAC/PPL exploit.
- [ ] Build a read-only compatibility report.
- [ ] Design an isolated A11 persistence backend and recovery path.
- [ ] Validate normal reboot and cold boot before claiming untethered support.

## Status

Research and architecture stage. No untethered implementation exists in this branch. The exact firmware identity is known, but its shared cache has not yet been analyzed. Do not use this branch to restore or boot a device.
