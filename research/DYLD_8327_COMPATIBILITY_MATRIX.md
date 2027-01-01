# dyld-832.7.3 closure consumer cross-check

Target under investigation: iPhone10,6 / A11 / arm64 / iOS 14.3 build 18C66.

Status: source-level comparison only. The Apple source tag examined here is `dyld-832.7.3`, source commit `59e07dd5733e87ba60cb82ed8ef6f4dcff620290`. Its tag date is 2021-01-28, after the iOS 14.3 release date (2020-12-14). It is therefore a useful nearby reference, not proof of the exact dyld shipped in 18C66.

## Consumer paths checked

### Selector table

In `dyld3/Closure.cpp`, `LaunchClosure::selectorHashTable()`:
1. reads a 32-bit image count;
2. interprets the next `count` records as `Image::ObjCSelectorImage` (8 bytes each);
3. treats the remaining payload as `ObjCSelectorOpt`.

`ObjCSelectorOpt::getStringLocation()` decodes the target as `ObjCImageOffset`, selects the image by its 8-bit image index, and computes the selector VM offset as image section offset plus the 24-bit image offset.

This matches the reader's selector-table target interpretation. The reader adds explicit payload bounds, image-index, occupied-count, and table-array-size checks; the Apple consumer assumes the closure was already well-formed.

### Selector reference fixup chain

In `Image::forEachFixup()`, the consumer reads a chain-start VM offset, then consumes following `SelectorReferenceFixup` entries. Each entry supplies the selector index, shared-cache flag, and 7-bit next delta. A zero delta ends the chain; otherwise the next location is advanced by `4 * next`.

This confirms the reader's 24/7/1 split and 4-byte delta unit against this source snapshot. It does not prove that the exact 18C66 dyld uses the same implementation.

### Class and protocol tables

`LaunchClosure::classAndProtocolHashTables()` documents the payload layout:
- three 32-bit header fields: class-table relative offset, protocol-table relative offset, image count;
- `ObjCClassImage[imageCount]`;
- class hash table;
- optional padding and protocol hash table.

Both table offsets are relative to the beginning of the classTable payload. The current reader uses that base and validates that tables remain within the payload and do not overlap the header/image list or one another.

### Class target and duplicate target bitfields

The header defines `ObjCClassImageOffset` as a 32-bit union:
- ordinary class target: 8-bit image index, 23-bit class-data offset, top bit clear;
- duplicate class target: 8-bit duplicate count, 23-bit duplicate-array index, top bit set.

`ObjCDuplicateClass` is a different 32-bit union:
- bits 0..19: shared-cache class-opt index;
- bits 20..31: duplicate index within that class-opt entry.

This confirms the parser must not treat a duplicate-class-table target as a pointer or as an ordinary image/class offset.

## Fugu14 offset cross-check

The pinned Fugu14 `PwnClosureOffsets.forCurrentVersion()` selects:
- iOS 14.3 and 14.4: `objc_invoke = 0x6C38C`, `selector = 0x127C90`.

These are version-family constants in Fugu14 source. They have not been independently checked against the iPhone10,6 18C66 shared cache. Do not copy them into an A11 backend as verified target offsets.

## What this establishes

- The existing selector chain bit split and 4-byte delta interpretation match the 832.7.3 source.
- The existing class/protocol table base-relative offsets match the 832.7.3 source.
- The ordinary/duplicate class target layouts and duplicate-table index pair match the 832.7.3 source.
- The reader's structural bounds checks are stricter than the consumer's assumptions in the examined source.

## What remains unproven

- Whether iPhone10,6 build 18C66 shipped this exact dyld source revision or a nearby earlier revision.
- Whether its runtime consumer code is byte-for-byte or semantically identical in the relevant paths.
- Whether Fugu14's Objective-C invocation payload, fixed object constants, and chained-fixup assumptions are valid on A11.
- Whether any proposed closure can persist and execute across a cold boot.

## Exact next proof step

Obtain the exact iPhone10,6 / 18C66 IPSW, verify SHA-256:

`b2abd55946a527d00b60877389e3725960bd4ecf9cbd88981d5f54099dbf527d`

Then extract `/usr/lib/dyld` and the matching arm64 shared cache. Record the dyld version string, Mach-O UUID, architecture, and cache UUID. Only then select the closest Apple source revision and compare the target consumer paths. The IPSW/cache has not been downloaded or inspected in this repository session.

## Pinned references

- Apple dyld tag: https://github.com/apple-oss-distributions/dyld/tree/dyld-832.7.3
- Closure consumer: https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.cpp
- Closure definitions: https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.h
- Fugu14 offsets: https://github.com/LinusHenze/Fugu14/blob/7cba721b6d62555dd0c0b47416ee103ee112576e/arm/shared/ClosurePwn/Sources/ClosurePwn/PwnClosure.swift
- Exact firmware identity: https://ipsw.me/download/iPhone10%2C6/18C66/
