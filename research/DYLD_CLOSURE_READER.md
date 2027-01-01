# Read-only dyld launch-closure reader

This small parser reads the outer `launchClosure` TypedBytes record using
the structure in Apple's `dyld-852.2` source snapshot:

- `dyld3/Closure.h`: `TypedBytes`, `Type`, and
  `Image::ResolvedSymbolTarget`.
- `dyld3/Closure.cpp`: `ContainerTypedBytes::next()` and
  `forEachAttribute()`.

The source snapshot is a comparative format reference, **not** a confirmed
match for the dyld binary shipped in iOS 14.3 build 18C66.

## Run

```sh
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 tools/dyld_closure_reader.py /path/to/launch.closure
```

The reader validates the outer container length, 4-byte TypedBytes alignment,
child record bounds, selected singleton attributes, and the 8-byte
`ResolvedSymbolTarget` encoding for `mainEntry`, `startEntry`, and
`libDyldEntry`. It reports image-array records as opaque because
`ImageArray` has its own offset-table layout.

It does not decompress or locate closure files, parse image-array internals,
apply fixups, validate cache offsets, or execute anything. A successful parse
means only that the bytes match this limited dyld-852.2 structural model.
It does not establish iOS 14.3 / iPhone10,6 compatibility or an untether.


## ImageArray and Image records

The reader follows the dyld-852.2 `ImageArray` layout from `Closure.h`:
`firstImageNum`, packed `count/hasRoots`, 32-bit offsets relative to the
ImageArray payload, and embedded `Image` records. It validates table bounds,
alignment, offset uniqueness, record bounds and overlap, and image-number
uniqueness. For arrays without roots it checks the sequential
`firstImageNum + index` mapping used by `ImageArray::imageForNum()`.

For each Image it decodes `imageFlags`, NUL-terminated `pathWithHash`
entries, and packed `dependents` records. Unknown image attributes remain
opaque. The parser does not apply fixups, resolve dependency names, or prove
that dyld-852.2 is the exact ABI used by iOS 14.3 build 18C66.


## Image metadata and fixup records

The Image reader now decodes additional fixed-layout records described in
dyld-852.2 \`Closure.h\` and consumed by \`Closure.cpp\`: mappingInfo,
disk/cache segments, initializer/terminator offset arrays, rebase and bind
patterns, chained-fixup targets, and the variable-length objcFixups record.
For bitfield records it reports raw semantic fields only; it does not apply
fixups or infer runtime addresses. objcFixups parsing validates count-derived
bounds and accepts both the legacy layout and the extended Swift/method-list
layout shown by this source snapshot. Selector-reference entries are kept raw
because the source defines a union of chain-start offset and packed chain entry,
whose interpretation depends on the surrounding runtime algorithm.

These decoders remain comparative dyld-852.2 work. They are not yet validated
against the exact dyld binary or closure files from iOS 14.3 build 18C66.


## Objective-C selector chains

SelectorReferenceFixup is a 32-bit union: a chain-start VM offset, or a
packed entry containing a 24-bit selector-table index, 7-bit next delta in
4-byte units, and a 1-bit shared-cache selector flag. The dyld-852.2
\`Image::forEachFixup()\` algorithm consumes one start record followed by
packed entries until an entry has \`next == 0\`; the next record then starts
another chain. The reader now reconstructs these chains and computes each
fixup's VM offset. It rejects a dangling start or a chain with no terminal
entry. This is a structural reconstruction only: selector table resolution
and actual pointer writes are deliberately not performed.


## Launch-closure Objective-C selector table

The launch-level \`selectorTable\` attribute begins with a count and an array
of \`ObjCSelectorImage\` records (image number plus base offset), followed by
an \`ObjCSelectorOpt\`/ \`ObjCStringTable\`. The reader validates the fixed
header, hash-table sizing fields, check-byte and target-array bounds, and
maps each non-sentinel selector index to its source image number and VM
offset. It does not evaluate the perfect hash, read selector strings from
image contents, or modify any runtime pointers. The format is based on
\`LaunchClosure::selectorHashTable()\`, \`ObjCStringTable\`, and
\`ObjCSelectorOpt::getStringLocation()\` in dyld-852.2.


## Launch-closure Objective-C class and protocol tables

Apple's \`LaunchClosure::classAndProtocolHashTables()\` defines the classTable
payload as three uint32 values (relative class-table offset, relative
protocol-table offset, image count), followed by 12-byte \`ObjCClassImage\`
records. Each optional table is an \`ObjCClassOpt\`: a perfect-hash string
table, one 32-bit class-target record per hash slot, a duplicate-count word,
and a bounded duplicate-target array.

The reader decodes class-name image/offset targets, single implementation
targets, and duplicate ranges (8-bit count plus 23-bit start index). It
separately validates protocol-table structure, image indices, duplicate
array bounds, alignment, occupied counts, and non-overlapping table regions.
It does not resolve class names or turn offsets into pointers. Source:
\`Closure.h\` and \`Closure.cpp\`, dyld-852.2. Exact compatibility with iOS
14.3's dyld remains unverified.


## Duplicate Objective-C class lookup table

The separate \`duplicateClassesTable\` attribute is an \`ObjCClassDuplicatesOpt\`,
which inherits the base \`ObjCStringTable\` layout without the extra per-slot
class-offset and duplicate-array fields. Each non-sentinel target is an
\`ObjCDuplicateClass\`: a 20-bit shared-cache class-opt index and a 12-bit
duplicate index. The reader now decodes this compact target and validates
the table dimensions, exact payload length, and occupied count. It does not
resolve either index into shared-cache memory.
