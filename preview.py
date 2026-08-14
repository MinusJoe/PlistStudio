"""Turn backup plists into readable XML and locate version fields."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from xml.dom import minidom

import plistlib

from patcher import BUILD_KEYS, PRODUCT_KEYS, load_plist

SKIP_EXPAND = {
    "Applications",
    "BackupKeyBag",
    "iTunes Files",
    "iBooksData2",
}

KEY_RE = re.compile(r"<key>([^<]+)</key>")
STRING_RE = re.compile(r"<string>([^<]*)</string>")
WATCH_KEYS = set(PRODUCT_KEYS + BUILD_KEYS)


@dataclass(frozen=True)
class PlistHit:
    file_name: str
    path: str
    key: str
    value: str
    key_line: int
    value_line: int
    kind: str

    @property
    def label(self) -> str:
        return self.path or self.key


def pretty_xml_from_data(data: dict) -> str:
    raw = plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=False)
    parsed = minidom.parseString(raw)
    pretty = parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    lines = [line for line in pretty.splitlines() if line.strip()]
    return "\n".join(lines) + "\n"


def pretty_xml_from_path(path: Path) -> tuple[str, str]:
    data, fmt = load_plist(path)
    kind = "二进制" if fmt == plistlib.FMT_BINARY else "XML"
    return pretty_xml_from_data(data), kind


def find_version_hits(xml: str, file_name: str) -> list[PlistHit]:
    lines = xml.splitlines()
    path: list[str] = []
    pending_key: str | None = None
    pending_line = 0
    skip_depth = 0
    hits: list[PlistHit] = []

    for index, line in enumerate(lines, start=1):
        stripped = line.strip()

        if skip_depth:
            if "<dict>" in stripped:
                skip_depth += stripped.count("<dict>")
            if "</dict>" in stripped:
                skip_depth -= stripped.count("</dict>")
                if skip_depth <= 0:
                    skip_depth = 0
                    if path:
                        path.pop()
            continue

        key_match = KEY_RE.search(stripped)
        if key_match and stripped.startswith("<key>"):
            pending_key = key_match.group(1)
            pending_line = index
            continue

        if pending_key and ("<dict>" in stripped or stripped == "<dict/>"):
            if pending_key in SKIP_EXPAND:
                if stripped != "<dict/>":
                    skip_depth = 1
                pending_key = None
                continue
            path.append(pending_key)
            pending_key = None
            continue

        if stripped == "</dict>" or stripped.startswith("</dict>"):
            if path:
                path.pop()
            pending_key = None
            continue

        if pending_key and pending_key in WATCH_KEYS:
            string_match = STRING_RE.search(stripped)
            if string_match:
                kind = "version" if pending_key in PRODUCT_KEYS else "build"
                location = ".".join([*path, pending_key])
                hits.append(
                    PlistHit(
                        file_name=file_name,
                        path=location,
                        key=pending_key,
                        value=string_match.group(1),
                        key_line=pending_line,
                        value_line=index,
                        kind=kind,
                    )
                )
                pending_key = None
                continue

        if "<array>" in stripped or stripped.startswith("<true") or stripped.startswith("<false") or stripped.startswith("<integer") or stripped.startswith("<data") or stripped.startswith("<real") or stripped.startswith("<date"):
            pending_key = None

    return hits


def apply_preview_values(xml: str, hits: list[PlistHit], version: str, build: str) -> str:
    lines = xml.splitlines()
    for hit in hits:
        replacement = version if hit.kind == "version" else build
        if not replacement:
            continue
        idx = hit.value_line - 1
        if 0 <= idx < len(lines):
            lines[idx] = STRING_RE.sub(f"<string>{replacement}</string>", lines[idx], count=1)
    return "\n".join(lines) + ("\n" if xml.endswith("\n") else "")


def load_preview_bundle(info_path: Path | None, manifest_path: Path | None) -> dict[str, dict]:
    bundle: dict[str, dict] = {}
    for path in (info_path, manifest_path):
        if not path:
            continue
        xml, kind = pretty_xml_from_path(path)
        hits = find_version_hits(xml, path.name)
        bundle[path.name] = {"xml": xml, "kind": kind, "hits": hits, "path": path}
    return bundle
