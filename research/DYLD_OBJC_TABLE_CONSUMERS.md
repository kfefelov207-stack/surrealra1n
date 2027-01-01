# Objective-C closure tables: consumer-side semantics

Target: iPhone10,6 (A11 / arm64), iOS 14.3 build 18C66.

Status: comparative source audit only. The consumer-side implementation examined here is a later Apple dyld source snapshot at commit `fd8d0c4d52320ebf64db34f3cb280310d905c5ae`, not a verified match for the target's dyld. It is useful for understanding how the table formats are consumed, but it does not establish iOS 14.3 behavior.

## 1. Selector reference chains

The closure format defines each selector-reference chain entry as a 32-bit value:
- bits 0..23: selector table index;
- bits 24..30: next-entry delta in 4-byte units;
- bit 31: whether the index belongs to the shared-cache selector table rather than the launch-closure selector table.

A chain begins with a 32-bit VM offset. Subsequent words are chain entries. A zero next delta terminates the chain. This is why the reader exposes a chain as VM offsets plus selector indices and the shared-cache flag; it must not reinterpret the 24-bit index as an address.

The later source snapshot shows the consumer flow:
1. dyld enumerates unique selector references in the image;
2. the enumeration covers ordinary selector references and selector references found in class, category, and protocol metadata;
3. a serialized bind target is paired with each enumerated reference;
4. if the target is represented as an absolute value, dyld treats it as an offset from the shared-cache selector table base (a source comment explicitly calls this a hack); otherwise it resolves the target from the image/loader;
5. dyld writes the resulting canonical selector string pointer into the selector-reference location.

Relevant source:
- `dyld/PrebuiltObjC.cpp` around lines 983-1000 and 1149-1163
- `dyld/PrebuiltLoader.cpp` around lines 1086-1110
- `dyld/dyld3/Closure.h`, `Image::SelectorReferenceFixup`

The reader currently decodes the chain structure and the closure-level selector hash table, but it does not resolve selector strings or apply runtime fixups. That boundary is intentional.

## 2. Class and protocol hash tables

The closure-level class table contains:
- three 32-bit header values: relative offset to the class table, relative offset to the protocol table, and image count;
- one 12-byte `ObjCClassImage` record per image: image number, class-name section offset, and class-data section offset;
- an `ObjCClassOpt` for classes and another for protocols when present.

Each `ObjCClassOpt` extends the common perfect-hash string table with:
- one 32-bit class target per hash slot;
- a 32-bit duplicate-target count;
- a variable array of 32-bit duplicate class targets.

The class target is a tagged 32-bit value:
- bit 31 clear: bits 0..7 are image index and bits 8..30 are the class offset;
- bit 31 set: bits 0..7 are duplicate count and bits 8..30 are the start index in the duplicate-target array.

Each duplicate-array target is a non-duplicate class target (image index plus class offset). The source definitions name these as `ObjCClassImageOffset` and use the same structure for the duplicate array.

The reader's class/protocol parser preserves these distinctions and checks image indices, duplicate-array bounds, and occupied hash slots. It does not resolve a class name or class pointer because that requires the corresponding image records and runtime address mappings.

## 3. Duplicate classes table

The closure-level duplicate-classes table is another perfect-hash string table. Its 32-bit target is a packed reference:
- bits 0..19: index into the shared-cache class-opt table;
- bits 20..31: duplicate index within that class-opt entry.

This is not a class pointer. The reader therefore exposes the two indices separately and does not synthesize an address.

In the later consumer snapshot, duplicate-class diagnostics iterate the class hash table, skip entries with only one implementation, and inspect the implementation targets. The source warns that when multiple implementations exist, which one is used is undefined. This is a diagnostic/lookup semantic, not a guarantee that a crafted table will be accepted by an older dyld.

## 4. Important version boundary

The source consumer code above is from a later dyld snapshot. The target firmware's dyld version has not yet been established from the iPhone10,6 18C66 IPSW. In particular, do not assume that:
- the later prebuilt-loader implementation is present in iOS 14.3;
- the shared-cache selector-table target convention is identical;
- duplicate-class lookup and diagnostics behave identically;
- the closure writer and runtime accept the same attributes or table variants.

The existing dyld-852.2 parser remains a structural reference. The later consumer audit adds semantic leads, not target-firmware proof.

## 5. Next target-specific checks

1. Obtain the exact iPhone10,6 18C66 shared cache and dyld binary.
2. Identify the dyld version/build metadata and match it to an Apple source snapshot, if available.
3. Inspect the target's selector/class/protocol closure readers and fixup consumers.
4. Verify the 24/7/1 selector chain encoding and class target bitfields against that exact source or binary.
5. Only then add target-specific semantic validation. Until then, keep parsing structural and read-only.

No IPSW or shared cache has been downloaded or inspected in this step. No phone was modified. No untethered implementation exists yet.

## References

- Later Apple dyld source snapshot: https://github.com/apple-oss-distributions/dyld/tree/fd8d0c4d52320ebf64db34f3cb280310d905c5ae
- `PrebuiltObjC.cpp`: https://github.com/apple-oss-distributions/dyld/blob/fd8d0c4d52320ebf64db34f3cb280310d905c5ae/dyld/PrebuiltObjC.cpp
- `PrebuiltLoader.cpp`: https://github.com/apple-oss-distributions/dyld/blob/fd8d0c4d52320ebf64db34f3cb280310d905c5ae/dyld/PrebuiltLoader.cpp
- `PrebuiltObjC.h`: https://github.com/apple-oss-distributions/dyld/blob/fd8d0c4d52320ebf64db34f3cb280310d905c5ae/dyld/PrebuiltObjC.h
- `PrebuiltLoader.h`: https://github.com/apple-oss-distributions/dyld/blob/fd8d0c4d52320ebf64db34f3cb280310d905c5ae/dyld/PrebuiltLoader.h


## 6. Older Apple source snapshot: dyld-832.7.3

A second source comparison was performed against Apple's annotated tag `dyld-832.7.3`:
- tag object: `a22d74ed9ef7a9612777637f65eeea85a004f9fa`
- tagger date: 2021-01-28
- source commit: `59e07dd5733e87ba60cb82ed8ef6f4dcff620290`
- `dyld3/Closure.h` blob: `628208bdb60c53ca537fed592429cdd47e2201a7`

This is temporally closer to iOS 14.3 than the later source snapshot, but the tag date is after the iOS 14.3 release (2020-12-14). No evidence yet proves that build 18C66 shipped this exact dyld revision. Treat it as a stronger comparative reference, not an exact target match.

### Confirmed by the 832.7.3 consumer source

- `LaunchClosure::selectorHashTable()` reads a uint32 image count, then `ObjCSelectorImage[count]`, then the `ObjCSelectorOpt` hash table.
- `ObjCSelectorOpt::getStringLocation()` reads a packed `ObjCImageOffset`, selects `selImages[imageIndex]`, returns its `imageNum`, and computes `vmOffset = image.offset + imageOffset`. This directly matches the reader's selector target decoding and computed VM offset.
- `LaunchClosure::classAndProtocolHashTables()` reads three uint32 values, then `ObjCClassImage[count]`; class and protocol tables are addressed by relative offsets from the attribute payload.
- `ObjCClassOpt::forEachClass()` uses the name target against `offsetOfClassNames`, and class implementation targets against `offsetOfClasses`. For duplicate class targets it walks the duplicate array and uses each entry's image index and class-data offset.
- `ObjCClassDuplicatesOpt::getClassLocation()` decodes the target into a shared-cache class-opt index and duplicate index, then resolves the implementation through the shared-cache Objective-C class optimization table. This confirms that the duplicate-table target is an index pair, not a pointer.
- `Image::objcFixups()` documents the legacy prefix and optional stable-Swift/method-list arrays. The existing parser already models that prefix and optional extension with exact payload-size checks.

### Remaining gap

The 832.7.3 source makes the table semantics much less speculative, but it does not identify the dyld embedded in the exact 18C66 IPSW. The next proof step remains extraction and inspection of `/usr/lib/dyld` and the matching `dyld_shared_cache_arm64` from the exact firmware, then comparison of the embedded version string and the relevant consumer code. Until that is done, no claim of exact iOS 14.3 ABI compatibility is justified.

Sources:
- https://github.com/apple-oss-distributions/dyld/tree/dyld-832.7.3
- https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.cpp
- https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.h
- https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.cpp#L1394-L1423
- https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.cpp#L1477-L1510
- https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.cpp#L1515-L1542
- https://github.com/apple-oss-distributions/dyld/blob/dyld-832.7.3/dyld3/Closure.cpp#L800-L855
