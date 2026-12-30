"""Strict XML and binary property-list I/O for Plist Studio, with no UI dependencies."""

from __future__ import annotations

import base64
import codecs
import math
import os
import plistlib
import re
import struct
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path
from xml.parsers import expat


class PlistError(ValueError):
    def __init__(self, message: str, line: int | None = None):
        super().__init__(message)
        self.line = line


_ENCODING = re.compile(r"""^(<\?xml\s+[^?]*?\bencoding\s*=\s*["'])[a-zA-Z][\w.-]*(?=["'])""")
_CONTAINERS = {"plist", "dict", "array"}
_VALUES = {"dict", "array", "string", "integer", "real", "true", "false", "date", "data"}
_XML_ERRORS = {
    2: "语法错误", 3: "缺少根元素或结束标签", 4: "含非法字符或标记", 5: "标记未闭合",
    7: "开始与结束标签不匹配", 8: "属性重复", 9: "根元素后有多余内容",
    11: "未定义的实体", 14: "无效的字符引用", 17: "声明必须位于文件开头",
    20: "CDATA 未闭合", 30: "声明格式不正确",
}
_HEADER = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
           '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0">')
_ESCAPES = {ord(c): f"&#{ord(c)};" for c in "\r\u00a0\u2028\u2029"}


def _utf8_text(text: str) -> str:
    text = text.removeprefix("\ufeff")
    match = _ENCODING.match(text)
    if match and text[match.end(1):match.end()].lower() != "utf-8":
        return match[1] + "UTF-8" + text[match.end():]
    return text


def _scalar(tag: str, text: str, line: int):
    if tag in ("key", "string"):
        return text
    s = text.strip(" \t\r\n")
    if tag in ("true", "false"):
        if s:
            raise PlistError(f"<{tag}> 必须为空，请使用 <{tag}/>。", line)
        return tag == "true"
    if tag == "integer":
        try:
            if not re.fullmatch(r"[+-]?(?:[0-9]+|0[xX][0-9a-fA-F]+)", s):
                raise ValueError
            value = int(s, 16 if "x" in s.lower() else 10)
        except ValueError:
            raise PlistError("请输入有效的十进制或十六进制整数。", line) from None
        if not -(1 << 63) <= value < 1 << 64:
            raise PlistError("整数超出了 plist 的 64 位取值范围。", line)
        return value
    if tag == "real":
        if not re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", s):
            raise PlistError("请输入有效的实数。", line)
        value = float(s)
        if not math.isfinite(value) or (value == 0 and re.search("[1-9]", s.lower().split("e")[0])):
            raise PlistError("实数超出了双精度浮点数的取值范围。", line)
        return value
    if tag == "date":
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", s):
                raise ValueError
            return datetime.fromisoformat(s[:-1])
        except ValueError:
            raise PlistError("日期无效，请使用 UTC 格式，如 2026-01-31T14:05:00Z。", line) from None
    # Only XML whitespace is allowed between Base64 characters.
    try:
        return base64.b64decode(re.sub(r"[ \t\r\n]", "", s), validate=True)
    except ValueError:
        raise PlistError("<data> 中的 Base64 数据无效。", line) from None


@dataclass
class _Node:
    tag: str
    line: int
    value: dict | list = field(init=False)
    key: str | None = None

    def __post_init__(self):
        self.value = {} if self.tag == "dict" else []


def _read(text: str, pretty: bool = False, binary: bool = False):
    """Read in one pass. For formatting, split only *between* complete XML values."""
    text = _utf8_text(text)
    try:
        raw = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise PlistError("文本中存在无效的 Unicode 字符。", 1 + text.count("\n", 0, exc.start)) from exc
    parser = expat.ParserCreate("UTF-8")
    stack: list[_Node] = []
    result = None
    zero_sign = None
    lines = []
    offset = depth = 0

    def split(at: int, level: int):
        nonlocal offset, depth
        if pretty:
            fragment = raw[offset:at].strip()
            if fragment:
                indent = b"\t" * depth
                if fragment.startswith(b"<data>") and fragment.endswith(b"</data>") and b"<" not in fragment[6:-7]:
                    data = b"".join(fragment[6:-7].split())
                    if len(data) > 72 or b"\n" in fragment:
                        lines.append(indent + b"<data>")
                        lines.extend(indent + b"\t" + data[i:i+72] for i in range(0, len(data), 72))
                        fragment = b"</data>"
                lines.append(indent + fragment)
            offset, depth = at, level

    def mark(*_):
        if not stack or stack[-1].tag in _CONTAINERS:
            split(parser.CurrentByteIndex, len(stack))
            if pretty and not stack:
                # A leading comment or processing instruction can contain "<!DOCTYPE".
                closing = b"-->" if raw.startswith(b"<!--", offset) else b"?>"
                split(raw.index(closing, offset) + len(closing), 0)

    def declaration(version, _encoding, _standalone):
        if version != "1.0":
            raise PlistError("仅支持 XML 版本 1.0。", 1)

    def doctype(name, _system, _public, internal):
        if name != "plist" or internal:
            raise PlistError("仅允许 plist 文档类型，不支持自定义实体或内部 DTD。", parser.CurrentLineNumber)
        if pretty:
            split(raw.index(b"<!DOCTYPE", offset), 0)

    def entity(*_):
        raise PlistError("禁止引用外部或未定义的 XML 实体。", parser.CurrentLineNumber)

    def start(tag, attrs):
        line = parser.CurrentLineNumber
        if not stack:
            if tag != "plist":
                raise PlistError("根元素必须是 <plist>。", line)
            if attrs.pop("version", "1.0") != "1.0":
                raise PlistError("仅支持 plist 版本 1.0。", line)
        else:
            parent = stack[-1]
            if parent.tag not in _CONTAINERS:
                raise PlistError(f"<{parent.tag}> 不能包含子元素。", line)
            if parent.tag == "plist" and parent.value:
                raise PlistError("<plist> 只能包含一个根值。", line)
            if parent.tag == "dict" and parent.key is None:
                if tag != "key":
                    raise PlistError("字典的每个值之前都需要 <key>。", line)
            elif tag not in _VALUES:
                raise PlistError(f"此处不能使用 <{tag}>，需要有效的 plist 值。", line)
        if attrs:
            raise PlistError(f"<{tag}> 不支持属性 {next(iter(attrs))}。", line)
        split(parser.CurrentByteIndex, len(stack))
        stack.append(_Node(tag, line))

    def chars(data):
        node = stack[-1]
        if node.tag in _CONTAINERS:
            if data.strip(" \t\r\n"):
                raise PlistError(f"<{node.tag}> 内有多余文本。", parser.CurrentLineNumber)
        else:
            node.value.append(data)

    def end(tag):
        nonlocal result, zero_sign
        node = stack.pop()
        if tag in _CONTAINERS:
            split(parser.CurrentByteIndex, len(stack))
            if node.key is not None:
                raise PlistError(f"键“{node.key}”缺少值。", parser.CurrentLineNumber)
            if tag == "plist":
                if not node.value:
                    raise PlistError("<plist> 缺少根值。", node.line)
                result = node.value[0]
                return
            value = node.value
        else:
            value = _scalar(tag, "".join(node.value), node.line)
            # plistlib's binary writer deduplicates equal floats, including 0.0 and -0.0.
            if binary and tag == "real" and value == 0.0:
                sign = math.copysign(1, value)
                if zero_sign is not None and sign != zero_sign:
                    raise PlistError("正零和负零的符号会在二进制写入时合并，请改存 XML。", node.line)
                zero_sign = sign
        parent = stack[-1]
        if tag == "key":
            if value in parent.value:
                raise PlistError(f"字典中有重复的键“{value}”。", node.line)
            parent.key = value
        elif parent.tag == "dict":
            parent.value[parent.key] = value
            parent.key = None
        else:
            parent.value.append(value)

    # Never resolve a DTD from the network or filesystem, including Apple's standard DTD.
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.XmlDeclHandler = declaration
    parser.StartDoctypeDeclHandler = doctype
    parser.ExternalEntityRefHandler = parser.SkippedEntityHandler = entity
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.CharacterDataHandler = chars
    parser.CommentHandler = parser.ProcessingInstructionHandler = mark
    try:
        parser.Parse(raw, True)
    except expat.ExpatError as exc:
        reason = _XML_ERRORS.get(exc.code, "格式不正确")
        raise PlistError(f"XML {reason}（第 {exc.offset + 1} 列）。", exc.lineno) from exc
    finally:
        # Handlers close over the parser. Release the document on each live validation.
        del parser
    if pretty:
        split(len(raw), 0)
        return (b"\n".join(lines) + b"\n").decode("utf-8")
    return result


def parse(text: str):
    return _read(text)


def format_xml(text: str) -> str:
    return _read(text, pretty=True)


class _BinaryDict(dict):
    def __setitem__(self, key, value):
        if not isinstance(key, str) or key in self:
            raise KeyError("二进制 plist 存在非字符串键或重复的键。")
        super().__setitem__(key, value)


def _xml_value(value, seen: set[int]):
    # plistlib's XML writer converts CR and CRLF to LF, even inside strings and keys.
    # Escape those characters explicitly, as well as separators normalized by Qt.
    if isinstance(value, (dict, list)):
        if value and id(value) in seen:
            raise PlistError("文件含共享或循环引用，无法无损转换为 XML。")
        seen.add(id(value))
        tag = "dict" if isinstance(value, dict) else "array"
        if not value:
            yield f"<{tag}/>"
            return
        yield f"<{tag}>"
        if tag == "dict":
            for key, child in value.items():
                yield f"<key>{escape(key, quote=False).translate(_ESCAPES)}</key>"
                yield from _xml_value(child, seen)
        else:
            for child in value:
                yield from _xml_value(child, seen)
        yield f"</{tag}>"
    elif isinstance(value, str):
        yield f"<string>{escape(value, quote=False).translate(_ESCAPES)}</string>"
    elif isinstance(value, bool):
        yield "<true/>" if value else "<false/>"
    elif isinstance(value, int):
        yield f"<integer>{value}</integer>"
    elif isinstance(value, float):
        yield f"<real>{value!r}</real>"
    elif isinstance(value, bytes):
        yield f"<data>{base64.b64encode(value).decode('ascii')}</data>"
    elif isinstance(value, datetime):
        yield f"<date>{value.isoformat()}Z</date>"
    else:
        raise PlistError("文件含无法在 XML 中表示的数据类型。")


def _binary_xml(raw: bytes) -> str:
    # Check the raw timestamps before plistlib can round fractional seconds.
    if not raw.startswith(b"bplist00") or len(raw) < 41:
        raise PlistError("二进制 plist 头无效或版本不受支持。")
    width, ref_size, count, root, table = struct.unpack_from(">6xBBQQQ", raw, len(raw) - 32)
    if not (1 <= width <= 8 and 1 <= ref_size <= 8 and root < count and
            8 < table and table + count * width <= len(raw) - 32):
        raise PlistError("二进制 plist 的索引表无效。")
    for i in range(table, table + count * width, width):
        pos = int.from_bytes(raw[i:i + width], "big")
        if not 8 <= pos < table:
            raise PlistError("二进制 plist 含无效的对象地址。")
        token = raw[pos]
        if token == 0x00 or token >> 4 == 8:
            raise PlistError("此文件包含 UID 或 null，无法无损转换为标准 XML plist。")
        if token == 0x33 and not struct.unpack_from(">d", raw, pos + 1)[0].is_integer():
            raise PlistError("此文件含非整秒日期，转换为标准 XML plist 会损失精度。")
    try:
        value = plistlib.loads(raw, fmt=plistlib.FMT_BINARY, dict_type=_BinaryDict)
        return format_xml(_HEADER + "".join(_xml_value(value, set())) + "</plist>")
    except KeyError as exc:
        raise PlistError(exc.args[0]) from exc
    except PlistError as exc:
        raise PlistError(f"无法无损转换为 XML。{exc}") from exc
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise PlistError("二进制 plist 无效，或含无法无损转换为 XML 的数据。") from exc


def decode(raw: bytes) -> tuple[str, str]:
    """Keep malformed XML editable. Saving and formatting both require validation."""
    if raw.startswith(b"bplist"):
        return _binary_xml(raw), "binary"
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    elif raw.startswith(b"\x00<"):
        encoding = "utf-16-be"
    elif raw.startswith(b"<\x00"):
        encoding = "utf-16-le"
    else:
        encoding = "utf-8-sig"
    try:
        return _utf8_text(raw.decode(encoding)), "xml"
    except UnicodeDecodeError as exc:
        raise PlistError("文件不是受支持的二进制 plist 或 UTF-8 / UTF-16 文本。") from exc


def encode(text: str, kind: str) -> bytes:
    value = _read(text, binary=kind == "binary")
    if kind == "xml":
        return _utf8_text(text).encode("utf-8")
    if kind != "binary":
        raise PlistError("未知的 plist 保存格式。")
    try:
        return plistlib.dumps(value, fmt=plistlib.FMT_BINARY, sort_keys=False)
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        raise PlistError("无法保存为二进制 plist，请检查数据类型和嵌套深度。") from exc


def atomic_write(path: Path, raw: bytes) -> None:
    """Close the temporary file before replacing its sibling, as required by Windows."""
    path = Path(path).resolve()
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".plist-", suffix=".tmp", delete=False)
    try:
        with tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
