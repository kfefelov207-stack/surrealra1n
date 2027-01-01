import struct
import unittest

from tools.dyld_closure_reader import (
    ClosureFormatError,
    decode_resolved_symbol_target,
    decode_selector_fixup_chains,
    parse_image_array,
    parse_launch_closure,
)


def typed(record_type, payload):
    payload += b"\0" * ((-len(payload)) & 3)
    return struct.pack("<I", (len(payload) << 8) | record_type) + payload


def closure(*attributes):
    payload = b"".join(attributes)
    return typed(1, payload)


def image(image_num, path="/usr/lib/libExample.dylib", dependents=()):
    flags = image_num | (1 << 30) | (1 << 31)
    attrs = [
        typed(7, struct.pack("<Q", flags)),
        typed(8, struct.pack("<I", 0x12345678) + path.encode() + b"\0"),
    ]
    if dependents:
        packed = [((kind & 3) << 30) | (num & 0x3FFFFFFF) for num, kind in dependents]
        attrs.append(typed(15, struct.pack("<" + "I" * len(packed), *packed)))
    return typed(3, b"".join(attrs))


def image_array(images, first_image_num=0x2000, has_roots=False):
    table_end = 8 + 4 * len(images)
    offsets = []
    cursor = table_end
    for record in images:
        offsets.append(cursor)
        cursor += len(record)
    count_word = len(images) | (0x80000000 if has_roots else 0)
    payload = struct.pack("<II", first_image_num, count_word)
    if offsets:
        payload += struct.pack("<" + "I" * len(offsets), *offsets)
    payload += b"".join(images)
    return typed(2, payload)


class DyldClosureReaderTests(unittest.TestCase):
    def test_reads_launch_closure_and_main_entry_image_target(self):
        raw_target = (5 << 2) | (0x1234 << 24) | 2
        parsed = parse_launch_closure(closure(
            typed(40, struct.pack("<Q", raw_target)),
            typed(36, struct.pack("<I", 5)),
            image_array([image(0x2000)]),
        ))
        self.assertEqual(parsed["container"], "launchClosure")
        self.assertEqual(parsed["attribute_count"], 3)
        main = parsed["attributes"][0]["resolved_target"]
        self.assertEqual(main, {"kind": "image", "image_num": 5, "offset": 0x1234})
        array = parsed["attributes"][2]["decoded"]
        self.assertEqual(array["image_count"], 1)
        self.assertEqual(array["images"][0]["paths"][0]["path"], "/usr/lib/libExample.dylib")

    def test_decodes_all_resolved_target_tags(self):
        self.assertEqual(decode_resolved_symbol_target(0), {"kind": "rebase"})
        shared = (((1 << 62) - 4) << 2) | 1
        self.assertEqual(decode_resolved_symbol_target(shared),
                         {"kind": "shared_cache", "offset": -4})
        image_target = (((1 << 40) - 8) << 24) | (7 << 2) | 2
        self.assertEqual(decode_resolved_symbol_target(image_target),
                         {"kind": "image", "image_num": 7, "offset": -8})
        absolute = (((1 << 62) - 1) << 2) | 3
        self.assertEqual(decode_resolved_symbol_target(absolute),
                         {"kind": "absolute", "value": -1})

    def test_reads_dependents_and_link_kind(self):
        parsed = parse_image_array(
            image_array([image(0x2000, dependents=[(0x2001, 1), (0x2002, 3)])])[4:],
            0, len(image_array([image(0x2000, dependents=[(0x2001, 1), (0x2002, 3)])])[4:])
        )
        self.assertEqual(parsed["images"][0]["dependents"], [
            {"image_num": 0x2001, "link_kind": 1},
            {"image_num": 0x2002, "link_kind": 3},
        ])

    def test_roots_array_uses_image_numbers_from_flags(self):
        record = image(0x1001)
        raw = image_array([record], first_image_num=0, has_roots=True)
        parsed = parse_image_array(raw[4:], 0, len(raw) - 4)
        self.assertTrue(parsed["has_roots"])
        self.assertEqual(parsed["images"][0]["image_num"], 0x1001)

    def test_rejects_non_roots_image_number_mismatch(self):
        raw = image_array([image(0x2001)], first_image_num=0x2000)
        with self.assertRaisesRegex(ClosureFormatError, "expected 8192"):
            parse_image_array(raw[4:], 0, len(raw) - 4)

    def test_rejects_offset_table_overrun(self):
        payload = struct.pack("<II", 0x2000, 2) + struct.pack("<I", 12)
        with self.assertRaisesRegex(ClosureFormatError, "offset table extends"):
            parse_image_array(payload, 0, len(payload))

    def test_rejects_duplicate_offsets(self):
        rec = image(0x2000)
        payload = struct.pack("<II", 0x2000, 2) + struct.pack("<II", 16, 16) + rec
        with self.assertRaisesRegex(ClosureFormatError, "duplicate image offsets"):
            parse_image_array(payload, 0, len(payload))

    def test_rejects_image_offset_inside_table(self):
        payload = struct.pack("<II", 0x2000, 1) + struct.pack("<I", 8)
        with self.assertRaisesRegex(ClosureFormatError, "overlaps header/offset table"):
            parse_image_array(payload, 0, len(payload))

    def test_rejects_image_offset_outside_payload(self):
        payload = struct.pack("<II", 0x2000, 1) + struct.pack("<I", 16)
        with self.assertRaisesRegex(ClosureFormatError, "outside payload"):
            parse_image_array(payload, 0, len(payload))

    def test_rejects_image_without_flags(self):
        raw_image = typed(3, typed(8, struct.pack("<I", 1) + b"/x\0"))
        raw = image_array([raw_image])
        with self.assertRaisesRegex(ClosureFormatError, "missing required imageFlags"):
            parse_image_array(raw[4:], 0, len(raw) - 4)

    def test_rejects_image_without_path(self):
        raw_image = typed(3, typed(7, struct.pack("<Q", 0x2000)))
        raw = image_array([raw_image])
        with self.assertRaisesRegex(ClosureFormatError, "missing required pathWithHash"):
            parse_image_array(raw[4:], 0, len(raw) - 4)

    def test_rejects_non_terminated_path(self):
        raw_image = typed(3, typed(7, struct.pack("<Q", 0x2000)) +
                          typed(8, struct.pack("<I", 1) + b"/bad"))
        raw = image_array([raw_image])
        with self.assertRaisesRegex(ClosureFormatError, "not NUL-terminated"):
            parse_image_array(raw[4:], 0, len(raw) - 4)

    def test_rejects_duplicate_image_numbers(self):
        raw = image_array([image(0x2000), image(0x2000)], has_roots=True)
        with self.assertRaisesRegex(ClosureFormatError, "duplicate image numbers"):
            parse_image_array(raw[4:], 0, len(raw) - 4)

    def test_rejects_duplicate_image_array_attribute(self):
        arr = image_array([image(0x2000)])
        with self.assertRaisesRegex(ClosureFormatError, "duplicate imageArray"):
            parse_launch_closure(closure(arr, arr))

    def test_rejects_wrong_outer_type(self):
        with self.assertRaisesRegex(ClosureFormatError, "expected launchClosure"):
            parse_launch_closure(typed(3, b"\0" * 4))

    def test_rejects_outer_length_mismatch(self):
        with self.assertRaisesRegex(ClosureFormatError, "actual length"):
            parse_launch_closure(struct.pack("<I", (8 << 8) | 1) + b"\0" * 4)

    def test_rejects_child_payload_overrun(self):
        with self.assertRaisesRegex(ClosureFormatError, "extends past"):
            parse_launch_closure(struct.pack("<I", (4 << 8) | 1) +
                                 struct.pack("<I", (8 << 8) | 7))

    def test_rejects_unaligned_outer_payload_length(self):
        with self.assertRaisesRegex(ClosureFormatError, "launchClosure payload is not 4-byte aligned"):
            parse_launch_closure(struct.pack("<I", (2 << 8) | 1) + b"\x00\x00")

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




    def test_decodes_selector_reference_chains(self):
        # First word is the chain start offset. Following words are
        # {index:24, next:7, inSharedCache:1} entries.
        first = 0x1234 | (2 << 24) | (1 << 31)
        terminal = 0x00ABCDEF | (1 << 31)
        attrs = (
            typed(7, struct.pack("<Q", 0x2000 | (1 << 30) | (1 << 46))) +
            typed(8, struct.pack("<I", 1) + b"/objc\0") +
            typed(30, struct.pack("<QQIIII", (0x55 << 2) | 1, 0x888, 0, 3,
                                  0x1000, first) + struct.pack("<I", terminal))
        )
        raw = image_array([typed(3, attrs)])
        got = parse_image_array(raw[4:], 0, len(raw) - 4)["images"][0]["objc_fixups"]
        chain = got["selector_fixup_chains"][0]
        self.assertEqual(chain["start_vm_offset"], 0x1000)
        self.assertEqual(chain["fixups"][0]["selector_index"], 0x1234)
        self.assertEqual(chain["fixups"][0]["vm_offset"], 0x1000)
        self.assertTrue(chain["fixups"][0]["in_shared_cache"])
        self.assertEqual(chain["fixups"][1]["vm_offset"], 0x1008)
        self.assertEqual(chain["fixups"][1]["selector_index"], 0xABCDEF)
        self.assertEqual(chain["fixups"][1]["next_delta_4byte_units"], 0)

    def test_rejects_selector_chain_without_terminal_entry(self):
        attrs = (
            typed(7, struct.pack("<Q", 0x2000 | (1 << 30) | (1 << 46))) +
            typed(8, struct.pack("<I", 1) + b"/objc\0") +
            typed(30, struct.pack("<QQIIII", (0x55 << 2) | 1, 0x888, 0, 2,
                                  0x1000, 0x1234 | (1 << 24)))
        )
        raw = image_array([typed(3, attrs)])
        with self.assertRaisesRegex(ClosureFormatError, "missing a terminal entry"):
            parse_image_array(raw[4:], 0, len(raw) - 4)

    def test_rejects_selector_chain_start_without_entry(self):
        with self.assertRaisesRegex(ClosureFormatError, "no first chain entry"):
            decode_selector_fixup_chains([0x1000])

    def test_rejects_selector_chain_vm_offset_overflow(self):
        with self.assertRaisesRegex(ClosureFormatError, "VM offset overflows uint32"):
            decode_selector_fixup_chains([0xFFFFFFFC, 1 << 24])


    def selector_table_payload(self, image_count=1, capacity=4, occupied=1,
                                mask=3, rounded=4, targets=None):
        images = b"".join(struct.pack("<II", 7 + i, 0x10000 + i * 0x1000)
                          for i in range(image_count))
        if targets is None:
            targets = [0x1234 << 8] + [0xFFFFFFFF] * (capacity - 1)
        header = struct.pack("<6IQ", capacity, occupied, 12, mask, 0xFFFFFFFF,
                             rounded, 0x1122334455667788)
        scramble = b"\0" * (256 * 4)
        tab = b"\0" * rounded
        checks = b"\0" * capacity
        target_bytes = struct.pack("<" + "I" * len(targets), *targets) if targets else b""
        return struct.pack("<I", image_count) + images + header + scramble + tab + checks + target_bytes

    def test_decodes_selector_table_index_to_image_offset(self):
        raw = closure(typed(45, self.selector_table_payload()))
        parsed = parse_launch_closure(raw)
        table = parsed["attributes"][0]["decoded"]
        self.assertEqual(table["capacity"], 4)
        self.assertEqual(table["occupied"], 1)
        self.assertEqual(table["selectors"], [{
            "selector_index": 0,
            "image_index": 0,
            "image_num": 7,
            "image_offset": 0x1234,
            "vm_offset": 0x11234,
            "raw_target": 0x123400,
        }])

    def test_rejects_selector_table_target_with_bad_image_index(self):
        payload = self.selector_table_payload(targets=[0x11234FF] + [0xFFFFFFFF] * 3)
        with self.assertRaisesRegex(ClosureFormatError, "references imageIndex"):
            parse_launch_closure(closure(typed(45, payload)))

    def test_rejects_selector_table_occupied_mismatch(self):
        payload = self.selector_table_payload(occupied=2)
        with self.assertRaisesRegex(ClosureFormatError, "occupied count says"):
            parse_launch_closure(closure(typed(45, payload)))

    def test_rejects_selector_table_bad_rounded_tab_size(self):
        payload = self.selector_table_payload(rounded=8)
        with self.assertRaisesRegex(ClosureFormatError, "roundedTabSize"):
            parse_launch_closure(closure(typed(45, payload)))



    def objc_classopt_fixture(self, names=None, classes=None, duplicates=None):
        names = list(names) if names is not None else [0x100000]
        classes = list(classes) if classes is not None else [0x200000]
        names += [0xFFFFFFFF] * (4 - len(names))
        classes += [0xFFFFFFFF] * (4 - len(classes))
        duplicates = duplicates or []
        header = struct.pack("<6IQ", 4, 1, 12, 3, 0xFFFFFFFF, 4, 0x8877665544332211)
        return (header + b"\0" * 1024 + b"\0" * 4 + b"\0" * 4 +
                struct.pack("<IIII", *names) + struct.pack("<IIII", *classes) +
                struct.pack("<I", len(duplicates)) +
                (struct.pack("<" + "I" * len(duplicates), *duplicates) if duplicates else b""))

    def class_table_fixture(self, cls=None, proto=None):
        img = struct.pack("<III", 7, 0x10000, 0x20000)
        cls = cls if cls is not None else self.objc_classopt_fixture()
        proto = proto if proto is not None else self.objc_classopt_fixture()
        return struct.pack("<III", 24, (24 + len(cls)) if proto else 0, 1) + img + cls + proto

    def test_decodes_class_and_protocol_tables(self):
        got = parse_launch_closure(closure(typed(46, self.class_table_fixture())))
        decoded = got["attributes"][0]["decoded"]
        self.assertEqual(decoded["images"][0]["image_num"], 7)
        self.assertEqual(decoded["tables"][0]["decoded"]["class_targets"][0]["class_offset"], 0x2000)
        self.assertTrue(decoded["tables"][1]["present"])

    def test_decodes_class_duplicate_entries(self):
        duplicate = 0x300000
        target = 0x80000000 | 1
        cls = self.objc_classopt_fixture(classes=[target, 0xFFFFFFFF], duplicates=[duplicate])
        got = parse_launch_closure(closure(typed(46, self.class_table_fixture(cls=cls, proto=b""))))
        decoded = got["attributes"][0]["decoded"]["tables"][0]["decoded"]
        self.assertEqual(decoded["class_targets"][0]["kind"], "duplicates")
        self.assertEqual(decoded["duplicate_targets"][0]["class_offset"], 0x3000)

    def test_rejects_class_table_bad_image_index(self):
        cls = self.objc_classopt_fixture(names=[0x100001, 0xFFFFFFFF])
        with self.assertRaisesRegex(ClosureFormatError, "name target 0 references imageIndex"):
            parse_launch_closure(closure(typed(46, self.class_table_fixture(cls=cls, proto=b""))))

    def test_rejects_class_table_duplicate_range_overrun(self):
        cls = self.objc_classopt_fixture(classes=[0x80000301, 0xFFFFFFFF])
        with self.assertRaisesRegex(ClosureFormatError, "duplicate range"):
            parse_launch_closure(closure(typed(46, self.class_table_fixture(cls=cls, proto=b""))))



    def duplicate_classes_table_fixture(self, targets=None):
        targets = list(targets) if targets is not None else [((7 << 20) | 0x12345)]
        targets += [0xFFFFFFFF] * (4 - len(targets))
        header = struct.pack("<6IQ", 4, 1, 12, 3, 0xFFFFFFFF, 4, 0x1234567890ABCDEF)
        return (header + b"\0" * 1024 + b"\0" * 4 + b"\0" * 4 +
                struct.pack("<IIII", *targets))

    def test_decodes_duplicate_classes_table_targets(self):
        raw_target = (7 << 20) | 0x12345
        parsed = parse_launch_closure(closure(typed(48, self.duplicate_classes_table_fixture([raw_target]))))
        decoded = parsed["attributes"][0]["decoded"]
        self.assertEqual(decoded["entries"][0]["shared_cache_class_opt_index"], 0x12345)
        self.assertEqual(decoded["entries"][0]["shared_cache_class_duplicate_index"], 7)

    def test_rejects_duplicate_classes_table_occupied_mismatch(self):
        payload = bytearray(self.duplicate_classes_table_fixture())
        struct.pack_into("<I", payload, 4, 2)
        with self.assertRaisesRegex(ClosureFormatError, "occupied count says"):
            parse_launch_closure(closure(typed(48, bytes(payload))))

    def test_rejects_duplicate_classes_table_trailing_bytes(self):
        payload = self.duplicate_classes_table_fixture() + b"\0" * 4
        with self.assertRaisesRegex(ClosureFormatError, "do not exactly match"):
            parse_launch_closure(closure(typed(48, payload)))

if __name__ == "__main__":
    unittest.main()
