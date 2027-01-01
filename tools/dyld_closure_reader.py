#!/usr/bin/env python3
"""Read-only reader for the dyld-852.2 TypedBytes launch-closure envelope.

This is a bounded structural parser, not a target-firmware compatibility test.
It deliberately leaves imageArray and its embedded image records opaque.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ClosureFormatError(ValueError):
    """Raised when a closure envelope is truncated or structurally invalid."""


TYPE_NAMES = {
    1: "launchClosure", 2: "imageArray", 3: "image", 4: "dlopenClosure",
    7: "imageFlags", 8: "pathWithHash", 9: "fileInodeAndTime",
    10: "cdHash", 11: "uuid", 12: "mappingInfo", 13: "diskSegment",
    14: "cacheSegment", 15: "dependents", 16: "initOffsets",
    17: "dofOffsets", 18: "codeSignLoc", 19: "fairPlayLoc",
    20: "rebaseFixups", 21: "bindFixups", 22: "cachePatchInfo",
    23: "textFixups", 24: "imageOverride", 25: "initBefores",
    26: "initsSection", 27: "chainedFixupsTargets", 28: "termOffsets",
    29: "chainedStartsOffset", 30: "objcFixups", 32: "closureFlags",
    33: "dyldCacheUUID", 34: "missingFiles", 35: "envVar",
    36: "topImage", 37: "libDyldEntry", 38: "libSystemNum",
    40: "mainEntry", 41: "startEntry", 42: "cacheOverrides",
    43: "interposeTuples", 44: "existingFiles", 45: "selectorTable",
    46: "classTable", 47: "warning", 48: "duplicateClassesTable",
    49: "progVars",
}
SINGLETON_TYPES = {32, 33, 36, 37, 38, 40, 41}
MAX_RECORDS = 65536


@dataclass(frozen=True)
class TypedRecord:
    type_id: int
    payload_offset: int
    payload_length: int

    @property
    def name(self) -> str:
        return TYPE_NAMES.get(self.type_id, f"unknown_{self.type_id}")


def _read_record_stream(data: bytes, start: int, end: int) -> list[TypedRecord]:
    if start < 0 or end < start or end > len(data):
        raise ClosureFormatError("invalid record-stream bounds")
    records: list[TypedRecord] = []
    cursor = start
    while cursor < end:
        if len(records) >= MAX_RECORDS:
            raise ClosureFormatError("record count exceeds safety limit")
        if cursor % 4:
            raise ClosureFormatError(f"record at offset 0x{cursor:x} is not 4-byte aligned")
        if end - cursor < 4:
            raise ClosureFormatError(f"truncated TypedBytes header at offset 0x{cursor:x}")
        header = struct.unpack_from("<I", data, cursor)[0]
        type_id = header & 0xFF
        payload_length = header >> 8
        payload_offset = cursor + 4
        payload_end = payload_offset + payload_length
        if payload_length & 0x3:
            raise ClosureFormatError(
                f"record type {type_id} payload length {payload_length} is not 4-byte aligned"
            )
        if payload_end > end:
            raise ClosureFormatError(f"record type {type_id} extends past its container")
        records.append(TypedRecord(type_id, payload_offset, payload_length))
        cursor = payload_end
    if cursor != end:
        raise ClosureFormatError("record stream does not end on container boundary")
    return records


def _sign_extend(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return value - (1 << bits) if value & sign else value


def decode_resolved_symbol_target(raw: int) -> dict[str, Any]:
    """Decode dyld-852.2 Image::ResolvedSymbolTarget's 2-bit tagged union."""
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw < (1 << 64):
        raise ClosureFormatError("ResolvedSymbolTarget must be an unsigned 64-bit integer")
    kind = raw & 0x3
    if kind == 0:
        if raw >> 2:
            raise ClosureFormatError("rebase target has non-zero reserved bits")
        return {"kind": "rebase"}
    if kind == 1:
        return {"kind": "shared_cache", "offset": _sign_extend(raw >> 2, 62)}
    if kind == 2:
        image_num = (raw >> 2) & ((1 << 22) - 1)
        offset = _sign_extend(raw >> 24, 40)
        return {"kind": "image", "image_num": image_num, "offset": offset}
    return {"kind": "absolute", "value": _sign_extend(raw >> 2, 62)}


def parse_launch_closure(data: bytes) -> dict[str, Any]:
    """Parse the outer launchClosure TypedBytes record and its attribute stream."""
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if len(data) < 4:
        raise ClosureFormatError("input is shorter than a TypedBytes header")
    outer_header = struct.unpack_from("<I", data, 0)[0]
    outer_type = outer_header & 0xFF
    outer_length = outer_header >> 8
    if outer_type != 1:
        raise ClosureFormatError(
            f"expected launchClosure type 1, found {TYPE_NAMES.get(outer_type, outer_type)}"
        )
    if outer_length != len(data) - 4:
        raise ClosureFormatError(
            f"outer payload length says {outer_length}, actual length is {len(data) - 4}"
        )
    if outer_length & 0x3:
        raise ClosureFormatError("launchClosure payload is not 4-byte aligned")

    records = _read_record_stream(data, 4, len(data))
    counts: dict[int, int] = {}
    attributes: list[dict[str, Any]] = []
    for record in records:
        counts[record.type_id] = counts.get(record.type_id, 0) + 1
        item: dict[str, Any] = {
            "type": record.type_id,
            "name": record.name,
            "payload_length": record.payload_length,
        }
        if record.type_id in (40, 41, 37):
            if record.payload_length != 8:
                raise ClosureFormatError(
                    f"{record.name} payload must be 8 bytes, got {record.payload_length}"
                )
            raw = struct.unpack_from("<Q", data, record.payload_offset)[0]
            item["resolved_target"] = decode_resolved_symbol_target(raw)
        elif record.type_id in (36, 38):
            if record.payload_length != 4:
                raise ClosureFormatError(
                    f"{record.name} payload must be 4 bytes, got {record.payload_length}"
                )
            item["image_num"] = struct.unpack_from("<I", data, record.payload_offset)[0]
        elif record.type_id == 33:
            if record.payload_length != 16:
                raise ClosureFormatError("dyldCacheUUID payload must be 16 bytes")
            item["uuid_hex"] = data[record.payload_offset:record.payload_offset + 16].hex()
        elif record.type_id == 2:
            item["note"] = "imageArray uses a separate offset-table layout; left opaque"
        attributes.append(item)

    duplicates = [TYPE_NAMES.get(t, str(t)) for t, count in counts.items()
                  if count > 1 and t in SINGLETON_TYPES]
    if duplicates:
        raise ClosureFormatError(
            "duplicate singleton closure attribute(s): " + ", ".join(sorted(duplicates))
        )

    return {
        "container": "launchClosure",
        "source_format_reference": "Apple dyld-852.2 TypedBytes / Closure.h",
        "payload_length": outer_length,
        "attribute_count": len(records),
        "attributes": attributes,
        "scope": (
            "Structural parsing only. imageArray contents and target iOS 14.3 "
            "runtime semantics are not validated."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="raw launch-closure file")
    args = parser.parse_args(argv)
    try:
        result = parse_launch_closure(args.input.read_bytes())
    except (OSError, ClosureFormatError, TypeError) as exc:
        print(f"REJECTED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
