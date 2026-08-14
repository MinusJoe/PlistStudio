"""Query ipsw.me for iOS versions and build numbers of a given device."""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

IPSW_DEVICE_URL = "https://api.ipsw.me/v4/device/{identifier}"
IPSW_DEVICES_URL = "https://api.ipsw.me/v4/devices"
USER_AGENT = "ais-backup-downgrade/1.0"


@dataclass(frozen=True)
class Firmware:
    version: str
    buildid: str
    releasedate: str
    signed: bool
    identifier: str

    @property
    def label(self) -> str:
        date = self.releasedate[:10] if self.releasedate else "-"
        sign = "仍可验证" if self.signed else ""
        extra = f"  {sign}" if sign else ""
        return f"iOS {self.version}    Build {self.buildid}    {date}{extra}"


def parse_version(text: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in str(text or "").strip().split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) if parts else (0,)


def version_lt(left: str, right: str) -> bool:
    a, b = parse_version(left), parse_version(right)
    width = max(len(a), len(b))
    a += (0,) * (width - len(a))
    b += (0,) * (width - len(b))
    return a < b


def _http_get_json(url: str, timeout: int = 25) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    context = ssl.create_default_context()
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        payload = response.read().decode("utf-8")
    return json.loads(payload)


def fetch_device_firmwares(identifier: str) -> tuple[str, list[Firmware]]:
    identifier = (identifier or "").strip()
    if not identifier:
        raise ValueError("备份里没有设备型号（Product Type），无法按机型查询。")

    url = IPSW_DEVICE_URL.format(identifier=urllib.parse.quote(identifier))
    data = _http_get_json(url)
    if not isinstance(data, dict):
        raise RuntimeError("版本接口返回格式异常。")

    name = str(data.get("name") or identifier)
    items: list[Firmware] = []
    seen: set[tuple[str, str]] = set()
    for raw in data.get("firmwares") or []:
        if not isinstance(raw, dict):
            continue
        version = str(raw.get("version") or "").strip()
        buildid = str(raw.get("buildid") or "").strip()
        if not version or not buildid:
            continue
        key = (version, buildid)
        if key in seen:
            continue
        seen.add(key)
        releasedate = str(raw.get("releasedate") or "")
        items.append(
            Firmware(
                version=version,
                buildid=buildid,
                releasedate=releasedate,
                signed=bool(raw.get("signed")),
                identifier=str(raw.get("identifier") or identifier),
            )
        )
    items.sort(key=lambda item: (parse_version(item.version), item.buildid), reverse=True)
    return name, items


def lower_firmwares(items: Iterable[Firmware], current_version: str) -> list[Firmware]:
    current = (current_version or "").strip()
    if not current:
        return list(items)
    return [item for item in items if version_lt(item.version, current)]


def format_release_date(value: str) -> str:
    if not value:
        return "-"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except ValueError:
        return value[:10]
