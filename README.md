# AisBackupEditor

[English](README.md) | [中文](README.zh-CN.md)

Windows desktop tool that edits **iOS / i4Tools (爱思助手)** full-backup metadata so a higher-iOS backup can be restored onto a device running a lower iOS.

爱思助手 and iTunes often reject a backup when its recorded iOS version is newer than the phone. This app only spoofs the version fields in `Info.plist` and `Manifest.plist`. It does **not** rewrite the backup payload.

> **Copy the backup folder first.** Verify never overwrites the originals; Save does. Large version gaps (for example iOS 18 → 16) can still fail because app data formats changed.

## Download

**[AisBackupEditor 1.0 for Windows](https://github.com/trilogys/AisBackupEditor/releases/download/v1.0/AisBackupEditor-1.0.exe)** — double-click, no Python required.

All versions: [Releases](https://github.com/trilogys/AisBackupEditor/releases)

---

## What it changes

| File | Fields written | Notes |
| --- | --- | --- |
| `Info.plist` | `Product Version` / `ProductVersion`, `Build Version` / `BuildVersion` | Device-facing version shown by restore tools |
| `Manifest.plist` | Same keys at the root **if they already exist** | Root `Version` is the **backup-format** version and is left alone |
| `Manifest.plist` → `Lockdown` | `ProductVersion`, `BuildVersion` | This is the field 爱思 / iTunes usually checks |

The tool skips walking `Applications`, `BackupKeyBag`, `iTunes Files`, and similar blobs. XML vs binary plist format is preserved.

## What it does not do

- It does not downgrade iOS on the phone.
- It does not decrypt, re-encrypt, or modify backup file contents.
- It does not change `Status.plist` or the backup-format `Version`.
- It cannot guarantee a successful restore across a large iOS gap.

---

## Features

- Open an 爱思 / iTunes full-backup folder and read device name, Product Type, iOS version, and Build
- Preview `Info.plist` and `Manifest.plist` as readable XML (binary plists are converted for display only)
- Jump to the exact version / Build lines — no manual search
- Query [ipsw.me](https://ipsw.me) for lower iOS versions and matching Build numbers for that Product Type
- Click a row in the lower-version list to fill the target fields
- **Verify first, Save second**: originals stay untouched until you confirm
- Timestamped copies `*.bak-YYYYMMDD-HHMMSS` before any write
- On Save failure, restore from those `.bak` files
- Windows GUI (`customtkinter`); can be packed as a double-clickable exe

---

## Requirements

- Windows 10 / 11
- For source: Python 3.10+
- Network access only when you click **查询** (ipsw.me firmware list)

---

## Run

### Prebuilt exe

Download **[AisBackupEditor-1.0.exe](https://github.com/trilogys/AisBackupEditor/releases/download/v1.0/AisBackupEditor-1.0.exe)** from [Releases](https://github.com/trilogys/AisBackupEditor/releases) and double-click. No Python install is required.

### From source

```powershell
python -m pip install -r requirements.txt
python app.py
```

---

## Usage

Typical 爱思 backup path:

- `%AppData%\i4Tools\Backup`
- `%USERPROFILE%\Documents\AisiHelper\Backup`
- `%USERPROFILE%\Documents\爱思助手备份`

The folder you select must **directly** contain `Info.plist` and/or `Manifest.plist`. If you pick a parent folder that has exactly one backup inside, the app will enter that child folder.

1. **打开备份** — Browse to the full-backup directory, then click **读取**.
2. Check **备份信息**: device name, Product Type (for example `iPhone14,2`), current iOS, Build.
3. **低版本列表** — Click **查询**. The list shows versions **lower than** the backup’s current iOS, with Build and release date.
4. Click one row. Target **版本号** and **Build** fill in; the preview shows `current → will become`.
5. **预览定位** — Use the location list or **上一处** / **下一处** to jump to each field.
6. Click **验证**. The app copies originals to `*.bak-…`, writes `*.tmp-verify`, and checks the result. Originals are still unchanged.
7. Only after the badge says verified, click **保存**. That replaces the real plists. Changing the target version invalidates the last verify.
8. In 爱思助手, refresh the backup list, then run a **full restore**.

---

## Operation tips

### Choosing the folder

- Select the backup **itself**, not `Backup` if that folder only contains dated subfolders — unless there is only one child backup.
- A correct folder looks like this:

  ```
  YourBackup/
    Info.plist
    Manifest.plist
    Status.plist
    Manifest.db
    ...
  ```

- iTunes / Finder backups under `%AppData%\Apple Computer\MobileSync\Backup` use hashed folder names. You can still open one if it contains those plists.

### Choosing a target version

- Prefer a version **close** to the phone’s current iOS. 18.6 → 18.5 is much safer than 18 → 16.
- Always take both **version and Build** from the same ipsw.me row. A mismatched Build is a common reason 爱思 still rejects the backup.
- The “仍可验证 / still signed” mark on a firmware only means Apple is still signing that IPSW. It does **not** mean the backup will restore.
- If **查询** fails, check the network / proxy, or type version and Build by hand from [ipsw.me](https://ipsw.me).

### Verify vs Save

- **验证** is mandatory. **保存** stays disabled until verify passes.
- After verify you should still see the **original** iOS in 备份信息. That is expected.
- Editing 版本号 or Build after a successful verify clears the pending result. Verify again.
- Leave the `*.bak-*` files until the restore succeeds. To undo a save, copy the bak over the plist (remove the `.bak-timestamp` suffix).
- `*.tmp-verify` files are temporary. They disappear after a successful save, or after a failed verify.

### Preview

- `Manifest.plist` is often binary. Notepad cannot open it. The preview is XML for reading only; Save writes the original format back.
- The location list only tracks Product / Build version keys. App versions under `Applications` are ignored on purpose.

### Restore in 爱思

- Use **全备份 / 全恢复**, not a photo-only or app-only restore, if you edited a full backup.
- Refresh the backup list after Save. 爱思 caches the old version until refresh.
- Encrypted backups: the version fields can still be patched, but a large version gap is more likely to fail.
- If restore still says the backup is too new, confirm `Lockdown.ProductVersion` in the preview jumped to the target, then verify + save again.

### Safety

- Work on a **copy** of the backup folder when the data matters.
- Close 爱思助手 while saving, so it does not lock the plists.
- Do not run two copies of this app against the same folder.
- This is unofficial software and is not affiliated with 爱思助手, Apple, or ipsw.me.

---

## Safety model

```
读取  →  查询 / 选择目标  →  验证（.bak + 临时文件）  →  保存（替换原文件）
```

| Step | Originals | Extra files |
| --- | --- | --- |
| 读取 | unchanged | none |
| 验证 | unchanged | `Info.plist.bak-…`, `Manifest.plist.bak-…`, `*.tmp-verify` |
| 保存 success | replaced | `.bak` kept; temps removed |
| 保存 failure | restored from `.bak` | see the log |

---

## Limitations

- Metadata spoof only. Database schemas, keybags, and app containers are not migrated.
- Crossing major iOS versions often fails even when the version string looks correct.
- Needs `Product Type` in the backup to query ipsw.me (for example `iPhone14,2`).
- Windows GUI only.

---

## Build the exe

```powershell
.\build.ps1
```

Recommended slimmer pack (avoids pulling unused scientific stacks into a 200+ MB exe):

```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name AisBackupEditor --collect-data customtkinter --exclude-module numpy --exclude-module matplotlib --exclude-module pandas app.py
```

Output: `dist\AisBackupEditor.exe` (about 18 MB with the slim flags).

---

## Tests

```powershell
python -m unittest test_patcher.py
```

Covers version compare, XML + binary plist patch, verify-does-not-write, save + bak restore, and preview hit locations.

---

## Project layout

| File | Role |
| --- | --- |
| `app.py` | CustomTkinter window and workflow |
| `ui.py` | Theme, cards, buttons |
| `patcher.py` | Inspect, verify, save, bak / restore |
| `preview.py` | Pretty XML + field jump list |
| `versions.py` | ipsw.me client and version compare |
| `test_patcher.py` | Unit tests |
| `build.ps1` | One-file exe pack |
| `requirements.txt` | `customtkinter`, `pyinstaller` |

---

## License

Apache License 2.0. See [LICENSE](LICENSE).

## Disclaimer

Use at your own risk. Always keep an untouched copy of the backup. A successful metadata patch does not mean 爱思 or iTunes will restore every item.
