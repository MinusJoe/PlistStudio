# Plist Studio 1.1.0

Plist Studio 是一款 Windows 桌面属性列表编辑器。左侧显示同目录文件和文档结构，右侧以多标签页编辑 XML。支持二进制 plist、语法高亮、代码折叠、正则替换和深色模式。编辑和校验均在本地进行。

## Windows x64 免安装版

双击 `PlistStudio.exe` 即可运行，无需安装 Python。预编译版本请查看仓库的 **Releases** 页面。也可按下方说明从源码构建。

v1.1.0 的 Windows x64 构建文件大小为 38,935,993 字节。使用 PowerShell 命令 `Get-FileHash .\PlistStudio.exe -Algorithm SHA256` 可核对文件。

~~~text
27C0F3C855EB8A63CB813B022B89B3D1958C9FDCFC6A5AA139BCEEC7433D0DDE
~~~

![Plist Studio 的同目录文件列表、文档结构和 XML 编辑区](docs/Light.png)

[查看深色模式与快速筛选](docs/Dark.png)

## 快速打开同目录文件

- 打开一个 plist，左上方自动列出同一目录中的 .plist、.bplist 文件，忽略扩展名大小写，不扫描子目录。也可以点工具栏的「文件夹」或把文件夹直接拖进窗口。
- 单击文件即可打开。已打开的文件会切换到原标签，未保存的修改会保留，列表中用铅笔图标标识。
- 按 Ctrl+P，输入文件名的一部分，用上下键选择并按 Enter 打开。按 Esc 清空筛选并回到代码区。
- 按住 Ctrl 或 Shift 多选，按 Enter 或点「打开选中」。也可以点「全部打开」或筛选后的「打开匹配项」。
- 目录有变化时列表会自动刷新，也可以按 F5。点击左侧目录名可切换目录。「文件 → 最近的文件夹」可回到最近使用的 10 个目录或清空目录记录。
- 下次启动会恢复上次显示的目录，只列文件名，不自动打开文档。点击列表右上方的 × 可隐藏列表，按 Ctrl+P 可再次调出。文件列表与文档结构之间的分隔线可以拖动。

## 快速使用

1. 选择「文件 → 打开」，也可以把一个或多个文件拖进窗口。想先熟悉界面，可点「帮助 → 打开示例文档」。
2. 在右侧编辑 XML，或在左侧单击项目定位源码。双击项目可编辑键名、类型或内容。选中字典或数组后点「添加」，可新增子项。双击数组项中的容器可展开或折叠它。
3. 状态栏显示校验结果。按 F7 跳到首个错误，修复后再保存。更改可用 Ctrl+Z 撤销。
4. Ctrl+S 按原格式保存。如需转换，在「Plist」菜单选「另存为 XML」或「另存为二进制」，确认文件名和保存类型。

## 常用操作

| 键盘操作 | 功能 |
| --- | --- |
| Ctrl+N / Ctrl+O / Ctrl+W | 新建、打开、关闭标签页 |
| Ctrl+Shift+O / Ctrl+P | 选择文件夹、快速查找同目录的文件 |
| F5 / Ctrl+Alt+2 | 刷新、显示或隐藏文件列表 |
| Ctrl+S / Ctrl+Shift+S / Ctrl+Alt+S | 保存、另存为、保存所有已修改文档 |
| Ctrl+F / Ctrl+H | 查找、替换，支持全词、大小写和正则表达式 |
| F3 / Shift+F3 / Esc | 下一个、上一个、收起查找面板 |
| Ctrl+G / Ctrl+Shift+F / F7 | 跳到行、格式化、校验 |
| Ctrl+D / Ctrl+Shift+L | 复制当前行到下一行、删除当前行 |
| Tab / Shift+Tab | 增加或减少缩进 |
| Alt+0 / Alt+Shift+0 | 折叠、展开所有字典与数组 |
| Ctrl+滚轮 / Ctrl+0 | 缩放、恢复默认字号 |
| Alt+Z / Ctrl+Alt+D / Ctrl+Alt+1 | 自动换行、深色模式、显示或隐藏结构树 |
| 结构树获得焦点后 F2 / Insert / Delete | 编辑、添加、删除 |

## 文件与数据

- 标准字典、数组、字符串、整数、实数、布尔值、UTC 日期及 Base64 数据均可编辑。XML 可读取 UTF-8 和 UTF-16，写出为无 BOM 的 UTF-8。保存时保留文档采用的 CRLF 或 LF 风格。
- 二进制 plist 以 XML 展示，直接保存仍为二进制。二进制重新编码后文件字节可能变化，XML 注释和排版无法存入二进制。含 UID、null、非整秒日期或其他不能无损显示的值时，会拒绝打开并提示原因。
- 损坏的 XML 可以打开修复。校验失败时不会写入。保存前检查同一文件是否被其他程序修改，写入使用同目录临时文件和原子替换。程序不会自动备份旧版本，重要文件建议先另存副本。
- 超过 12,000 个节点或 150 层嵌套的文档只显示代码，仍可编辑。大文件打开前可能出现确认提示。
- 窗口偏好和最近打开的路径保存在 %APPDATA%\PlistStudio\options.ini。可在「文件 → 最近打开」清空记录。不会自动注册文件关联。

## 从源码运行和构建

使用 Python 3.12 x64，在项目根目录打开 PowerShell，依次执行以下命令。

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
~~~

下面的命令会运行测试、生成图标和 Windows 版本资源，并打包到 dist\PlistStudio.exe。

~~~powershell
.\.venv\Scripts\python.exe build.py
~~~

也可单独执行测试。

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -v
~~~

## 项目文件

- main.py 负责窗口、菜单、标签页和保存流程。
- folder.py 负责同目录文件列表、筛选、多选与自动刷新。
- editor.py 实现高亮、行号、缩进、折叠。
- structure.py 实现结构树和对文档指定片段的修改。
- plist_codec.py 处理编解码、校验、格式化和原子保存。
- findbar.py 实现查找与替换。
- theme.py、art.py 提供主题和图标。

## 许可证

项目沿用 [Apache License 2.0](LICENSE)。本项目使用 Python、Qt for Python（PySide6 Essentials 和 Shiboken6 6.10.3）、Qt 6.10.3 和 PyInstaller。第三方许可文本收录于 [licenses](licenses) 目录。可替换依赖后从源码重新构建。相关源码入口为 [Qt](https://code.qt.io/cgit/qt/)、[Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/)、[Python](https://www.python.org/downloads/source/) 和 [PyInstaller](https://pyinstaller.org/)。
