#!/usr/bin/env python3
"""Read-only reader for dyld-852.2 TypedBytes launch closures and ImageArrays.

This is a bounded structural parser, not a target-firmware compatibility test.
Unknown image attributes remain opaque; no fixups are applied.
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




def decode_selector_fixup_chains(entries: list[int]) -> list[dict[str, Any]]:
    """Decode Image::SelectorReferenceFixup chains per dyld-852.2 Closure.cpp."""
    chains: list[dict[str, Any]] = []
    cursor = 0
    while cursor < len(entries):
        start = entries[cursor]
        if isinstance(start, bool) or not isinstance(start, int) or not 0 <= start <= 0xFFFFFFFF:
            raise ClosureFormatError("selector chain start must be uint32")
        cursor += 1
        if cursor >= len(entries):
            raise ClosureFormatError("selector chain start has no first chain entry")
        fixups = []
        current_offset = start
        while True:
            if cursor >= len(entries):
                raise ClosureFormatError("selector fixup chain is missing a terminal entry")
            raw = entries[cursor]
            if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= 0xFFFFFFFF:
                raise ClosureFormatError("selector chain entry must be uint32")
            cursor += 1
            index = raw & 0xFFFFFF
            next_delta = (raw >> 24) & 0x7F
            in_shared_cache = bool((raw >> 31) & 1)
            fixups.append({
                "vm_offset": current_offset,
                "selector_index": index,
                "in_shared_cache": in_shared_cache,
                "next_delta_4byte_units": next_delta,
            })
            if next_delta == 0:
                break
            current_offset += 4 * next_delta
            if current_offset > 0xFFFFFFFF:
                raise ClosureFormatError("selector fixup chain VM offset overflows uint32")
        chains.append({"start_vm_offset": start, "fixups": fixups})
    return chains


def _decode_image_attribute(data: bytes, attr: TypedRecord) -> dict[str, Any] | None:
    """Decode fixed-layout Image attributes defined by dyld-852.2 Closure.h."""
    p, n, t = attr.payload_offset, attr.payload_length, attr.type_id

    def require_multiple(width: int, label: str) -> int:
        if n % width:
            raise ClosureFormatError(f"{label} payload length is not a multiple of {width}")
        return n // width

    if t == 9:
        if n != 16:
            raise ClosureFormatError("fileInodeAndTime payload must be 16 bytes")
        return {"inode": struct.unpack_from("<Q", data, p)[0],
                "mod_time": struct.unpack_from("<Q", data, p + 8)[0]}
    if t == 10:
        if n != 20:
            raise ClosureFormatError("cdHash payload must be 20 bytes")
        return {"cdhash_hex": data[p:p + n].hex()}
    if t == 11:
        if n != 16:
            raise ClosureFormatError("image uuid payload must be 16 bytes")
        return {"uuid_hex": data[p:p + n].hex()}
    if t == 12:
        if n != 8:
            raise ClosureFormatError("mappingInfo payload must be 8 bytes")
        pages, slice_offset = struct.unpack_from("<II", data, p)
        return {"total_vm_pages": pages, "slice_offset_in_4k": slice_offset}
    if t in (13, 14):
        count = require_multiple(8, attr.name)
        segments = []
        for i in range(count):
            raw = struct.unpack_from("<Q", data, p + i * 8)[0]
            if t == 13:
                segments.append({
                    "file_page_count": raw & ((1 << 30) - 1),
                    "vm_page_count": (raw >> 30) & ((1 << 30) - 1),
                    "permissions": (raw >> 60) & 0x7,
                    "padding_not_segment": bool((raw >> 63) & 1),
                })
            else:
                segments.append({
                    "cache_offset": raw & 0xFFFFFFFF,
                    "size": (raw >> 32) & ((1 << 28) - 1),
                    "permissions": (raw >> 60) & 0xF,
                })
        return {"segments": segments}
    if t in (16, 17, 25, 28):
        count = require_multiple(4, attr.name)
        return {"offsets": list(struct.unpack_from("<" + "I" * count, data, p)) if count else []}
    if t in (18, 19, 26):
        if n != 8:
            raise ClosureFormatError(f"{attr.name} payload must be 8 bytes")
        first, second = struct.unpack_from("<II", data, p)
        if t == 18:
            return {"file_offset": first, "file_size": second}
        if t == 19:
            return {"range_start": first, "range_length": second}
        return {"section_offset": first, "section_size": second}
    if t == 20:
        count = require_multiple(4, attr.name)
        patterns = []
        for i in range(count):
            raw = struct.unpack_from("<I", data, p + i * 4)[0]
            patterns.append({
                "repeat_count": raw & 0xFFFFF,
                "contiguous_count": (raw >> 20) & 0xFF,
                "skip_count": (raw >> 28) & 0xF,
            })
        return {"patterns": patterns}
    if t == 21:
        count = require_multiple(16, attr.name)
        patterns = []
        for i in range(count):
            raw_target = struct.unpack_from("<Q", data, p + i * 16)[0]
            packed = struct.unpack_from("<Q", data, p + i * 16 + 8)[0]
            patterns.append({
                "target": decode_resolved_symbol_target(raw_target),
                "start_vm_offset": packed & ((1 << 40) - 1),
                "skip_count": (packed >> 40) & 0xFF,
                "repeat_count": (packed >> 48) & 0xFFFF,
            })
        return {"patterns": patterns}
    if t == 23:
        count = require_multiple(16, attr.name)
        patterns = []
        for i in range(count):
            base = p + i * 16
            target = struct.unpack_from("<Q", data, base)[0]
            start, repeat, skip = struct.unpack_from("<IHH", data, base + 8)
            patterns.append({
                "target": decode_resolved_symbol_target(target),
                "start_vm_offset": start,
                "repeat_count": repeat,
                "skip_count": skip,
            })
        return {"patterns": patterns}
    if t == 24:
        if n != 4:
            raise ClosureFormatError("imageOverride payload must be 4 bytes")
        return {"image_num": struct.unpack_from("<I", data, p)[0]}
    if t == 27:
        count = require_multiple(8, attr.name)
        targets = []
        for i in range(count):
            raw = struct.unpack_from("<Q", data, p + i * 8)[0]
            targets.append(decode_resolved_symbol_target(raw))
        return {"targets": targets}
    if t == 29:
        if n != 8:
            raise ClosureFormatError("chainedStartsOffset payload must be 8 bytes")
        return {"offset": struct.unpack_from("<Q", data, p)[0]}
    if t == 30:
        if n < 24:
            raise ClosureFormatError("objcFixups payload is shorter than its fixed header")
        cursor, end = p, p + n
        target = struct.unpack_from("<Q", data, cursor)[0]
        cursor += 8
        objc_info_offset = struct.unpack_from("<Q", data, cursor)[0]
        cursor += 8
        protocol_count, selector_count = struct.unpack_from("<II", data, cursor)
        cursor += 8
        if protocol_count > MAX_RECORDS or selector_count > MAX_RECORDS:
            raise ClosureFormatError("objcFixups count exceeds safety limit")
        protocol_bytes = protocol_count * 8
        selector_bytes = selector_count * 4
        if protocol_bytes + selector_bytes > end - cursor:
            raise ClosureFormatError("objcFixups protocol/selector arrays exceed payload")
        protocols = []
        for i in range(protocol_count):
            raw = struct.unpack_from("<Q", data, cursor + i * 8)[0]
            protocols.append({
                "start_vm_offset": raw & ((1 << 40) - 1),
                "skip_count": (raw >> 40) & 0xFF,
                "repeat_count": (raw >> 48) & 0xFFFF,
            })
        cursor += protocol_bytes
        selectors = list(struct.unpack_from("<" + "I" * selector_count, data, cursor)) if selector_count else []
        cursor += selector_bytes
        result = {
            "objc_protocol_class_target": decode_resolved_symbol_target(target),
            "objc_image_info_vm_offset": objc_info_offset,
            "protocol_isa_fixups": protocols,
            "selector_reference_fixups_raw": selectors,
            "selector_fixup_chains": decode_selector_fixup_chains(selectors),
        }
        if cursor == end:
            result["legacy_layout"] = True
            return result
        if end - cursor < 8:
            raise ClosureFormatError("objcFixups optional count header is truncated")
        stable_count, method_count = struct.unpack_from("<II", data, cursor)
        cursor += 8
        if stable_count > MAX_RECORDS or method_count > MAX_RECORDS:
            raise ClosureFormatError("objcFixups optional count exceeds safety limit")
        required = (stable_count + method_count) * 8
        if required != end - cursor:
            raise ClosureFormatError("objcFixups optional arrays do not match payload length")
        stable = []
        methods = []
        for i in range(stable_count):
            raw = struct.unpack_from("<Q", data, cursor + i * 8)[0]
            stable.append({
                "start_vm_offset": raw & ((1 << 40) - 1),
                "skip_count": (raw >> 40) & 0xFF,
                "repeat_count": (raw >> 48) & 0xFFFF,
            })
        cursor += stable_count * 8
        for i in range(method_count):
            raw = struct.unpack_from("<Q", data, cursor + i * 8)[0]
            methods.append({
                "start_vm_offset": raw & ((1 << 40) - 1),
                "skip_count": (raw >> 40) & 0xFF,
                "repeat_count": (raw >> 48) & 0xFFFF,
            })
        result["class_stable_swift_fixups"] = stable
        result["method_list_fixups"] = methods
        result["legacy_layout"] = False
        return result
    return None


def _parse_image_record(data: bytes, start: int, end: int) -> dict[str, Any]:
    if start % 4:
        raise ClosureFormatError(f"image record at offset 0x{start:x} is not 4-byte aligned")
    if end - start < 4:
        raise ClosureFormatError("truncated image TypedBytes header")
    header = struct.unpack_from("<I", data, start)[0]
    if (header & 0xFF) != 3:
        raise ClosureFormatError("ImageArray offset does not point to an image record")
    payload_length = header >> 8
    image_end = start + 4 + payload_length
    if image_end > end:
        raise ClosureFormatError("image record extends past ImageArray payload")
    if payload_length & 3:
        raise ClosureFormatError("image record payload is not 4-byte aligned")

    attrs = _read_record_stream(data, start + 4, image_end)
    counts: dict[int, int] = {}
    result: dict[str, Any] = {
        "offset": start,
        "size": image_end - start,
        "attribute_count": len(attrs),
        "attributes": [],
        "paths": [],
        "dependents": [],
    }
    image_flags_seen = False
    for attr in attrs:
        counts[attr.type_id] = counts.get(attr.type_id, 0) + 1
        item = {
            "type": attr.type_id,
            "name": attr.name,
            "payload_length": attr.payload_length,
        }
        p = attr.payload_offset
        n = attr.payload_length
        if attr.type_id == 7:
            if image_flags_seen:
                raise ClosureFormatError("duplicate imageFlags attribute")
            if n != 8:
                raise ClosureFormatError(f"imageFlags payload must be 8 bytes, got {n}")
            flags = struct.unpack_from("<Q", data, p)[0]
            image_flags_seen = True
            result["image_num"] = flags & 0xFFFF
            result["image_flags_raw"] = flags
            result["is_invalid"] = bool((flags >> 28) & 1)
            item["decoded"] = {
                "image_num": flags & 0xFFFF,
                "max_load_count": (flags >> 16) & 0xFFF,
                "is_invalid": bool((flags >> 28) & 1),
                "is_64_bit": bool((flags >> 30) & 1),
                "has_objc": bool((flags >> 31) & 1),
            }
        elif attr.type_id == 8:
            if n < 5:
                raise ClosureFormatError("pathWithHash payload is too short")
            path_bytes = data[p + 4:p + n]
            nul = path_bytes.find(b"\0")
            if nul < 0:
                raise ClosureFormatError("pathWithHash path is not NUL-terminated")
            path_hash = struct.unpack_from("<I", data, p)[0]
            path = path_bytes[:nul].decode("utf-8", errors="replace")
            result["paths"].append({"hash": path_hash, "path": path})
            item["decoded"] = {"hash": path_hash, "path": path}
        elif attr.type_id == 15:
            if n % 4:
                raise ClosureFormatError("dependents payload length is not a multiple of 4")
            decoded = []
            for i in range(0, n, 4):
                raw = struct.unpack_from("<I", data, p + i)[0]
                decoded.append({
                    "image_num": raw & 0x3FFFFFFF,
                    "link_kind": (raw >> 30) & 0x3,
                })
            result["dependents"] = decoded
            item["decoded"] = decoded
        decoded = _decode_image_attribute(data, attr)
        if decoded is not None:
            item["decoded"] = decoded
            if attr.type_id == 12:
                result["mapping_info"] = decoded
            elif attr.type_id == 13:
                result["disk_segments"] = decoded["segments"]
            elif attr.type_id == 14:
                result["cache_segments"] = decoded["segments"]
            elif attr.type_id == 20:
                result["rebase_fixups"] = decoded["patterns"]
            elif attr.type_id == 21:
                result["bind_fixups"] = decoded["patterns"]
            elif attr.type_id == 27:
                result["chained_fixup_targets"] = decoded["targets"]
            elif attr.type_id == 30:
                result["objc_fixups"] = decoded
        result["attributes"].append(item)

    if not image_flags_seen:
        raise ClosureFormatError("image record is missing required imageFlags attribute")
    if not result["paths"]:
        raise ClosureFormatError("image record is missing required pathWithHash attribute")
    if counts.get(7, 0) != 1:
        raise ClosureFormatError("image record must contain exactly one imageFlags attribute")
    return result


def parse_image_array(data: bytes, payload_offset: int, payload_length: int) -> dict[str, Any]:
    """Parse an ImageArray payload using dyld-852.2 Closure.h layout.

    Offsets are relative to the beginning of the ImageArray payload, matching
    ImageArray::forEachImage() in Closure.cpp.
    """
    if payload_offset < 0 or payload_length < 8 or payload_offset + payload_length > len(data):
        raise ClosureFormatError("invalid or truncated ImageArray payload bounds")
    first_image_num, count_word = struct.unpack_from("<II", data, payload_offset)
    has_roots = bool(count_word & 0x80000000)
    count = count_word & 0x7FFFFFFF
    if count > MAX_RECORDS:
        raise ClosureFormatError("ImageArray count exceeds safety limit")
    table_end = 8 + count * 4
    if table_end > payload_length:
        raise ClosureFormatError("ImageArray offset table extends past payload")
    if count == 0:
        if payload_length != 8:
            raise ClosureFormatError("empty ImageArray has unexpected trailing bytes")
        return {
            "first_image_num": first_image_num,
            "image_count": 0,
            "has_roots": has_roots,
            "images": [],
        }

    offsets = list(struct.unpack_from("<" + "I" * count, data, payload_offset + 8))
    if len(set(offsets)) != len(offsets):
        raise ClosureFormatError("ImageArray contains duplicate image offsets")

    images = []
    ranges = []
    for index, relative_offset in enumerate(offsets):
        if relative_offset & 3:
            raise ClosureFormatError(f"ImageArray image offset {index} is not 4-byte aligned")
        if relative_offset < table_end:
            raise ClosureFormatError(f"ImageArray image offset {index} overlaps header/offset table")
        if relative_offset + 4 > payload_length:
            raise ClosureFormatError(f"ImageArray image offset {index} is outside payload")
        absolute_start = payload_offset + relative_offset
        absolute_limit = payload_offset + payload_length
        image = _parse_image_record(data, absolute_start, absolute_limit)
        relative_end = relative_offset + image["size"]
        if relative_end > payload_length:
            raise ClosureFormatError(f"ImageArray image {index} extends past payload")
        image["offset"] = relative_offset
        image["array_index"] = index
        if not has_roots:
            expected = first_image_num + index
            if image["image_num"] != expected:
                raise ClosureFormatError(
                    f"ImageArray image {index} has image_num {image['image_num']}, expected {expected}"
                )
        images.append(image)
        ranges.append((relative_offset, relative_end, index))

    ranges.sort()
    for previous, current in zip(ranges, ranges[1:]):
        if current[0] < previous[1]:
            raise ClosureFormatError(
                f"ImageArray image records {previous[2]} and {current[2]} overlap"
            )
    image_nums = [item["image_num"] for item in images]
    if len(set(image_nums)) != len(image_nums):
        raise ClosureFormatError("ImageArray contains duplicate image numbers")
    return {
        "first_image_num": first_image_num,
        "image_count": count,
        "has_roots": has_roots,
        "offsets": offsets,
        "images": images,
    }



OBJC_STRING_TABLE_HEADER_SIZE = 1056  # ObjCStringTable fields + scramble[256]


def parse_selector_table(data: bytes, payload_offset: int, payload_length: int) -> dict[str, Any]:
    """Parse LaunchClosure::selectorTable and its ObjCSelectorOpt index map."""
    if payload_offset < 0 or payload_length < 4 or payload_offset + payload_length > len(data):
        raise ClosureFormatError("invalid or truncated selectorTable payload bounds")
    end = payload_offset + payload_length
    image_count = struct.unpack_from("<I", data, payload_offset)[0]
    if image_count > 256:
        raise ClosureFormatError("selectorTable image count exceeds 8-bit imageIndex range")
    image_table_end = payload_offset + 4 + image_count * 8
    if image_table_end > end:
        raise ClosureFormatError("selectorTable image list extends past payload")
    images = []
    for i in range(image_count):
        image_num, offset = struct.unpack_from("<II", data, payload_offset + 4 + i * 8)
        images.append({"image_num": image_num, "offset": offset})

    table_base = image_table_end
    if end - table_base < OBJC_STRING_TABLE_HEADER_SIZE:
        raise ClosureFormatError("selectorTable ObjCStringTable header is truncated")
    capacity, occupied, shift, mask, sentinel, rounded_tab_size = struct.unpack_from(
        "<6I", data, table_base
    )
    salt = struct.unpack_from("<Q", data, table_base + 24)[0]
    if occupied > capacity:
        raise ClosureFormatError("selectorTable occupied count exceeds capacity")
    if shift > 64:
        raise ClosureFormatError("selectorTable hash shift exceeds 64")
    if mask == 0xFFFFFFFF:
        raise ClosureFormatError("selectorTable mask overflows mask+1")
    expected_tab_size = max(mask + 1, 4)
    if expected_tab_size & (expected_tab_size - 1):
        raise ClosureFormatError("selectorTable mask+1 is not a power of two")
    if rounded_tab_size != expected_tab_size:
        raise ClosureFormatError("selectorTable roundedTabSize does not match mask")
    tab_offset = table_base + OBJC_STRING_TABLE_HEADER_SIZE
    check_offset = tab_offset + rounded_tab_size
    targets_offset = check_offset + capacity
    expected_end = targets_offset + capacity * 4
    if expected_end != end:
        raise ClosureFormatError("selectorTable arrays do not exactly match payload length")

    selectors = []
    mapped_count = 0
    for index in range(capacity):
        raw = struct.unpack_from("<I", data, targets_offset + index * 4)[0]
        if raw == sentinel:
            continue
        image_index = raw & 0xFF
        image_offset = raw >> 8
        if image_index >= image_count:
            raise ClosureFormatError(
                f"selectorTable target {index} references imageIndex {image_index}, "
                f"but only {image_count} images are present"
            )
        mapped_count += 1
        image = images[image_index]
        selectors.append({
            "selector_index": index,
            "image_index": image_index,
            "image_num": image["image_num"],
            "image_offset": image_offset,
            "vm_offset": image["offset"] + image_offset,
            "raw_target": raw,
        })
    if mapped_count != occupied:
        raise ClosureFormatError(
            f"selectorTable occupied count says {occupied}, found {mapped_count} targets"
        )
    return {
        "image_count": image_count,
        "images": images,
        "capacity": capacity,
        "occupied": occupied,
        "hash_shift": shift,
        "hash_mask": mask,
        "sentinel_target": sentinel,
        "rounded_tab_size": rounded_tab_size,
        "salt": salt,
        "selectors": selectors,
    }



def _parse_objc_classopt(data: bytes, off: int, end: int, image_count: int, label: str):
    if off & 3 or off < 0 or off + OBJC_STRING_TABLE_HEADER_SIZE > end:
        raise ClosureFormatError(f"{label} ObjCStringTable header is truncated or misaligned")
    cap, used, shift, mask, sentinel, rounded = struct.unpack_from("<6I", data, off)
    salt = struct.unpack_from("<Q", data, off + 24)[0]
    if used > cap or shift > 64 or mask == 0xFFFFFFFF:
        raise ClosureFormatError(f"{label} has invalid hash-table dimensions")
    expected = max(mask + 1, 4)
    if expected & (expected - 1) or rounded != expected:
        raise ClosureFormatError(f"{label} roundedTabSize does not match mask")
    tab = off + OBJC_STRING_TABLE_HEADER_SIZE
    targets = tab + rounded + cap
    class_offsets = targets + cap * 4
    dup_count_off = class_offsets + cap * 4
    if dup_count_off + 4 > end:
        raise ClosureFormatError(f"{label} class-offset array or duplicate count is truncated")
    dup_count = struct.unpack_from("<I", data, dup_count_off)[0]
    dup_off = dup_count_off + 4
    table_end = dup_off + dup_count * 4
    if table_end > end:
        raise ClosureFormatError(f"{label} duplicate-offset array extends past payload")
    names, classes, duplicates, actual = [], [], [], 0
    for i in range(cap):
        nr = struct.unpack_from("<I", data, targets + i * 4)[0]
        cr = struct.unpack_from("<I", data, class_offsets + i * 4)[0]
        if nr == sentinel:
            if cr != 0xFFFFFFFF:
                raise ClosureFormatError(f"{label} empty hash slot has a non-sentinel class target")
            continue
        ni = nr & 0xFF
        if ni >= image_count:
            raise ClosureFormatError(f"{label} name target {i} references imageIndex {ni}")
        actual += 1
        names.append({"hash_index": i, "image_index": ni, "name_offset": nr >> 8, "raw_target": nr})
        if cr == 0xFFFFFFFF:
            raise ClosureFormatError(f"{label} occupied hash slot has a sentinel class target")
        if cr >> 31:
            count, start = cr & 0xFF, (cr >> 8) & 0x7FFFFF
            if start + count > dup_count:
                raise ClosureFormatError(f"{label} duplicate range at hash slot {i} exceeds duplicate array")
            classes.append({"hash_index": i, "kind": "duplicates", "duplicate_count": count,
                            "duplicate_start_index": start, "raw_target": cr})
        else:
            ci = cr & 0xFF
            if ci >= image_count:
                raise ClosureFormatError(f"{label} class target {i} references imageIndex {ci}")
            classes.append({"hash_index": i, "kind": "single", "image_index": ci,
                            "class_offset": (cr >> 8) & 0x7FFFFF, "raw_target": cr})
    if actual != used:
        raise ClosureFormatError(f"{label} occupied count says {used}, found {actual} targets")
    for i in range(dup_count):
        raw = struct.unpack_from("<I", data, dup_off + i * 4)[0]
        di = raw & 0xFF
        if raw == 0xFFFFFFFF or raw >> 31 or di >= image_count:
            raise ClosureFormatError(f"{label} duplicate entry {i} has invalid tagged layout or imageIndex")
        duplicates.append({"index": i, "image_index": di,
                           "class_offset": (raw >> 8) & 0x7FFFFF, "raw_target": raw})
    return {"capacity": cap, "occupied": used, "hash_shift": shift, "hash_mask": mask,
            "sentinel_target": sentinel, "rounded_tab_size": rounded, "salt": salt,
            "name_targets": names, "class_targets": classes,
            "duplicate_count": dup_count, "duplicate_targets": duplicates}, table_end


def parse_class_table(data: bytes, payload_offset: int, payload_length: int):
    if payload_length < 12 or payload_offset < 0 or payload_offset + payload_length > len(data):
        raise ClosureFormatError("invalid or truncated classTable payload bounds")
    end = payload_offset + payload_length
    class_rel, protocol_rel, count = struct.unpack_from("<III", data, payload_offset)
    image_end = payload_offset + 12 + count * 12
    if image_end > end:
        raise ClosureFormatError("classTable image list extends past payload")
    images = []
    for i in range(count):
        num, names_off, classes_off = struct.unpack_from("<III", data, payload_offset + 12 + i * 12)
        images.append({"image_num": num, "offset_of_class_names": names_off, "offset_of_classes": classes_off})
    tables, ranges = [], [(payload_offset, image_end)]
    for name, rel in (("class", class_rel), ("protocol", protocol_rel)):
        if rel == 0:
            tables.append({"kind": name, "present": False})
            continue
        absolute = payload_offset + rel
        if rel < 12 + count * 12 or absolute >= end:
            raise ClosureFormatError(f"{name} table offset is outside classTable payload")
        decoded, stop = _parse_objc_classopt(data, absolute, end, count, name)
        if any(absolute < b and a < stop for a, b in ranges):
            raise ClosureFormatError(f"{name} table overlaps another classTable region")
        ranges.append((absolute, stop))
        tables.append({"kind": name, "present": True, "relative_offset": rel,
                       "byte_length": stop - absolute, "decoded": decoded})
    return {"image_count": count, "images": images, "tables": tables}



def parse_duplicate_classes_table(data: bytes, payload_offset: int, payload_length: int):
    """Parse ObjCClassDuplicatesOpt: ObjCStringTable plus ObjCDuplicateClass targets."""
    if payload_offset < 0 or payload_length < OBJC_STRING_TABLE_HEADER_SIZE:
        raise ClosureFormatError("duplicateClassesTable header is truncated")
    end = payload_offset + payload_length
    if end > len(data):
        raise ClosureFormatError("duplicateClassesTable extends past input")
    capacity, occupied, shift, mask, sentinel, rounded = struct.unpack_from("<6I", data, payload_offset)
    salt = struct.unpack_from("<Q", data, payload_offset + 24)[0]
    if occupied > capacity or shift > 64 or mask == 0xFFFFFFFF:
        raise ClosureFormatError("duplicateClassesTable has invalid hash-table dimensions")
    expected = max(mask + 1, 4)
    if expected & (expected - 1) or rounded != expected:
        raise ClosureFormatError("duplicateClassesTable roundedTabSize does not match mask")
    tab = payload_offset + OBJC_STRING_TABLE_HEADER_SIZE
    check_bytes = tab + rounded
    targets = check_bytes + capacity
    expected_end = targets + capacity * 4
    if expected_end != end:
        raise ClosureFormatError("duplicateClassesTable arrays do not exactly match payload length")
    entries = []
    actual = 0
    for index in range(capacity):
        raw = struct.unpack_from("<I", data, targets + index * 4)[0]
        if raw == sentinel:
            continue
        actual += 1
        entries.append({
            "hash_index": index,
            "shared_cache_class_opt_index": raw & 0xFFFFF,
            "shared_cache_class_duplicate_index": (raw >> 20) & 0xFFF,
            "raw_target": raw,
        })
    if actual != occupied:
        raise ClosureFormatError(
            f"duplicateClassesTable occupied count says {occupied}, found {actual} targets"
        )
    return {
        "capacity": capacity, "occupied": occupied, "hash_shift": shift,
        "hash_mask": mask, "sentinel_target": sentinel,
        "rounded_tab_size": rounded, "salt": salt, "entries": entries,
    }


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
    image_array_count = 0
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
        elif record.type_id == 45:
            item["decoded"] = parse_selector_table(
                data, record.payload_offset, record.payload_length
            )
        elif record.type_id == 46:
            item["decoded"] = parse_class_table(
                data, record.payload_offset, record.payload_length
            )
        elif record.type_id == 48:
            item["decoded"] = parse_duplicate_classes_table(
                data, record.payload_offset, record.payload_length
            )
        elif record.type_id == 2:
            image_array_count += 1
            if image_array_count > 1:
                raise ClosureFormatError("duplicate imageArray attribute")
            item["decoded"] = parse_image_array(data, record.payload_offset, record.payload_length)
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
            "Structural parsing only. ImageArray records and selected image attributes "
            "are decoded; fixups and target iOS 14.3 runtime semantics are not validated."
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
