import struct
import unittest

from tools.dyld_closure_reader import (
    ClosureFormatError,
    decode_resolved_symbol_target,
    parse_launch_closure,
)


def typed(record_type, payload):
    if len(payload) & 3:
        raise ValueError("test payload must be four-byte aligned")
    return struct.pack("<I", (len(payload) << 8) | record_type) + payload


def closure(*attributes):
    payload = b"".join(attributes)
    return typed(1, payload)


class DyldClosureReaderTests(unittest.TestCase):
    def test_reads_launch_closure_and_main_entry_image_target(self):
        raw_target = (5 << 2) | (0x1234 << 24) | 2
        parsed = parse_launch_closure(closure(
            typed(40, struct.pack("<Q", raw_target)),
            typed(36, struct.pack("<I", 5)),
            typed(2, b"\0" * 8),
        ))
        self.assertEqual(parsed["container"], "launchClosure")
        self.assertEqual(parsed["attribute_count"], 3)
        main = parsed["attributes"][0]["resolved_target"]
        self.assertEqual(main, {"kind": "image", "image_num": 5, "offset": 0x1234})
        self.assertIn("left opaque", parsed["attributes"][2]["note"])

    def test_decodes_all_resolved_target_tags(self):
        self.assertEqual(decode_resolved_symbol_target(0), {"kind": "rebase"})
        shared = (((1 << 62) - 4) << 2) | 1
        self.assertEqual(decode_resolved_symbol_target(shared),
                         {"kind": "shared_cache", "offset": -4})
        image = (((1 << 40) - 8) << 24) | (7 << 2) | 2
        self.assertEqual(decode_resolved_symbol_target(image),
                         {"kind": "image", "image_num": 7, "offset": -8})
        absolute = (((1 << 62) - 1) << 2) | 3
        self.assertEqual(decode_resolved_symbol_target(absolute),
                         {"kind": "absolute", "value": -1})

    def test_rejects_wrong_outer_type(self):
        with self.assertRaisesRegex(ClosureFormatError, "expected launchClosure"):
            parse_launch_closure(typed(3, b"\0" * 4))

    def test_rejects_outer_length_mismatch(self):
        with self.assertRaisesRegex(ClosureFormatError, "actual length"):
            parse_launch_closure(struct.pack("<I", (8 << 8) | 1) + b"\0" * 4)

    def test_rejects_truncated_child_header(self):
        with self.assertRaisesRegex(ClosureFormatError, "truncated TypedBytes header"):
            parse_launch_closure(struct.pack("<I", (4 << 8) | 1) + b"\x01\x00")

    def test_rejects_child_payload_overrun(self):
        with self.assertRaisesRegex(ClosureFormatError, "extends past"):
            parse_launch_closure(struct.pack("<I", (4 << 8) | 1) +
                                 struct.pack("<I", (8 << 8) | 7))

    def test_rejects_unaligned_payload_length(self):
        with self.assertRaisesRegex(ClosureFormatError, "not 4-byte aligned"):
            parse_launch_closure(struct.pack("<I", (4 << 8) | 1) +
                                 struct.pack("<I", (3 << 8) | 7) + b"abc" + b"x")

    def test_rejects_duplicate_singleton_attribute(self):
        with self.assertRaisesRegex(ClosureFormatError, "duplicate singleton"):
            parse_launch_closure(closure(
                typed(40, struct.pack("<Q", 0)),
                typed(40, struct.pack("<Q", 0)),
            ))

    def test_rejects_bad_main_entry_size(self):
        with self.assertRaisesRegex(ClosureFormatError, "must be 8 bytes"):
            parse_launch_closure(closure(typed(40, b"\0" * 4)))

    def test_rejects_nonzero_rebase_reserved_bits(self):
        with self.assertRaisesRegex(ClosureFormatError, "reserved bits"):
            decode_resolved_symbol_target(4)

    def test_rejects_non_bytes_input(self):
        with self.assertRaisesRegex(TypeError, "must be bytes"):
            parse_launch_closure(bytearray())


if __name__ == "__main__":
    unittest.main()
