#!/usr/bin/env python3
"""Conservative, read-only validator for experimental A11 closure descriptors.

This checks descriptor layout and the prototype's serialization policy only.
It does NOT establish that iOS 14.3 dyld accepts a descriptor or that a
closure payload is safe/functional at runtime.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Union


class ValidationError(ValueError):
    """Raised when a descriptor set violates the selected policy."""


@dataclass(frozen=True)
class Descriptor:
    offset: int
    size: int
    kind: str
    fixup: str = "none"
    alignment: int = 1
    pac_key: Optional[str] = None
    target: Optional[str] = None

    @classmethod
    def from_mapping(cls, value: dict[str, Any]) -> "Descriptor":
        if not isinstance(value, dict):
            raise ValidationError("each descriptor must be a JSON object")
        allowed = {"offset", "size", "kind", "fixup", "alignment", "pac_key", "target"}
        extra = set(value) - allowed
        missing = {"offset", "size", "kind"} - set(value)
        if extra:
            raise ValidationError(f"unknown descriptor keys: {', '.join(sorted(extra))}")
        if missing:
            raise ValidationError(f"missing descriptor keys: {', '.join(sorted(missing))}")
        try:
            return cls(**value)
        except TypeError as exc:
            raise ValidationError(f"invalid descriptor fields: {exc}") from exc


# These are prototype serialization permissions, NOT runtime-ABI claims.
# A closure_object_ref may be represented as an ordinary bind in the model,
# but target-cache mapping and iOS 14.3 runtime acceptance remain unverified.
_ALLOWED = {
    ("raw_data", "none"),
    ("closure_object_ref", "bind"),
}
_POINTER_KINDS = {
    "closure_object_ref", "selector_ref", "objc_class", "imp",
    "code_pointer", "invocation_internal",
}


def validate_descriptors(
    descriptors: list[Union[Descriptor, dict[str, Any]]],
    pool_size: int,
    policy: str = "arm64-prototype",
) -> list[str]:
    """Return warnings for a valid prototype layout; raise on unsafe input."""
    if policy != "arm64-prototype":
        raise ValidationError(f"unsupported policy: {policy}")
    if isinstance(pool_size, bool) or not isinstance(pool_size, int) or pool_size <= 0:
        raise ValidationError("pool_size must be a positive integer")
    if not isinstance(descriptors, list):
        raise ValidationError("descriptors must be a list")

    parsed = [
        item if isinstance(item, Descriptor) else Descriptor.from_mapping(item)
        for item in descriptors
    ]
    intervals: list[tuple[int, int, int]] = []
    warnings: list[str] = []

    for index, item in enumerate(parsed):
        for field_name, number in (("offset", item.offset), ("size", item.size),
                                   ("alignment", item.alignment)):
            if isinstance(number, bool) or not isinstance(number, int):
                raise ValidationError(f"descriptor {index}: {field_name} must be an integer")
        if not isinstance(item.kind, str):
            raise ValidationError(f"descriptor {index}: kind must be a string")
        if not isinstance(item.fixup, str):
            raise ValidationError(f"descriptor {index}: fixup must be a string")
        if item.pac_key is not None and not isinstance(item.pac_key, str):
            raise ValidationError(f"descriptor {index}: pac_key must be a string or null")
        if item.target is not None and not isinstance(item.target, str):
            raise ValidationError(f"descriptor {index}: target must be a string or null")
        if item.offset < 0:
            raise ValidationError(f"descriptor {index}: negative offset")
        if item.size <= 0:
            raise ValidationError(f"descriptor {index}: size must be positive")
        if item.alignment <= 0 or item.alignment & (item.alignment - 1):
            raise ValidationError(f"descriptor {index}: alignment must be a positive power of two")
        if item.offset % item.alignment:
            raise ValidationError(f"descriptor {index}: offset violates alignment {item.alignment}")
        end = item.offset + item.size
        if end > pool_size:
            raise ValidationError(f"descriptor {index}: write exceeds pool_size")
        if item.kind not in {"raw_data", *_POINTER_KINDS}:
            raise ValidationError(f"descriptor {index}: unknown field kind {item.kind!r}")
        if item.fixup not in {"none", "bind", "auth_bind"}:
            raise ValidationError(f"descriptor {index}: unknown fixup {item.fixup!r}")
        if item.pac_key not in (None, "", "none"):
            raise ValidationError(f"descriptor {index}: PAC key {item.pac_key!r} is forbidden on arm64 prototype")
        if item.fixup == "auth_bind":
            raise ValidationError(f"descriptor {index}: authenticated fixups are forbidden on arm64 prototype")
        if item.kind in _POINTER_KINDS:
            if item.size != 8:
                raise ValidationError(f"descriptor {index}: pointer field must be exactly 8 bytes")
            if item.alignment < 8 or item.offset % 8:
                raise ValidationError(f"descriptor {index}: pointer field must be 8-byte aligned")
        if (item.kind, item.fixup) not in _ALLOWED:
            raise ValidationError(
                f"descriptor {index}: {item.kind}/{item.fixup} is not approved by arm64-prototype policy"
            )
        if item.kind == "closure_object_ref":
            if not isinstance(item.target, str) or not item.target.strip():
                raise ValidationError(f"descriptor {index}: closure_object_ref requires a non-empty target label")
            warnings.append(
                f"descriptor {index}: ordinary closure bind is only a serialization candidate; "
                "runtime ABI/cache mapping is unverified"
            )
        elif item.target is not None:
            raise ValidationError(f"descriptor {index}: target is not meaningful for raw_data")
        intervals.append((item.offset, end, index))

    intervals.sort()
    for previous, current in zip(intervals, intervals[1:]):
        if current[0] < previous[1]:
            raise ValidationError(
                f"descriptors {previous[2]} and {current[2]} overlap"
            )
    return warnings


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON file with pool_size and descriptors")
    args = parser.parse_args(argv)
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != {"pool_size", "descriptors"}:
            raise ValidationError("input must contain exactly pool_size and descriptors")
        if not isinstance(payload["descriptors"], list):
            raise ValidationError("descriptors must be a JSON array")
        warnings = validate_descriptors(payload["descriptors"], payload["pool_size"])
    except (OSError, json.JSONDecodeError, TypeError, ValidationError) as exc:
        print(f"REJECTED: {exc}", file=sys.stderr)
        return 2
    print(f"LAYOUT ACCEPTED: {len(payload['descriptors'])} descriptor(s)")
    for warning in warnings:
        print(f"UNVERIFIED: {warning}")
    print("NOTE: layout acceptance is not evidence of iOS 14.3 dyld/runtime compatibility.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
