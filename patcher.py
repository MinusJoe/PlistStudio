"""Read and patch iOS / i4Tools backup Info.plist and Manifest.plist."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import plistlib

INFO_NAME = "Info.plist"
MANIFEST_NAME = "Manifest.plist"
STATUS_NAME = "Status.plist"

PRODUCT_KEYS = ("Product Version", "ProductVersion")
BUILD_KEYS = ("Build Version", "BuildVersion")
TYPE_KEYS = ("Product Type", "ProductType")
NAME_KEYS = ("Device Name", "Display Name", "DeviceName")


@dataclass
class BackupInfo:
    root: Path
    info_path: Path | None
    manifest_path: Path | None
    device_name: str
    product_type: str
    product_version: str
    build_version: str
    encrypted: bool
    notes: list[str] = field(default_factory=list)


@dataclass
class VerifyIssue:
    file: str
    location: str
    expected: str
    actual: str

    def text(self) -> str:
        return f"{self.file} / {self.location}：期望 {self.expected!r}，实际 {self.actual!r}"


class VerifyError(RuntimeError):
    def __init__(self, issues: list[VerifyIssue]) -> None:
        self.issues = issues
        super().__init__("校验未通过：\n" + "\n".join(item.text() for item in issues))


def _looks_like_backup(folder: Path) -> bool:
    return (folder / INFO_NAME).is_file() or (folder / MANIFEST_NAME).is_file()


def find_backup_root(selected: Path) -> Path:
    selected = selected.resolve()
    if not selected.exists():
        raise FileNotFoundError(f"路径不存在：{selected}")
    if selected.is_file():
        selected = selected.parent
    if _looks_like_backup(selected):
        return selected

    matches: list[Path] = []
    for child in selected.iterdir():
        if child.is_dir() and _looks_like_backup(child):
            matches.append(child)
        elif child.is_dir():
            for grandchild in child.iterdir():
                if grandchild.is_dir() and _looks_like_backup(grandchild):
                    matches.append(grandchild)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        newest = max(matches, key=lambda path: path.stat().st_mtime)
        return newest
    raise FileNotFoundError(
        "这个文件夹里没有找到 Info.plist / Manifest.plist。\n"
        "请选中爱思「全备份」目录本身（里面能直接看到这两个文件）。"
    )


def load_plist(path: Path) -> tuple[dict[str, Any], Any]:
    raw = path.read_bytes()
    return parse_plist_bytes(raw, path.name)


def parse_plist_bytes(raw: bytes, name: str = "plist") -> tuple[dict[str, Any], Any]:
    fmt = plistlib.FMT_BINARY if raw.startswith(b"bplist") else plistlib.FMT_XML
    data = plistlib.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{name} 不是字典结构的 plist。")
    return data, fmt


def dump_plist(data: dict[str, Any], fmt: Any) -> bytes:
    return plistlib.dumps(data, fmt=fmt, sort_keys=False)


def save_plist(path: Path, data: dict[str, Any], fmt: Any) -> None:
    path.write_bytes(dump_plist(data, fmt))


def _first_str(data: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _set_if_present(data: dict[str, Any], keys: tuple[str, ...], value: str) -> int:
    changed = 0
    for key in keys:
        if key in data and data.get(key) != value:
            data[key] = value
            changed += 1
    return changed


def _ensure_keys(data: dict[str, Any], keys: tuple[str, ...], value: str) -> int:
    """Update existing keys; if none exist, write the first key."""
    present = [key for key in keys if key in data]
    if not present:
        data[keys[0]] = value
        return 1
    changed = 0
    for key in present:
        if data.get(key) != value:
            data[key] = value
            changed += 1
    return changed


def verify_plist_data(
    data: dict[str, Any],
    version: str,
    build: str,
    file_name: str,
    *,
    require_lockdown: bool,
) -> list[VerifyIssue]:
    issues: list[VerifyIssue] = []
    if require_lockdown:
        lock = data.get("Lockdown")
        if not isinstance(lock, dict):
            issues.append(VerifyIssue(file_name, "Lockdown", "字典", "缺失或类型不对"))
            return issues
        if not any(key in lock for key in PRODUCT_KEYS):
            issues.append(VerifyIssue(file_name, "Lockdown.ProductVersion", version, "缺失"))
        for key in PRODUCT_KEYS:
            if key in lock and str(lock.get(key) or "") != version:
                issues.append(VerifyIssue(file_name, f"Lockdown.{key}", version, str(lock.get(key) or "")))
        if build:
            if not any(key in lock for key in BUILD_KEYS):
                issues.append(VerifyIssue(file_name, "Lockdown.BuildVersion", build, "缺失"))
            for key in BUILD_KEYS:
                if key in lock and str(lock.get(key) or "") != build:
                    issues.append(VerifyIssue(file_name, f"Lockdown.{key}", build, str(lock.get(key) or "")))

    for key in PRODUCT_KEYS:
        if key in data and str(data.get(key) or "") != version:
            issues.append(VerifyIssue(file_name, key, version, str(data.get(key) or "")))
    if build:
        for key in BUILD_KEYS:
            if key in data and str(data.get(key) or "") != build:
                issues.append(VerifyIssue(file_name, key, build, str(data.get(key) or "")))

    if file_name == INFO_NAME and not any(key in data for key in PRODUCT_KEYS):
        issues.append(VerifyIssue(file_name, "Product Version", version, "缺失"))
    return issues


def inspect_backup(root: Path) -> BackupInfo:
    root = find_backup_root(root)
    info_path = root / INFO_NAME if (root / INFO_NAME).is_file() else None
    manifest_path = root / MANIFEST_NAME if (root / MANIFEST_NAME).is_file() else None
    notes: list[str] = []

    product_type = ""
    product_version = ""
    build_version = ""
    device_name = root.name
    encrypted = False

    if info_path:
        info, _ = load_plist(info_path)
        device_name = _first_str(info, NAME_KEYS) or device_name
        product_type = _first_str(info, TYPE_KEYS)
        product_version = _first_str(info, PRODUCT_KEYS)
        build_version = _first_str(info, BUILD_KEYS)
    else:
        notes.append("没有 Info.plist，将只改 Manifest.plist。")

    if manifest_path:
        manifest, _ = load_plist(manifest_path)
        lockdown = manifest.get("Lockdown")
        if isinstance(lockdown, dict):
            product_type = product_type or _first_str(lockdown, TYPE_KEYS)
            product_version = product_version or _first_str(lockdown, PRODUCT_KEYS)
            build_version = build_version or _first_str(lockdown, BUILD_KEYS)
        product_version = product_version or _first_str(manifest, PRODUCT_KEYS)
        build_version = build_version or _first_str(manifest, BUILD_KEYS)
        encrypted = bool(manifest.get("IsEncrypted"))
    else:
        notes.append("没有 Manifest.plist，将只改 Info.plist。")

    if encrypted:
        notes.append("这是加密备份：版本号可以改，但跨大版本恢复时部分数据仍可能失败。")

    return BackupInfo(
        root=root,
        info_path=info_path,
        manifest_path=manifest_path,
        device_name=device_name,
        product_type=product_type,
        product_version=product_version,
        build_version=build_version,
        encrypted=encrypted,
        notes=notes,
    )


def _backup_original(path: Path, stamp: str) -> Path:
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    shutil.copy2(path, dest)
    return dest


def _restore(original: Path, backup: Path) -> None:
    shutil.copy2(backup, original)


def _patch_info_data(data: dict[str, Any], version: str, build: str) -> int:
    changed = _ensure_keys(data, PRODUCT_KEYS, version)
    if build:
        changed += _ensure_keys(data, BUILD_KEYS, build)
    return changed


def _patch_manifest_data(data: dict[str, Any], version: str, build: str) -> tuple[int, str]:
    note = ""
    changed = _set_if_present(data, PRODUCT_KEYS, version)
    if build:
        changed += _set_if_present(data, BUILD_KEYS, build)
    lockdown = data.get("Lockdown")
    if isinstance(lockdown, dict):
        changed += _ensure_keys(lockdown, PRODUCT_KEYS, version)
        if build:
            changed += _ensure_keys(lockdown, BUILD_KEYS, build)
    else:
        data["Lockdown"] = {"ProductVersion": version}
        if build:
            data["Lockdown"]["BuildVersion"] = build
        changed += 1
        note = "Manifest.plist 没有 Lockdown，已补上。"
    return changed, note


def _roundtrip_and_verify(
    data: dict[str, Any],
    fmt: Any,
    file_name: str,
    version: str,
    build: str,
    *,
    require_lockdown: bool,
) -> tuple[bytes, dict[str, Any]]:
    raw = dump_plist(data, fmt)
    loaded, loaded_fmt = parse_plist_bytes(raw, file_name)
    if loaded_fmt != fmt:
        raise VerifyError([VerifyIssue(file_name, "plist格式", str(fmt), str(loaded_fmt))])
    issues = verify_plist_data(loaded, version, build, file_name, require_lockdown=require_lockdown)
    if issues:
        raise VerifyError(issues)
    return raw, loaded


def _write_temp_then_verify(
    dest: Path,
    raw: bytes,
    version: str,
    build: str,
    *,
    require_lockdown: bool,
) -> Path:
    temp = dest.with_name(dest.name + ".tmp-verify")
    temp.write_bytes(raw)
    loaded, _ = load_plist(temp)
    issues = verify_plist_data(loaded, version, build, dest.name, require_lockdown=require_lockdown)
    if issues:
        temp.unlink(missing_ok=True)
        raise VerifyError(issues)
    return temp


@dataclass
class PendingPatch:
    root: Path
    version: str
    build: str
    originals: list[tuple[Path, Path]]
    prepared: list[tuple[Path, bytes, bool]]
    temp_paths: list[Path]
    logs: list[str]
    passed: bool = False

    def discard_temps(self) -> None:
        for temp in self.temp_paths:
            temp.unlink(missing_ok=True)
        self.temp_paths = []


def verify_patch(root: Path, version: str, build: str) -> PendingPatch:
    """Backup originals first, then verify patched content. Does not overwrite originals."""
    version = version.strip()
    build = build.strip()
    if not version:
        raise ValueError("目标版本号不能为空。")

    info = inspect_backup(root)
    logs: list[str] = []
    logs.append("开始验证：先备份原文件，再改临时副本并校验。原文件先不动。")
    logs.append(f"备份目录：{info.root}")
    logs.append(f"目标版本：iOS {version}" + (f" / Build {build}" if build else "（未填 Build）"))

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    originals: list[tuple[Path, Path]] = []
    temps: list[Path] = []
    prepared: list[tuple[Path, bytes, bool]] = []

    try:
        if info.info_path:
            copied = _backup_original(info.info_path, stamp)
            originals.append((info.info_path, copied))
            logs.append(f"已备份 {info.info_path.name} → {copied.name}")
        else:
            logs.append("未找到 Info.plist，跳过该文件备份")
        if info.manifest_path:
            copied = _backup_original(info.manifest_path, stamp)
            originals.append((info.manifest_path, copied))
            logs.append(f"已备份 {info.manifest_path.name} → {copied.name}")
        else:
            logs.append("未找到 Manifest.plist，跳过该文件备份")

        if info.info_path:
            data, fmt = load_plist(info.info_path)
            changed = _patch_info_data(data, version, build)
            raw, _ = _roundtrip_and_verify(
                data, fmt, INFO_NAME, version, build, require_lockdown=False
            )
            logs.append(f"{INFO_NAME} 内存修改 {changed} 处，回读校验通过")
            prepared.append((info.info_path, raw, False))

        if info.manifest_path:
            data, fmt = load_plist(info.manifest_path)
            changed, note = _patch_manifest_data(data, version, build)
            if note:
                logs.append(note)
            raw, _ = _roundtrip_and_verify(
                data, fmt, MANIFEST_NAME, version, build, require_lockdown=True
            )
            logs.append(f"{MANIFEST_NAME} 内存修改 {changed} 处，回读校验通过")
            prepared.append((info.manifest_path, raw, True))

        for dest, raw, require_lockdown in prepared:
            temp = _write_temp_then_verify(dest, raw, version, build, require_lockdown=require_lockdown)
            temps.append(temp)
            logs.append(f"{dest.name} 临时文件校验通过：{temp.name}")

        after_info = inspect_backup(info.root)
        logs.append(
            f"原文件仍为：iOS {after_info.product_version or '-'} / Build {after_info.build_version or '-'}"
        )
        logs.append("验证通过。原文件尚未改写，可以点「保存」。")
        return PendingPatch(
            root=info.root,
            version=version,
            build=build,
            originals=originals,
            prepared=prepared,
            temp_paths=temps,
            logs=logs,
            passed=True,
        )
    except Exception as exc:
        for temp in temps:
            temp.unlink(missing_ok=True)
        logs.append("验证未通过，原文件未改。")
        logs.append(str(exc))
        detail = "\n".join(logs)
        raise RuntimeError(detail) from exc


def save_patch(pending: PendingPatch) -> list[str]:
    if not pending or not pending.passed:
        raise RuntimeError("还没有验证通过，不能保存。请先点「验证」。")
    if not pending.prepared:
        raise RuntimeError("没有可保存的修改。")

    logs = list(pending.logs)
    logs.append("开始保存已验证的临时文件。")
    try:
        for dest, raw, require_lockdown in pending.prepared:
            temp = dest.with_name(dest.name + ".tmp-verify")
            if not temp.is_file():
                temp.write_bytes(raw)
                pending.temp_paths.append(temp)
            os.replace(temp, dest)
            loaded, _ = load_plist(dest)
            issues = verify_plist_data(loaded, pending.version, pending.build, dest.name, require_lockdown=require_lockdown)
            if issues:
                raise VerifyError(issues)
            kind = "二进制" if raw.startswith(b"bplist") else "XML"
            logs.append(f"已保存 {dest.name}（{kind}），落盘校验通过")

        after = inspect_backup(pending.root)
        if after.product_version != pending.version:
            raise VerifyError(
                [VerifyIssue("汇总", "Product Version", pending.version, after.product_version or "空")]
            )
        if pending.build and after.build_version != pending.build:
            raise VerifyError(
                [VerifyIssue("汇总", "Build Version", pending.build, after.build_version or "空")]
            )
        logs.append(
            f"保存完成：iOS {after.product_version}"
            + (f" / Build {after.build_version}" if after.build_version else "")
        )
        pending.temp_paths = []
        pending.logs = logs
        return logs
    except Exception as exc:
        pending.discard_temps()
        for dest, backup in pending.originals:
            try:
                _restore(dest, backup)
                logs.append(f"保存失败，已从 {backup.name} 还原 {dest.name}")
            except OSError:
                logs.append(f"还原失败：{dest.name}")
        pending.passed = False
        detail = "\n".join(logs + [str(exc)])
        raise RuntimeError(detail) from exc


def patch_backup(root: Path, version: str, build: str, make_copy: bool = True) -> list[str]:
    pending = verify_patch(root, version, build)
    try:
        return save_patch(pending)
    except Exception:
        pending.discard_temps()
        raise


def common_backup_dirs() -> list[Path]:
    home = Path.home()
    appdata = Path.home() / "AppData" / "Roaming"
    candidates = [
        appdata / "i4Tools" / "Backup",
        home / "Documents" / "AisiHelper" / "Backup",
        home / "Documents" / "爱思助手备份",
        appdata / "Apple Computer" / "MobileSync" / "Backup",
        home / "Apple" / "MobileSync" / "Backup",
    ]
    return [path for path in candidates if path.is_dir()]
