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
