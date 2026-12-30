"""Plist Studio, a standalone tabbed property-list editor."""
from __future__ import annotations
import os
import sys
from pathlib import Path
from hashlib import sha256
import traceback
from PySide6.QtCore import (Qt, QSize, QSettings, QTimer, QEvent, QTranslator,
    QLibraryInfo, QStandardPaths)
from PySide6.QtGui import QAction, QKeySequence, QFont, QTextCursor
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QTabWidget, QTabBar, QToolBar,
    QSplitter, QFileDialog, QMessageBox, QInputDialog, QToolButton, QHBoxLayout, QVBoxLayout,
    QFrame, QLabel, QSizePolicy, QMenu, QLineEdit, QProgressDialog)
from editor import CodeEditor
from findbar import FindBar
from folder import FolderPanel
from plist_codec import PlistError, decode, encode, parse, format_xml, atomic_write
from structure import Outline, source, editable
from art import icon
from theme import apply_theme

VERSION = '1.1.0'
HEADER = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
"""
TEMPLATE = HEADER + '<dict>\n\t\n</dict>\n</plist>\n'
DEMO = HEADER + """<dict>
    <key>DisplayName</key>
    <string>青山笔记</string>
    <key>Version</key>
    <string>1.0.0</string>
    <key>AutoSave</key>
    <true/>
    <key>Preferences</key>
    <dict>
        <key>FontSize</key>
        <integer>14</integer>
        <key>LineSpacing</key>
        <real>1.5</real>
        <key>Theme</key>
        <string>Light</string>
    </dict>
    <key>Tags</key>
    <array>
        <string>工作</string>
        <string>灵感</string>
        <string>旅行</string>
    </array>
    <key>LastEdited</key>
    <date>2026-01-12T08:30:00Z</date>
</dict>
</plist>
"""
FILTERS = {'xml':'XML 属性列表 (*.plist *.xml)', 'binary':'二进制属性列表 (*.plist *.bplist)'}
OPEN_FILTER = '属性列表 (*.plist *.xml *.bplist *.stringsdict *.entitlements *.mobileconfig);;所有文件 (*)'

def format_error(exc):
    return (f'第 {exc.line} 行 · ' if getattr(exc,'line',None) else '') + str(exc)

class Document(CodeEditor):
    def __init__(self, name, text, kind='xml', path=None, original=None):
        super().__init__()
        self.name = name
        self.kind = kind
        self.path = path
        self.digest = sha256(original).digest() if original is not None else None
        self.eol = '\r\n' if '\r\n' in text else '\n'
        self.setPlainText(editable(text))
        self.document().setModified(False)
        self.setAcceptDrops(False)
        self.error = None

    def modified(self):
        return self.document().isModified()

class Studio(QMainWindow):
    def __init__(self, paths=(), settings=None):
        super().__init__()
        if settings is None:
            folder = Path(os.environ.get('APPDATA') or QStandardPaths.writableLocation(QStandardPaths.ConfigLocation))
            settings = QSettings(str(folder/'PlistStudio'/'options.ini'),QSettings.IniFormat)
        self.settings = settings
        self.setWindowIcon(icon('logo'))
        self.setMinimumSize(820,510)
        self.resize(1190,765)
        self.setAcceptDrops(True)
        self.counter = 0
        self.dark = self.settings.value('dark',False,type=bool)
        self.wrap = self.settings.value('wrap',False,type=bool)
        self.font_size = max(8,min(32,self.settings.value('font',11,type=int)))
        self.recent = self.settings.value('recent',[],type=list)
        self.recent_dirs = self.settings.value('recentDirs',[],type=list)
        self.folder_auto = self.settings.value('showFolder',True,type=bool)
        self.actions_map, self.glyphs = {}, {}
        self.timer = QTimer(self,singleShot=True,interval=330)
        self.timer.timeout.connect(self.validate)
        self.feedback = QTimer(self,singleShot=True,interval=3200)
        self.feedback.timeout.connect(self.refresh_status)
        self.tabs = QTabWidget()
        self.tabs.setObjectName('documents')
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(False)
        self.tabs.setElideMode(Qt.ElideMiddle)
        self.tabs.setIconSize(QSize(16,16))
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setSelectionBehaviorOnRemove(QTabBar.SelectPreviousTab)
        self.tabs.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self.tab_context)
        self.tabs.tabBar().tabBarDoubleClicked.connect(lambda idx:self.new() if idx<0 else None)
        self.tabs.tabBar().installEventFilter(self)
        self.tabs.currentChanged.connect(self.switched)
        self.plus = QToolButton()
        self.plus.setToolTip('新建文档  Ctrl+N')
        self.plus.clicked.connect(lambda:self.new())
        self.tabs.setCornerWidget(self.plus)
        self.outline = Outline()
        self.outline.jump.connect(self.jump)
        self.outline.replace.connect(self.revise)
        self.outline.tree.installEventFilter(self)
        self.folder = FolderPanel()
        self.folder.openFiles.connect(self.open_group)
        self.folder.chooseRequested.connect(self.choose_folder)
        self.folder.hideRequested.connect(lambda:self.actions_map['files'].setChecked(False))
        self.folder.focusEditor.connect(lambda:self.editor().setFocus())
        self.side = QSplitter(Qt.Vertical)
        self.side.setHandleWidth(3)
        self.side.setChildrenCollapsible(False)
        self.side.addWidget(self.folder)
        self.side.addWidget(self.outline)
        self.side.setSizes([self.settings.value('folderHeight',255,type=int),370])
        self.folder.hide()
        self.split = QSplitter()
        self.split.setHandleWidth(2)
        self.split.addWidget(self.side)
        self.split.addWidget(self.tabs)
        self.split.setStretchFactor(0,0)
        self.split.setStretchFactor(1,1)
        self.split.setChildrenCollapsible(False)
        self.split.setSizes([self.settings.value('sideWidth',285,type=int),850])
        self.findbar = FindBar(self.editor,self)
        self.findbar.hide()
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        layout.addWidget(self.split,1)
        layout.addWidget(self.findbar)
        self.build_status(layout)
        self.setCentralWidget(central)
        self.build_actions()
        self.set_dark(self.dark)
        self.outline.setVisible(self.actions_map['panel'].isChecked())
        self.sync_side()
        if self.settings.contains('geometry'):
            self.restoreGeometry(self.settings.value('geometry'))
        else:
            screen = self.screen().availableGeometry()
            self.resize(min(1190,screen.width()-60),min(765,screen.height()-70))
        if not paths and self.folder_auto and self.recent_dirs:
            self.open_folder(self.recent_dirs[0],silent=True)
        for path in paths:
            self.open_path(path)
        if not self.editor():
            self.new()

    def editor(self) -> Document | None:
        return self.tabs.currentWidget()

    def editors(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def build_status(self, layout):
        bar = QFrame()
        bar.setObjectName('status')
        bar.setFixedHeight(31)
        row = QHBoxLayout(bar)
        row.setContentsMargins(6,2,7,2)
        row.setSpacing(0)
        self.health = QToolButton()
        self.health.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.health.clicked.connect(self.check)
        self.health.setIconSize(QSize(15,15))
        self.health.setSizePolicy(QSizePolicy.Maximum,QSizePolicy.Fixed)
        row.addWidget(self.health)
        row.addStretch()
        self.position,self.length,self.encoding,self.scale = [QLabel() for _ in range(4)]
        for w in [self.position,self.length,self.scale,self.encoding]:
            row.addWidget(w)
        self.file_kind = QToolButton()
        self.file_kind.setToolTip('另存为 XML 或二进制属性列表')
        self.file_kind.clicked.connect(lambda:self.save_as())
        row.addWidget(self.file_kind)
        layout.addWidget(bar)

    def build_actions(self):
        def action(key, title, shortcut, fn, glyph=None, toggle=None):
            a = QAction(title,self)
            if shortcut:
                a.setShortcuts([QKeySequence(s) for s in shortcut.split('|')])
            if toggle is None:
                a.triggered.connect(lambda checked=False,cb=fn:cb())
            else:
                a.setCheckable(True)
                a.setChecked(toggle)
                a.toggled.connect(fn)
            if glyph:
                self.glyphs[key] = glyph
            a.setToolTip(title.replace('…','') + (('   '+shortcut.split('|')[0]) if shortcut else ''))
            self.actions_map[key] = a
        def edit(method):
            def run():
                e = self.focusWidget()
                if not isinstance(e,QLineEdit):
                    e = self.editor()
                if e:
                    getattr(e,method)()
            return run
        action('new','新建','Ctrl+N',self.new,'new')
        action('open','打开…','Ctrl+O',self.open_files,'open')
        action('folder','打开文件夹…','Ctrl+Shift+O',self.choose_folder,'folder')
        action('quick','快速打开同目录文件','Ctrl+P',self.quick_open)
        action('refresh','刷新文件列表','F5',self.folder.refresh,'refresh')
        action('files','文件列表','Ctrl+Alt+2',self.toggle_folder,None,False)
        action('save','保存','Ctrl+S',self.save,'save')
        action('save_as','另存为…','Ctrl+Shift+S',self.save_as)
        action('all','全部保存','Ctrl+Alt+S',self.save_all,'all')
        action('reload','从磁盘重新载入','',self.reload)
        action('close','关闭标签页','Ctrl+W',lambda:self.close_tab(self.tabs.currentIndex()))
        action('close_all','关闭全部','Ctrl+Shift+W',self.close_all)
        action('quit','退出','Alt+F4',self.close)
        for name,title,hot in [('undo','撤销','Ctrl+Z'),('redo','重做','Ctrl+Y|Ctrl+Shift+Z'),
                               ('cut','剪切','Ctrl+X'),('copy','复制','Ctrl+C'),('paste','粘贴','Ctrl+V'),
                               ('selectAll','全选','Ctrl+A')]:
            action(name,title,hot,edit(name),name if name in ('undo','redo') else None)
        action('duplicate','复制当前行到下一行','Ctrl+D',self.duplicate)
        action('remove','删除当前行','Ctrl+Shift+L',self.remove_line)
        action('find','查找','Ctrl+F',self.findbar.open_panel,'find')
        action('replace','替换','Ctrl+H',lambda:self.findbar.open_panel(True),'replace')
        action('next','查找下一个','F3',self.findbar.step)
        action('prev','查找上一个','Shift+F3',lambda:self.findbar.step(True))
        action('goto','转到行…','Ctrl+G',self.go_to)
        action('format','格式化','Ctrl+Shift+F',self.pretty,'format')
        action('check','校验','F7',self.check,'check')
        action('xml','另存为 XML…','',lambda:self.save_as('xml'))
        action('binary','另存为二进制…','',lambda:self.save_as('binary'))
        action('panel','文档结构','Ctrl+Alt+1',self.set_outline,'panel',self.settings.value('panel',True,type=bool))
        action('wrap','自动换行','Alt+Z',self.set_wrap,'wrap',self.wrap)
        action('dark','深色模式','Ctrl+Alt+D',self.set_dark,'moon',self.dark)
        action('fold','折叠全部','Alt+0',lambda:self.editor().fold_all())
        action('unfold','展开全部','Alt+Shift+0',lambda:self.editor().unfold_all())
        action('larger','放大','Ctrl++|Ctrl+=',lambda:self.zoom(1))
        action('smaller','缩小','Ctrl+-',lambda:self.zoom(-1))
        action('reset','重置字号','Ctrl+0',lambda:self.zoom(0))
        action('demo','打开示例文档','',lambda:self.new(True))
        action('about','关于 Plist Studio','',self.about)
        self.recents = QMenu('最近打开',self)
        self.recents.aboutToShow.connect(self.populate_recent)
        self.folders_menu = QMenu('最近的文件夹',self)
        self.folders_menu.aboutToShow.connect(self.populate_folders)
        for name,keys in [('文件(&F)','new open folder quick recent dirs - save save_as all reload - close close_all - quit'),
                          ('编辑(&E)','undo redo - cut copy paste selectAll - duplicate remove'),
                          ('搜索(&S)','find replace next prev - goto'),
                          ('视图(&V)','files panel refresh - wrap dark - fold unfold - larger smaller reset'),
                          ('Plist(&P)','check format - xml binary'),('帮助(&H)','demo about')]:
            menu = self.menuBar().addMenu(name)
            for key in keys.split():
                if key=='-':
                    menu.addSeparator()
                elif key=='recent':
                    menu.addMenu(self.recents)
                elif key=='dirs':
                    menu.addMenu(self.folders_menu)
                else:
                    menu.addAction(self.actions_map[key])
        bar = QToolBar('常用工具')
        self.tools = bar
        bar.setMovable(False)
        bar.setFloatable(False)
        bar.setIconSize(QSize(18,18))
        bar.setContextMenuPolicy(Qt.PreventContextMenu)
        self.addToolBar(bar)
        for key in 'new open folder save - undo redo - find replace - format check spacer panel wrap dark'.split():
            if key=='-':
                bar.addSeparator()
            elif key=='spacer':
                spacer = QWidget()
                spacer.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
                bar.addWidget(spacer)
            else:
                a = self.actions_map[key]
                bar.addAction(a)
                button = bar.widgetForAction(a)
                if key in ('new','open','folder','save','find','replace','format','check'):
                    button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                if key=='check':
                    button.setObjectName('validate')
                a.setIconText('文件夹' if key=='folder' else a.text().replace('…',''))

    def eventFilter(self,obj,event):
        if event.type()==QEvent.KeyPress and obj is self.outline.tree:
            if event.key() in (Qt.Key_F2,Qt.Key_Return,Qt.Key_Enter,Qt.Key_Insert,Qt.Key_Delete):
                op = {Qt.Key_Insert:'add',Qt.Key_Delete:'delete'}.get(event.key(),'edit')
                self.outline.act(op)
                return True
        if event.type()==QEvent.MouseButtonRelease and obj is self.tabs.tabBar() and event.button()==Qt.MiddleButton:
            i = obj.tabAt(event.position().toPoint())
            if i >= 0:
                self.close_tab(i)
                return True
        if event.type()==QEvent.Wheel and event.modifiers() & Qt.ControlModifier:
            self.zoom(1 if event.angleDelta().y()>0 else -1)
            return True
        return super().eventFilter(obj,event)

    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape and self.findbar.isVisible():
            self.findbar.dismiss()
            return
        super().keyPressEvent(event)

    def set_dark(self,dark):
        self.dark = dark
        apply_theme(dark)
        self.glyphs['dark'] = 'sun' if dark else 'moon'
        ink = '#c1d0e3' if dark else '#435675'
        self.accent = '#65d9c7' if dark else '#00796f'
        for key,name in self.glyphs.items():
            self.actions_map[key].setIcon(icon(name,self.accent if key in ('check','save','format','folder') else ink))
        self.plus.setIcon(icon('add',ink))
        self.file_kind.setStyleSheet('font-weight:600;color:'+self.accent)
        self.outline.set_dark(dark)
        self.folder.set_dark(dark)
        self.findbar.set_dark(dark)
        for doc in self.editors():
            doc.set_dark(dark)
            doc.close_button.setIcon(icon('close',ink))
            self.tab_info(doc)
        self.refresh_status()

    def set_outline(self,shown):
        self.outline.setVisible(shown)
        self.sync_side()
        if shown:
            self.validate(reset=True)

    def sync_side(self):
        self.side.setVisible(not self.outline.isHidden() or not self.folder.isHidden())
        self.actions_map['refresh'].setEnabled(not self.folder.isHidden())

    def set_file_panel(self,shown):
        action = self.actions_map['files']
        was = action.blockSignals(True)
        action.setChecked(shown)
        action.blockSignals(was)
        self.folder.setVisible(shown)
        self.sync_side()
        if not shown:
            self.folder.stop_watching()

    def toggle_folder(self,shown):
        if shown:
            if not self.show_current_folder():
                self.set_file_panel(False)
        else:
            self.folder_auto = False
            self.set_file_panel(False)

    def show_current_folder(self):
        doc = self.editor()
        root = doc.path.parent if doc and doc.path else self.folder.root
        if not root and self.recent_dirs:
            root = Path(self.recent_dirs[0])
        if root and self.open_folder(root,silent=True):
            return True
        return self.choose_folder()

    def quick_open(self):
        if self.folder.isHidden() and not self.show_current_folder():
            return
        self.folder.files.clearSelection()
        self.folder.filter()
        self.folder.search.setFocus(Qt.ShortcutFocusReason)
        self.folder.search.selectAll()

    def choose_folder(self):
        name = QFileDialog.getExistingDirectory(self,'打开文件夹',str(self.initial_folder()))
        return bool(name) and self.open_folder(name)

    def open_folder(self,path,silent=False):
        try:
            path = Path(path).expanduser().resolve()
            if not path.is_dir():
                raise OSError('目录不存在或当前不可用。')
        except (OSError,ValueError,RuntimeError) as exc:
            if not silent:
                QMessageBox.warning(self,'打开文件夹失败',f'{path}\n\n{exc}')
            return False
        self.folder_auto = True
        self.folder.set_root(path)
        self.set_file_panel(True)
        self.recent_dirs = [str(path)] + [s for s in self.recent_dirs if Path(s)!=path][:9]
        self.settings.setValue('recentDirs',self.recent_dirs)
        self.track_folder()
        return True

    def track_folder(self,follow=False):
        doc = self.editor()
        path = doc.path if doc else None
        if follow and self.folder_auto and path and path.parent!=self.folder.root:
            if self.open_folder(path.parent,silent=True):
                return
        if not self.folder.isHidden():
            self.folder.track(path,self.editors())

    def populate_folders(self):
        self.folders_menu.clear()
        if not self.recent_dirs:
            self.folders_menu.addAction('暂无记录').setEnabled(False)
            return
        for entry in self.recent_dirs:
            self.folders_menu.addAction(entry.replace('&','&&'),lambda checked=False,p=entry:self.open_folder(p))
        self.folders_menu.addSeparator()
        self.folders_menu.addAction('清空文件夹记录',self.clear_folders)

    def clear_folders(self):
        self.recent_dirs = []
        self.settings.remove('recentDirs')

    def open_group(self,paths):
        if len(paths)==1:
            if self.open_path(paths[0]) is None:
                self.track_folder()
            return
        if len(paths)>15 and QMessageBox.question(self,'批量打开',
                f'即将打开 {len(paths)} 个文件，可能占用较多内存。继续吗？',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        errors = []
        progress = QProgressDialog('正在打开文件…','取消',0,len(paths),self)
        progress.setWindowTitle('批量打开')
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(650)
        try:
            for i,path in enumerate(paths):
                progress.setLabelText(f'正在打开 {i+1} / {len(paths)}\n{Path(path).name}')
                progress.setValue(i)
                if progress.wasCanceled():
                    break
                self.open_path(path,errors)
        finally:
            progress.close()
            progress.deleteLater()
        self.folder.files.clearSelection()
        self.track_folder()
        if errors:
            QMessageBox.warning(self,'部分文件打开失败',f'{len(errors)} 个文件未打开。\n\n'+'\n'.join(errors[:8]))

    def set_wrap(self,wrap):
        self.wrap = wrap
        for doc in self.editors():
            doc.set_wrap(wrap)

    def zoom(self,offset):
        self.font_size = max(8,min(32,self.font_size+offset)) if offset else 11
        for doc in self.editors():
            doc.set_font_size(self.font_size)
        self.scale.setText(f'{round(self.font_size*100/11)}%')

    def new(self,demo=False):
        self.counter += 1
        title = '示例.plist' if demo else f'新建 {self.counter}.plist'
        doc = Document(title, DEMO if demo else TEMPLATE)
        self.add_doc(doc)
        self.jump(5)
        if not demo:
            doc.moveCursor(QTextCursor.EndOfBlock)
        return doc

    def add_doc(self,doc):
        doc.set_dark(self.dark)
        doc.set_font_size(self.font_size)
        doc.set_wrap(self.wrap)
        doc.viewport().installEventFilter(self)
        doc.document().modificationChanged.connect(lambda _:self.tab_info(doc))
        doc.textChanged.connect(lambda:self.changed(doc))
        doc.cursorPositionChanged.connect(self.position_changed)
        doc.selectionChanged.connect(self.position_changed)
        doc.undoAvailable.connect(self.update_actions)
        doc.redoAvailable.connect(self.update_actions)
        doc.close_button = QToolButton()
        doc.close_button.setObjectName('tabClose')
        doc.close_button.setIcon(icon('close','#b9c8de' if self.dark else '#65748c'))
        doc.close_button.setFixedSize(19,19)
        doc.close_button.setToolTip('关闭  Ctrl+W')
        doc.close_button.setFocusPolicy(Qt.NoFocus)
        doc.close_button.clicked.connect(lambda:self.close_tab(self.tabs.indexOf(doc)))
        i = self.tabs.addTab(doc,doc.name)
        self.tabs.tabBar().setTabButton(i,QTabBar.RightSide,doc.close_button)
        self.tabs.setCurrentIndex(i)
        self.tab_info(doc)
        doc.setFocus()

    def tab_info(self,doc):
        i = self.tabs.indexOf(doc)
        if i < 0:
            return
        self.tabs.setTabText(i, ('●  ' if doc.modified() else '') + doc.name.replace('&','&&'))
        self.tabs.setTabIcon(i,icon('data' if doc.kind=='binary' else 'file',self.accent))
        self.tabs.setTabToolTip(i,str(doc.path or doc.name))
        if doc is self.editor():
            self.setWindowTitle(('* ' if doc.modified() else '') + str(doc.path or doc.name)+' — Plist Studio')
        if doc.path in self.folder.items:
            self.folder.documents[doc.path] = doc.modified()
            self.folder.paint_file(doc.path)

    def tab_context(self,pos):
        i = self.tabs.tabBar().tabAt(pos)
        if i<0:
            return
        self.tabs.setCurrentIndex(i)
        doc = self.editor()
        menu = QMenu(self)
        menu.addAction(self.actions_map['save'])
        menu.addAction(self.actions_map['save_as'])
        if doc.path:
            menu.addAction('复制完整路径',lambda:QApplication.clipboard().setText(str(doc.path)))
        menu.addSeparator()
        menu.addAction(self.actions_map['close'])
        menu.addAction('关闭其他标签页',lambda:self.close_all(doc))
        menu.addAction(self.actions_map['close_all'])
        menu.exec(self.tabs.tabBar().mapToGlobal(pos))
        menu.deleteLater()

    def switched(self,*_):
        self.timer.stop()
        self.feedback.stop()
        self.findbar.sync_editor()
        doc = self.editor()
        if doc:
            self.tab_info(doc)
            self.track_folder(follow=True)
            self.update_actions()
            self.position_changed()
            self.validate(reset=True)
            doc.setFocus()

    def update_actions(self,*_):
        doc = self.editor()
        if doc:
            self.actions_map['undo'].setEnabled(doc.document().isUndoAvailable())
            self.actions_map['redo'].setEnabled(doc.document().isRedoAvailable())
            self.actions_map['reload'].setEnabled(doc.path is not None)

    def changed(self,doc):
        if doc is self.editor():
            self.timer.start()
            self.feedback.stop()
            doc.error = None
            doc.set_error_line(None)
            self.outline.setEnabled(False)
            self.show_health('正在检查…','file')
            self.position_changed()

    def position_changed(self):
        doc = self.editor()
        if doc:
            c = doc.textCursor()
            selected = c.selectionEnd()-c.selectionStart()
            extra = f'    选中 {selected}' if selected else ''
            self.position.setText(f'行 {c.blockNumber()+1}    列 {c.positionInBlock()+1}'+extra)
            self.length.setText(f'{doc.blockCount():,} 行')
            self.scale.setText(f'{round(self.font_size*100/11)}%')
            self.encoding.setText('UTF-8   '+('CRLF' if doc.eol=='\r\n' else 'LF') if doc.kind=='xml' else 'XML 编辑视图')
            self.file_kind.setText('二进制 Plist' if doc.kind=='binary' else 'XML Plist')
            if not self.timer.isActive() and self.outline.isVisible() and not self.outline.tree.hasFocus():
                self.outline.track(c.blockNumber()+1)

    def show_health(self,message,glyph='check'):
        color = ('#ff9d94' if self.dark else '#bc3333') if glyph=='notice' else self.accent
        self.health.setIcon(icon(glyph,color))
        self.health.setStyleSheet(f'color:{color}')
        self.health.setToolTip(message)
        self.health.setText(self.health.fontMetrics().elidedText(message,Qt.ElideRight,max(175,self.width()-560)))

    def notify(self,msg):
        self.show_health(msg)
        self.feedback.start()

    def refresh_status(self):
        doc = self.editor()
        if doc:
            if doc.error:
                self.show_health(format_error(doc.error),'notice')
            else:
                self.show_health('校验通过')

    def validate(self,reset=False):
        self.timer.stop()
        doc = self.editor()
        if not doc:
            return False
        text = source(doc)
        value = None
        try:
            value = parse(text)
            doc.error = None
        except PlistError as exc:
            doc.error = exc
        doc.set_error_line(doc.error.line if doc.error else None)
        self.outline.setEnabled(True)
        if self.actions_map['panel'].isChecked():
            self.outline.display(text,value,format_error(doc.error) if doc.error else '',reset)
            self.outline.track(doc.textCursor().blockNumber()+1)
        self.refresh_status()
        return doc.error is None

    def check(self):
        if self.validate():
            self.notify('校验通过 · 文档结构和数据类型有效')
        else:
            self.jump(self.editor().error.line or 1)

    def jump(self,line,pos=None):
        doc = self.editor()
        cursor = doc.textCursor()
        block = doc.document().findBlockByNumber(max(0,min(line-1,doc.blockCount()-1)))
        cursor.setPosition(pos if pos is not None else block.position())
        doc.setTextCursor(cursor)
        doc.reveal_cursor()
        doc.ensureCursorVisible()
        doc.setFocus()

    def go_to(self):
        doc = self.editor()
        n,ok = QInputDialog.getInt(self,'转到行',f'行号（1–{doc.blockCount()}）',doc.textCursor().blockNumber()+1,1,doc.blockCount())
        if ok:
            self.jump(n)
            doc.centerCursor()

    def revise(self,start,end,replacement):
        doc = self.editor()
        if self.sender() is self.outline and self.outline.raw != source(doc).encode():
            self.validate()
            return
        doc.unfold_all()
        cursor = doc.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end,QTextCursor.KeepAnchor)
        cursor.beginEditBlock()
        cursor.insertText(replacement)
        cursor.endEditBlock()
        self.jump(1,start)
        self.validate()

    def pretty(self):
        doc = self.editor()
        try:
            text = source(doc)
            result = format_xml(text)
        except PlistError:
            self.check()
            return
        if text!=result:
            line = doc.textCursor().blockNumber()+1
            self.revise(0,doc.document().characterCount()-1,result)
            self.jump(line)
        self.notify('已格式化 XML')

    def duplicate(self):
        c = self.editor().textCursor()
        text = c.block().text()
        c.movePosition(QTextCursor.EndOfBlock)
        c.insertText('\n'+text)
        self.editor().setTextCursor(c)

    def remove_line(self):
        c = self.editor().textCursor()
        c.movePosition(QTextCursor.StartOfBlock)
        if c.block().next().isValid():
            c.movePosition(QTextCursor.NextBlock,QTextCursor.KeepAnchor)
        else:
            c.movePosition(QTextCursor.EndOfBlock)
            c.setPosition(max(0,c.block().position()-1),QTextCursor.KeepAnchor)
        c.removeSelectedText()
        self.editor().setTextCursor(c)

    def add_recent(self,path):
        self.recent = [str(path)] + [v for v in self.recent if v!=str(path)][:11]
        self.settings.setValue('recent',self.recent)

    def populate_recent(self):
        self.recents.clear()
        if not self.recent:
            self.recents.addAction('暂无记录').setEnabled(False)
            return
        for item in self.recent:
            self.recents.addAction(item.replace('&','&&'),lambda checked=False,p=item:self.open_path(p))
        self.recents.addSeparator()
        self.recents.addAction('清空记录',self.clear_recent)

    def clear_recent(self):
        self.recent = []
        self.settings.remove('recent')

    def initial_folder(self):
        if not self.folder.isHidden() and self.folder.root:
            return self.folder.root
        doc = self.editor()
        if doc and doc.path:
            return doc.path.parent
        if self.recent:
            return Path(self.recent[0]).parent
        return Path(QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation))

    def open_files(self):
        names,_ = QFileDialog.getOpenFileNames(self,'打开属性列表',str(self.initial_folder()),OPEN_FILTER)
        if names:
            self.open_group(names)

    def open_path(self,path,errors=None):
        try:
            path = Path(path).expanduser().resolve()
            if path.is_dir():
                self.open_folder(path)
                return None
            for other in self.editors():
                if other.path == path:
                    self.tabs.setCurrentWidget(other)
                    self.track_folder(follow=True)
                    other.setFocus()
                    return other
            if not path.is_file():
                raise OSError('文件不存在或不是普通文件。')
            if path.stat().st_size > 16*1024*1024 and QMessageBox.question(self,'大文件',
                    '此文件超过 16 MB，加载和语法高亮可能较慢。继续打开吗？',
                    QMessageBox.Yes | QMessageBox.No,QMessageBox.No) != QMessageBox.Yes:
                return None
            raw = path.read_bytes()
            text,kind = decode(raw)
        except (OSError,ValueError,RuntimeError) as exc:
            if errors is None:
                QMessageBox.warning(self,'打开失败',f'{path}\n\n{format_error(exc)}')
            else:
                errors.append(f'{Path(path).name}  ·  {format_error(exc)}')
            return None
        empty = self.editor()
        replace_blank = (self.tabs.count()==1 and not empty.path and not empty.modified() and source(empty)==TEMPLATE)
        doc = Document(path.name,text,kind,path,raw)
        self.add_doc(doc)
        if replace_blank:
            self.tabs.removeTab(self.tabs.indexOf(empty))
            empty.deleteLater()
        self.add_recent(path)
        return doc

    def reload(self):
        doc = self.editor()
        if not doc.path:
            return
        if doc.modified() and QMessageBox.question(self,'重新载入','将丢弃未保存的修改，继续吗？',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        try:
            raw = doc.path.read_bytes()
            text,kind = decode(raw)
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,'载入失败',format_error(exc))
            return
        doc.digest = sha256(raw).digest()
        doc.kind = kind
        doc.eol = '\r\n' if '\r\n' in text else '\n'
        doc.setPlainText(editable(text))
        doc.document().setModified(False)
        self.switched()

    def save(self):
        doc = self.editor()
        if not doc.path:
            return self.save_as()
        return self.write_doc(doc, doc.path, doc.kind)

    def save_as(self,kind=None):
        doc = self.editor()
        default_kind = kind or doc.kind
        default = doc.path or (self.initial_folder()/doc.name)
        if doc.path and default_kind!=doc.kind:
            default = doc.path.with_name(doc.path.stem+('-binary' if default_kind=='binary' else '-xml')+'.plist')
        name,choice = QFileDialog.getSaveFileName(self,'另存为',str(default),
                         ';;'.join(FILTERS.values()),FILTERS[default_kind])
        if not name:
            return False
        selected = next((k for k,v in FILTERS.items() if v==choice),default_kind)
        path = Path(name)
        if not path.suffix:
            path = path.with_suffix('.plist')
            if path.exists() and QMessageBox.question(self,'文件已存在',f'是否覆盖 {path.name}？',
                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                return False
        return self.write_doc(doc,path,selected)

    def write_doc(self,doc,path,kind):
        """The only disk-write path. Never mark a tab clean before replacement succeeds."""
        try:
            path = path.resolve()
            if any(e.path==path and e is not doc for e in self.editors()):
                raise PlistError('另一个标签页正在编辑此文件，请选择其他文件名。')
            text = source(doc)
            raw = encode(text.replace('\n',doc.eol) if kind=='xml' else text,kind)
            if kind=='binary' and ('<!--' in text or '<?' in text.replace('<?xml ','',1)):
                if QMessageBox.question(self,'二进制格式提示','二进制 plist 无法保留 XML 注释和处理指令。继续保存吗？',
                        QMessageBox.Yes | QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                    return False
            if path==doc.path and doc.digest is not None:
                latest = sha256(path.read_bytes()).digest() if path.exists() else None
                if latest != doc.digest:
                    answer = QMessageBox.warning(self,'文件已被外部修改',
                        f'{path.name} 已被其他程序修改或删除。\n确定用此标签页的内容覆盖磁盘文件吗？',
                        QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
                    if answer!=QMessageBox.Yes:
                        return False
            atomic_write(path,raw)
        except (OSError,ValueError,RuntimeError) as exc:
            self.tabs.setCurrentWidget(doc)
            self.validate()
            if getattr(exc,'line',None):
                self.jump(exc.line)
            QMessageBox.warning(self,'保存失败',f'{format_error(exc)}\n\n未写入 {path.name}。')
            return False
        doc.name,doc.kind,doc.path,doc.digest = path.name,kind,path,sha256(raw).digest()
        doc.document().setModified(False)
        self.tab_info(doc)
        self.add_recent(path)
        if self.folder.root==path.parent and not self.folder.isHidden():
            self.folder.refresh()
        self.track_folder(follow=True)
        self.update_actions()
        self.position_changed()
        self.validate()
        self.notify('已保存  '+path.name)
        return True

    def save_all(self):
        current = self.editor()
        for doc in self.editors():
            if doc.modified():
                self.tabs.setCurrentWidget(doc)
                if not self.save():
                    return False
        self.tabs.setCurrentWidget(current)
        return True

    def can_close(self,doc):
        if not doc.modified():
            return True
        self.tabs.setCurrentWidget(doc)
        result = QMessageBox.question(self,'未保存的修改',f'是否保存对“{doc.name}”的修改？',
                    QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Save)
        if result==QMessageBox.Save:
            return self.save()
        return result==QMessageBox.Discard

    def close_tab(self,i):
        doc = self.tabs.widget(i)
        if doc and self.can_close(doc):
            self.tabs.removeTab(self.tabs.indexOf(doc))
            doc.deleteLater()
            self.track_folder()
            if not self.tabs.count():
                self.new()
            return True
        return False

    def close_all(self,keep=None):
        for doc in self.editors():
            if doc is not keep and not self.close_tab(self.tabs.indexOf(doc)):
                break

    def closeEvent(self,event):
        if not all(self.can_close(doc) for doc in self.editors()):
            event.ignore()
            return
        self.settings.setValue('geometry',self.saveGeometry())
        self.settings.setValue('wrap',self.wrap)
        self.settings.setValue('dark',self.dark)
        self.settings.setValue('font',self.font_size)
        self.settings.setValue('panel',self.actions_map['panel'].isChecked())
        self.settings.setValue('showFolder',self.folder_auto)
        if self.side.isVisible():
            self.settings.setValue('sideWidth',self.side.width())
        if self.folder.isVisible() and self.outline.isVisible():
            self.settings.setValue('folderHeight',self.folder.height())
        self.folder.stop_watching()
        self.settings.sync()
        event.accept()

    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self,event):
        for url in event.mimeData().urls():
            if url.isLocalFile():
                self.open_path(url.toLocalFile())
        event.acceptProposedAction()

    def about(self):
        QMessageBox.about(self,'关于 Plist Studio',
            f'<h2>Plist Studio {VERSION}</h2><p>适用于 Windows 的独立属性列表编辑器。</p>'
            '<p>打开 XML 或二进制 plist，双击结构树编辑项目，<br>按 F7 校验，按 Ctrl+Shift+S 选择保存格式。</p>'
            '<p>二进制文件以 XML 显示，默认保存为原格式。<br>无法无损表示的二进制类型会在打开时提示。</p>'
            '<p>Python · Qt for Python (PySide6)</p>')

def application():
    app = QApplication(sys.argv)
    app.setOrganizationName('PlistStudio')
    app.setApplicationName('Plist Studio')
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(icon('logo'))
    app.setStyle('Fusion')
    app.setFont(QFont('Microsoft YaHei UI',10))
    app.translator = QTranslator(app)
    directory = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
    if app.translator.load('qtbase_zh_CN',directory):
        app.installTranslator(app.translator)
    return app

def main():
    app = application()
    def report(kind,value,tb):
        details = ''.join(traceback.format_exception(kind,value,tb))
        dialog = QMessageBox(QMessageBox.Critical,'Plist Studio','操作未完成。\n'+str(value))
        dialog.setDetailedText(details)
        dialog.exec()
    sys.excepthook = report
    window = Studio(sys.argv[1:])
    window.show()
    return app.exec()

if __name__ == '__main__':
    sys.exit(main())
