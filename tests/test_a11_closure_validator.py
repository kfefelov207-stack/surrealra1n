import unittest

from tools.a11_closure_validator import Descriptor, ValidationError, validate_descriptors


class DescriptorValidatorTests(unittest.TestCase):
    def test_accepts_raw_bytes(self):
        self.assertEqual(validate_descriptors([
            Descriptor(offset=0, size=16, kind="raw_data")
        ], pool_size=32), [])

    def test_accepts_ordinary_closure_reference_as_unverified_candidate(self):
        warnings = validate_descriptors([{
            "offset": 8, "size": 8, "kind": "closure_object_ref",
            "fixup": "bind", "alignment": 8, "target": "object-B",
        }], pool_size=32)
        self.assertEqual(len(warnings), 1)
        self.assertIn("runtime ABI/cache mapping is unverified", warnings[0])

    def test_rejects_pac_key(self):
        with self.assertRaisesRegex(ValidationError, "PAC key"):
            validate_descriptors([{
                "offset": 0, "size": 8, "kind": "closure_object_ref",
                "fixup": "bind", "alignment": 8, "pac_key": "DA", "target": "x",
            }], pool_size=32)

    def test_rejects_authenticated_fixup(self):
        with self.assertRaisesRegex(ValidationError, "authenticated fixups"):
            validate_descriptors([{
                "offset": 0, "size": 8, "kind": "closure_object_ref",
                "fixup": "auth_bind", "alignment": 8, "target": "x",
            }], pool_size=32)

    def test_rejects_unverified_semantic_pointer_kinds(self):
        for kind in ("selector_ref", "objc_class", "imp", "code_pointer", "invocation_internal"):
            with self.subTest(kind=kind):
                with self.assertRaisesRegex(ValidationError, "not approved"):
                    validate_descriptors([{
                        "offset": 0, "size": 8, "kind": kind,
                        "fixup": "bind", "alignment": 8, "target": "x",
                    }], pool_size=32)

    def test_rejects_overlap(self):
        with self.assertRaisesRegex(ValidationError, "overlap"):
            validate_descriptors([
                {"offset": 0, "size": 8, "kind": "raw_data"},
                {"offset": 4, "size": 4, "kind": "raw_data"},
            ], pool_size=32)

    def test_rejects_out_of_bounds(self):
        with self.assertRaisesRegex(ValidationError, "exceeds pool_size"):
            validate_descriptors([
                {"offset": 28, "size": 8, "kind": "raw_data"}
            ], pool_size=32)

    def test_rejects_bad_alignment(self):
        with self.assertRaisesRegex(ValidationError, "8-byte aligned"):
            validate_descriptors([{
                "offset": 4, "size": 8, "kind": "closure_object_ref",
                "fixup": "bind", "alignment": 4, "target": "x",
            }], pool_size=32)

    def test_rejects_bool_as_integer(self):
        with self.assertRaisesRegex(ValidationError, "offset must be an integer"):
            validate_descriptors([{
                "offset": True, "size": 8, "kind": "raw_data"
            }], pool_size=32)

    def test_rejects_unknown_keys_and_kinds(self):
        with self.assertRaisesRegex(ValidationError, "unknown descriptor keys"):
            validate_descriptors([{
                "offset": 0, "size": 4, "kind": "raw_data", "surprise": 1
            }], pool_size=32)
        with self.assertRaisesRegex(ValidationError, "unknown field kind"):
            validate_descriptors([{
                "offset": 0, "size": 4, "kind": "magic_pointer"
            }], pool_size=32)

    def test_rejects_non_string_kind_and_fixup(self):
        for field, value in (("kind", []), ("fixup", {})):
            with self.subTest(field=field):
                descriptor = {"offset": 0, "size": 8, "kind": "raw_data"}
                descriptor[field] = value
                with self.assertRaisesRegex(ValidationError, field + " must be a string"):
                    validate_descriptors([descriptor], pool_size=32)

    def test_rejects_non_string_pac_key_and_target(self):
        for field, value in (("pac_key", []), ("target", {})):
            with self.subTest(field=field):
                descriptor = {
                    "offset": 0, "size": 8, "kind": "closure_object_ref",
                    "fixup": "bind", "alignment": 8, "target": "object",
                }
                descriptor[field] = value
                with self.assertRaisesRegex(ValidationError, field + " must be"):
                    validate_descriptors([descriptor], pool_size=32)

    def test_rejects_non_list_descriptors(self):
        with self.assertRaisesRegex(ValidationError, "descriptors must be a list"):
            validate_descriptors({}, pool_size=32)


if __name__ == "__main__":
    unittest.main()
