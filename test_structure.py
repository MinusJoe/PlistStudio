"""Exercise outline indexing and edits without creating a window."""
import unittest

from plist_codec import PlistError, parse
from structure import change, index, utf16len


SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>中文🌟</key>
    <!-- 说明 👁 -->
    <array>
        <string>零😄</string>
        <dict>
            <key>嵌套 &amp; 键</key><!-- 📌 --><integer>0x2a</integer>
            <key/><false/>
        </dict>
        <array />
    </array>
    <key>尾</key>
    <string><![CDATA[<key>这不是键</key>]]></string>
</dict>
</plist>
"""


def nodes(text):
    entries = index(text.encode(), parse(text))
    by_path = {n.path(): n for n in entries}
    if len(entries) != len(by_path):
        raise AssertionError("Multiple outline rows at one path")
    return by_path


def edit(text, path, operation, **options):
    """Apply offsets as UTF-8 slices and as Qt UTF-16 positions. The results must agree."""
    raw = text.encode()
    start, end, replacement = change(raw, nodes(text)[path], operation, **options)
    result = (raw[:start] + replacement.encode() + raw[end:]).decode()
    qt = text.encode("utf-16-le")
    a = utf16len(raw[:start].decode()) * 2
    b = a + utf16len(raw[start:end].decode()) * 2
    applied = (qt[:a] + replacement.encode("utf-16-le") + qt[b:]).decode("utf-16-le")
    if applied != result:
        raise AssertionError("Byte spans differ from Qt cursor positions")
    parse(result)
    return result


class StructureTests(unittest.TestCase):
    def test_nested_index_lines_and_spans(self):
        tree = nodes(SAMPLE)
        first = ("中文🌟",)
        self.assertEqual(list(tree), [(), first, first + (0,), first + (1,),
                                      first + (1, "嵌套 & 键"), first + (1, ""),
                                      first + (2,), ("尾",)])
        self.assertEqual(tree[()].title, "Root")
        self.assertEqual(tree[first].line, 5)
        self.assertEqual(tree[first + (0,)].title, "[0]")
        raw = SAMPLE.encode()
        node = tree[first + (1, "嵌套 & 键")]
        self.assertIs(node.parent, tree[first + (1,)])
        self.assertEqual(node.line, 10)
        self.assertEqual(node.value, 42)
        self.assertEqual(raw[slice(*node.key_span)].decode(), "<key>嵌套 &amp; 键</key>")
        self.assertEqual(raw[node.start:node.end], b"<integer>0x2a</integer>")
        self.assertEqual(raw[node.close:node.end], b"</integer>")
        self.assertEqual(tree[("尾",)].text, "<key>这不是键</key>")
        self.assertEqual(utf16len("中文🌟"), 4)

    def test_rename_and_retype_one_leaf(self):
        result = edit(SAMPLE, ("中文🌟", 1, "嵌套 & 键"), "edit",
                      key="新键<&>🦉", tag="string", value="\r第一行\n第二行<&>🫧\u2029")
        before = "<key>嵌套 &amp; 键</key><!-- 📌 --><integer>0x2a</integer>"
        after = ("<key>新键&lt;&amp;&gt;🦉</key><!-- 📌 -->"
                 "<string>&#13;第一行\n第二行&lt;&amp;&gt;🫧&#8233;</string>")
        self.assertEqual(result, SAMPLE.replace(before, after))
        self.assertEqual(parse(result)["中文🌟"][1]["新键<&>🦉"], "\r第一行\n第二行<&>🫧\u2029")

    def test_rename_container_keeps_children_and_comments(self):
        result = edit(SAMPLE, ("中文🌟",), "edit", key="改名☕", tag="array")
        self.assertEqual(result, SAMPLE.replace("中文🌟", "改名☕"))
        self.assertEqual(nodes(result)[("改名☕", 1, "嵌套 & 键")].value, 42)

    def test_unchanged_scalar_keeps_original_spelling(self):
        for path in [("中文🌟", 1, "嵌套 & 键"), ("中文🌟", 1, ""), ("尾",)]:
            with self.subTest(path=path):
                n = nodes(SAMPLE)[path]
                self.assertEqual(edit(SAMPLE, path, "edit", key=n.key, tag=n.tag, value=n.text), SAMPLE)

    def test_empty_key_and_self_closing_value(self):
        path = ("中文🌟", 1, "")
        n = nodes(SAMPLE)[path]
        self.assertEqual(n.close, n.end)
        self.assertEqual(SAMPLE.encode()[slice(*n.key_span)], b"<key/>")
        result = edit(SAMPLE, path, "edit", key="状态", tag="true")
        self.assertEqual(result, SAMPLE.replace("<key/><false/>", "<key>状态</key><true/>"))

    def test_insert_into_empty_containers(self):
        for token in ("<dict/>", "<dict />", "<dict></dict>", "<dict>\n  </dict>"):
            with self.subTest(token=token):
                result = edit(f"<plist>{token}</plist>", (), "add", key="数字", tag="integer", value="9")
                self.assertEqual(parse(result), {"数字": 9})
        for token in ("<array/>", "<array />", "<array></array>", "<array>\n  </array>"):
            with self.subTest(token=token):
                result = edit(f"<plist>{token}</plist>", (), "add", tag="false")
                self.assertEqual(parse(result), [False])

    def test_add_nested_elements_and_trailing_comment(self):
        text = SAMPLE.replace("<array />", "<array><!-- 空列表🍐 -->  </array>")
        result = edit(text, ("中文🌟", 2), "add", tag="dict")
        result = edit(result, ("中文🌟", 2, 0), "add", key="🍏", tag="data", value="YWJj")
        result = edit(result, ("中文🌟", 2), "add", tag="true")
        self.assertEqual(parse(result)["中文🌟"][2], [{"🍏": b"abc"}, True])
        self.assertEqual(result.count("<!-- 空列表🍐 -->"), 1)
        self.assertIn("<!-- 📌 -->", result)
        self.assertIn("<string><![CDATA[<key>这不是键</key>]]></string>", result)

    def test_delete_array_element_renumbers_siblings(self):
        result = edit(SAMPLE, ("中文🌟", 1), "delete")
        tree = nodes(result)
        self.assertEqual(tree[("中文🌟",)].value, ["零😄", []])
        self.assertEqual(tree[("中文🌟", 1)].tag, "array")
        self.assertNotIn(("中文🌟", 2), tree)
        self.assertNotIn("0x2a", result)
        self.assertIn("<!-- 说明 👁 -->", result)

    def test_delete_key_value_pair(self):
        result = edit(SAMPLE, ("中文🌟", 1, ""), "delete")
        self.assertEqual(result, SAMPLE.replace("            <key/><false/>\n", ""))
        inline = "<plist><dict><key>甲</key><true/><!-- 乙 --><key>乙</key><false/></dict></plist>"
        result = edit(inline, ("甲",), "delete")
        self.assertEqual(result, inline.replace("<key>甲</key><true/>", ""))

    def test_root_scalar_and_forbidden_actions(self):
        text = "<plist><string>测试🟢</string></plist>"
        self.assertEqual(edit(text, (), "edit", tag="true"), "<plist><true/></plist>")
        for action in ["delete", "add"]:
            with self.subTest(action=action), self.assertRaises(PlistError):
                edit(text, (), action, tag="string", value="不可插入")

    def test_invalid_changes_fail_before_commit(self):
        with self.assertRaisesRegex(PlistError, "重复"):
            edit(SAMPLE, ("中文🌟",), "edit", key="尾", tag="array")
        with self.assertRaisesRegex(PlistError, "整数"):
            edit(SAMPLE, ("中文🌟", 0), "edit", tag="integer", value="abc")

    def test_deep_index_stops_before_large_tree_is_displayed(self):
        text = "<plist>" + "<array>" * 200 + "<true/>" + "</array>" * 200 + "</plist>"
        with self.assertRaises(OverflowError):
            nodes(text)


if __name__ == "__main__":
    unittest.main()
