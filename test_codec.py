"""Run with python -m unittest test_codec."""

import codecs
import plistlib
import struct
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from plist_codec import PlistError, atomic_write, decode, encode, format_xml, parse


def doc(body: str) -> str:
    return f'<plist version="1.0">\n{body}\n</plist>'


def binary(value) -> bytes:
    return plistlib.dumps(value, fmt=plistlib.FMT_BINARY, sort_keys=False)


class CodecTests(unittest.TestCase):
    def test_round_trip_all_standard_types(self):
        value = {"版本": [True, False, 12, -23, 1.25e-16, "中文 & <Hello> 🪶"],
                 "A": {"": b"", "bytes": bytes(range(256)), "empty": [{}, []]},
                 "B": datetime(2024, 2, 29, 12, 34, 56)}
        for source in [binary(value), plistlib.dumps(value, sort_keys=False)]:
            text, kind = decode(source)
            self.assertEqual(kind, "binary" if source.startswith(b"bplist") else "xml")
            self.assertEqual(parse(text), value)
            self.assertEqual(parse(format_xml(text)), value)
            for target in ("xml", "binary"):
                raw = encode(text, target)
                self.assertEqual(plistlib.loads(raw), value)
                self.assertEqual(list(plistlib.loads(raw)), list(value))
                self.assertEqual(decode(raw)[1], target)

    def test_top_level_values(self):
        for item in [True, False, "", {}, [], -(1 << 63), (1 << 64) - 1, 0.0,
                     " 🌞 ", b"abc", datetime(1, 1, 1), datetime(2000, 3, 1)]:
            with self.subTest(value=item):
                text, _ = decode(binary(item))
                self.assertEqual(parse(text), item)
                self.assertIs(type(parse(text)), type(item))

    def test_binary_keeps_line_breaks_and_unicode(self):
        value = {"\rkey & <>": "a\r\nb\rc\nd\u00a0e\u2028f\u2029g"}
        text, kind = decode(binary(value))
        self.assertNotIn("\r", text)
        self.assertIn("&#13;", text)
        self.assertEqual(plistlib.loads(encode(text, kind)), value)
        self.assertEqual(plistlib.loads(encode(text, "xml")), value)

    def test_preserve_xml_comment_spacing_and_cdata(self):
        text = ('<?xml version="1.0" encoding="UTF-8"?>\n<!-- top -->'
                '<plist version="1.0"><dict>\n<!-- in -->   <key>  K  </key>'
                '<string>  &amp; <!-- xx --> <![CDATA[ x < y ]]>&#13; </string>'
                '</dict></plist><!-- end -->\n')
        self.assertEqual(encode(text, "xml"), text.encode("utf-8"))
        after = format_xml(text)
        self.assertEqual(parse(after), {"  K  ": "  &   x < y \r "})
        self.assertIn("\n\t\t<key>  K  </key>\n", after)
        self.assertIn("<!-- top -->", after)
        self.assertIn("<!-- in -->", after)
        self.assertIn("<!-- xx -->", after)
        self.assertIn("<!-- end -->", after)
        self.assertEqual(after, format_xml(after))

    def test_bom_and_reencoding(self):
        header = "<?xml version='1.0' encoding='UTF-16'?>\n"
        text = header + doc("<string>测试</string>")
        for encoding in ["utf-16", "utf-16-le", "utf-16-be"]:
            xml, kind = decode(text.encode(encoding))
            self.assertIn("encoding='UTF-8'", xml)
            self.assertEqual(plistlib.loads(encode(xml, kind)), "测试")
        self.assertEqual(decode(codecs.BOM_UTF8 + doc("<dict/>").encode()), (doc("<dict/>"), "xml"))

    def test_malformed_xml_opens_but_cannot_be_saved(self):
        text, kind = decode(b"<plist>\n<dict>\n</plist>")
        self.assertEqual(kind, "xml")
        for action in [parse, format_xml, lambda x: encode(x, kind), lambda x: encode(x, "binary")]:
            with self.assertRaises(PlistError) as result:
                action(text)
            self.assertEqual(result.exception.line, 3)

    def test_schema_errors(self):
        for invalid in ['<plist version="2.0"><true/></plist>', "<string>x</string>", "<plist/>",
                        doc("<array/><dict/>"), doc("<key/>"), doc("<dict><true/></dict>"),
                        doc("<dict><key>a</key></dict>"), doc("<array>abc</array>"),
                        doc("<dict><key>a</key><key>b</key></dict>"), doc("<array><key/></array>"),
                        doc("<true>1</true>"), doc("<string><integer>1</integer></string>"),
                        doc('<dict a="1"/>'), doc("<null/>"), doc("<data>???</data>"),
                        doc("<integer>1.0</integer>"), doc("<integer>18446744073709551616</integer>"),
                        doc("<real>1e-900</real>"), doc("<real>1e900</real>"), doc("<real>nan</real>"),
                        doc("<date>2025-02-29T00:00:00Z</date>"), doc("<date>2024-01-01</date>")]:
            with self.subTest(text=invalid), self.assertRaises(PlistError) as result:
                parse(invalid)
            self.assertGreaterEqual(result.exception.line, 1)

    def test_duplicate_key_line(self):
        text = doc("<dict>\n<key>中&amp;</key><true/>\n<key>中&#38;</key><false/>\n</dict>")
        with self.assertRaisesRegex(PlistError, "重复") as result:
            parse(text)
        self.assertEqual(result.exception.line, 4)

    def test_xml_dtd(self):
        self.assertEqual(parse(plistlib.dumps({"x": 1}).decode()), {"x": 1})
        header = '<?xml version="1.0" encoding="utf-8"?>'
        comment = "<!-- <!DOCTYPE test> -->"
        text = header + comment + "<!DOCTYPE plist>" + doc("<true/>")
        self.assertEqual(encode(text, "xml").decode(), text)
        self.assertIn(comment, format_xml(text))
        for text in ['<!DOCTYPE plist [<!ENTITY a "test">]>' + doc("<string>&a;</string>"),
                     '<!DOCTYPE plist SYSTEM "file:///unread.dtd">' + doc("<string>&foo;</string>"),
                     '<?xml version="2.0"?>' + doc("<true/>"),
                     '<!DOCTYPE root>' + doc("<true/>")]:
            with self.assertRaises(PlistError):
                parse(text)

    def test_mixed_signed_zeros(self):
        text = doc("<array><real>0.0</real><real>-0.0</real></array>")
        self.assertEqual(text.encode(), encode(text, "xml"))
        with self.assertRaisesRegex(PlistError, "正零"):
            encode(text, "binary")

    def test_unrepresentable_binary_types(self):
        for v in [None, plistlib.UID(42), datetime(2020, 3, 4, microsecond=1), float("nan"), "\0"]:
            with self.subTest(value=v), self.assertRaises(PlistError):
                decode(binary({"v": v}))
        # plistlib rounds the following sub-microsecond timestamp to 00:00:00.
        raw = bytearray(binary(datetime(2001, 1, 1)))
        struct.pack_into(">d", raw, 9, 1e-12)
        with self.assertRaisesRegex(PlistError, "非整秒"):
            decode(bytes(raw))

    def test_reject_corrupt_binary(self):
        dup = binary({"A": 1, "B": 2}).replace(b"\x51B", b"\x51A")
        cycle = []
        cycle.append(cycle)
        for invalid in [b"bplist00", b"bplist00" + bytes(64), binary([0])[:-1], dup, binary(cycle)]:
            with self.subTest(raw=invalid[:30]), self.assertRaises(PlistError):
                decode(invalid)

    def test_replace_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "中文 文件.plist"
            atomic_write(target, b"old")
            atomic_write(target, b"new")
            self.assertEqual(target.read_bytes(), b"new")
            self.assertEqual(list(Path(tmp).iterdir()), [target])

    def test_failure_leaves_original_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "document.plist"
            target.write_bytes(b"original")
            for failure in ("os.fsync", "os.replace"):
                with patch(failure, side_effect=OSError("simulated failure")), self.assertRaises(OSError):
                    atomic_write(target, b"replacement")
                self.assertEqual(target.read_bytes(), b"original")
                self.assertEqual(list(Path(tmp).iterdir()), [target])


if __name__ == "__main__":
    unittest.main()
