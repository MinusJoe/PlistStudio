# 爱思备份编辑器 · AisBackupEditor

[English](README.md) | [中文](README.zh-CN.md)

Windows 桌面工具：改写 **爱思助手 / iTunes** 全备份里的版本元数据，让高版本 iOS 备份能被低版本系统接受并尝试恢复。

爱思和 iTunes 会核对备份记录的 iOS 版本。手机系统比备份低时，恢复常被直接拒绝。本工具只改 `Info.plist`、`Manifest.plist` 里的版本字段，**不改备份内容本身**。

> **先复制一份备份再改。** 「验证」不会覆盖原文件，「保存」才会。跨大版本（例如 18 降到 16）即使版本号改对了，数据格式也可能对不上。

## 下载

**[AisBackupEditor 1.0 Windows 版](https://github.com/trilogys/AisBackupEditor/releases/download/v1.0/AisBackupEditor-1.0.exe)** — 双击运行，不用装 Python。

全部版本：[Releases](https://github.com/trilogys/AisBackupEditor/releases)

---

## 会改哪些字段

| 文件 | 写入的字段 | 说明 |
| --- | --- | --- |
| `Info.plist` | `Product Version` / `ProductVersion`，`Build Version` / `BuildVersion` | 恢复工具看到的设备版本 |
| `Manifest.plist` | 根上同名键（**仅当本来就有**） | 根上的 `Version` 是**备份格式版本**，不会改 |
| `Manifest.plist` → `Lockdown` | `ProductVersion`、`BuildVersion` | 爱思 / iTunes 通常查这里 |

不会遍历 `Applications`、`BackupKeyBag`、`iTunes Files` 等大数据块。原来是 XML 就写回 XML，原来是二进制 plist 就写回二进制。

## 不会做什么

- 不会给手机降级系统
- 不会解密、重加密或改备份里的文件内容
- 不会改 `Status.plist`，也不会改备份格式 `Version`
- 不能保证跨大版本一定能恢复成功

---

## 功能

- 打开爱思 / iTunes 全备份目录，读取设备名、型号（Product Type）、当前 iOS、Build
- 把 `Info.plist`、`Manifest.plist` 预览成可读 XML（二进制文件只是显示时转换）
- 一键跳到要改的版本 / Build 行，不用自己搜索
- 按机型向 [ipsw.me](https://ipsw.me) 查询更低的 iOS 版本和对应 Build
- 点低版本列表的一行，自动填入目标版本和 Build
- **先验证、后保存**：没点保存之前，原文件不动
- 改之前先复制 `*.bak-年月日-时分秒`
- 保存失败会从 `.bak` 还原
- Windows 图形界面，可打成双击运行的 exe

---

## 环境

- Windows 10 / 11
- 从源码运行需要 Python 3.10+
- 只有点「查询」时才需要联网（访问 ipsw.me）

---

## 怎么运行

### 现成 exe

到 [Releases](https://github.com/trilogys/AisBackupEditor/releases) 下载 **[AisBackupEditor-1.0.exe](https://github.com/trilogys/AisBackupEditor/releases/download/v1.0/AisBackupEditor-1.0.exe)**，双击即可，不用装 Python。

### 从源码运行

```powershell
python -m pip install -r requirements.txt
python app.py
```

---

## 使用步骤

常见爱思备份目录：

- `%AppData%\i4Tools\Backup`
- `%USERPROFILE%\Documents\AisiHelper\Backup`
- `%USERPROFILE%\Documents\爱思助手备份`

选中的文件夹里要**直接能看到** `Info.plist` 和/或 `Manifest.plist`。如果选的是上一级，且里面只有一份备份，程序会自动进入那一层。

1. **打开备份**：浏览到全备份目录，点 **读取**。
2. 看右侧 **备份信息**：设备名、型号（如 `iPhone14,2`）、当前版本、Build。
3. **低版本列表**：点 **查询**。列表只显示比当前备份**更低**的 iOS，并带 Build 和发布日期。
4. 点其中一行。下方 **版本号**、**Build** 会填好；预览里会显示「当前值 → 将改为」。
5. **预览定位**：点左侧位置，或用 **上一处** / **下一处** 跳到对应字段。
6. 点 **验证**。程序会先复制 `*.bak-…`，再写 `*.tmp-verify` 并校验。此时原文件仍是旧版本。
7. 徽章变成已验证后，再点 **保存**，才会替换真正的 plist。中途改了目标版本，上次验证作废，需要重新验证。
8. 回到爱思助手，**刷新备份列表**，再做 **全恢复**。

---

## 操作提示

### 怎么选对文件夹

- 要选「这一份备份」本身，不要只停在 `Backup` 总目录（除非下面只有一份）。
- 选对时目录大致是这样：

  ```
  某次全备份/
    Info.plist
    Manifest.plist
    Status.plist
    Manifest.db
    ...
  ```

- iTunes / 访达备份在 `%AppData%\Apple Computer\MobileSync\Backup`，文件夹名是一串哈希。里面有上述 plist 也可以打开。

### 目标版本怎么选

- 尽量选**接近**手机当前系统的版本。18.6 改成 18.5 比 18 改成 16 稳得多。
- 版本号和 Build **必须来自同一行**。Build 对不上，爱思仍可能拒绝。
- 列表里的「仍可验证」只表示苹果还在签名该 IPSW，**不代表**这份备份一定能恢复。
- 「查询」失败时先看网络 / 代理，或到 [ipsw.me](https://ipsw.me) 查到版本和 Build 后手动填写。

### 验证和保存

- 必须先 **验证**。没通过之前 **保存** 是灰的。
- 验证通过后，备份信息里看到的仍是**原来的** iOS，这是正常的。
- 验证成功后再改版本号或 Build，上次结果作废，要重新验证。
- 恢复成功之前，请留着 `*.bak-*`。若要撤销保存：把 bak 复制回原文件名（去掉 `.bak-时间戳` 后缀）。
- `*.tmp-verify` 是临时文件。保存成功或验证失败后会被清掉。

### 预览

- `Manifest.plist` 经常是二进制，记事本打不开。预览区显示的是方便阅读的 XML；保存时仍按原格式写回。
- 位置列表只盯版本 / Build 字段。`Applications` 下面的 App 版本故意不改。

### 回爱思恢复

- 改的是全备份，就用 **全备份 / 全恢复**，不要只用相册或单个 App 恢复来验证版本是否被接受。
- 保存后务必刷新备份列表，否则爱思还显示旧版本。
- 加密备份也可以改版本号，但跨大版本更容易失败。
- 若恢复仍提示备份版本过高：到预览里确认 `Lockdown.ProductVersion` 已经变成目标值，再验证并保存一次。

### 安全习惯

- 重要数据请先**整夹复制**一份再改。
- 保存时先关掉爱思助手，避免 plist 被占用。
- 不要同时开两个本程序改同一目录。
- 本工具与爱思助手、Apple、ipsw.me 均无官方关系。

---

## 安全流程

```
读取  →  查询 / 选择目标  →  验证（.bak + 临时文件）  →  保存（替换原文件）
```

| 步骤 | 原文件 | 额外文件 |
| --- | --- | --- |
| 读取 | 不动 | 无 |
| 验证 | 不动 | `Info.plist.bak-…`、`Manifest.plist.bak-…`、`*.tmp-verify` |
| 保存成功 | 已被替换 | `.bak` 保留；临时文件删除 |
| 保存失败 | 从 `.bak` 还原 | 详见日志 |

---

## 限制

- 只改元数据，不会迁移数据库结构、钥匙袋或 App 容器。
- 跨大版本即使字符串改对了，恢复仍可能失败。
- 联网查询需要备份里有型号（Product Type），例如 `iPhone14,2`。
- 目前只有 Windows 界面。

---

## 自己打包 exe

```powershell
.\build.ps1
```

建议用精简参数（避免把用不到的科学计算库打进去，体积可到 200+ MB）：

```powershell
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name AisBackupEditor --collect-data customtkinter --exclude-module numpy --exclude-module matplotlib --exclude-module pandas app.py
```

产物在 `dist\AisBackupEditor.exe`（精简参数大约 18 MB）。

---

## 测试

```powershell
python -m unittest test_patcher.py
```

覆盖版本比较、XML / 二进制 plist 修改、验证不写原文件、保存与 bak 还原、预览定位。

---

## 目录说明

| 文件 | 作用 |
| --- | --- |
| `app.py` | 窗口和操作流程 |
| `ui.py` | 配色、卡片、按钮 |
| `patcher.py` | 读取、验证、保存、bak / 还原 |
| `preview.py` | XML 预览和字段跳转 |
| `versions.py` | ipsw.me 查询和版本比较 |
| `test_patcher.py` | 单元测试 |
| `build.ps1` | 打包单文件 exe |
| `requirements.txt` | `customtkinter`、`pyinstaller` |

---

## 许可证

Apache License 2.0，见 [LICENSE](LICENSE)。

## 免责声明

请自行承担风险。务必保留一份未改过的备份。元数据改成功，不代表爱思或 iTunes 一定能把所有内容恢复回来。
