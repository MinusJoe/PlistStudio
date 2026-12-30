"""A non-recursive, live directory picker for the tabbed editor."""
from __future__ import annotations
import os
from pathlib import Path
import re

from PySide6.QtCore import Qt, QSize, QEvent, QFileSystemWatcher, QTimer, Signal, QItemSelectionModel
from PySide6.QtWidgets import (QAbstractItemView, QListWidget, QListWidgetItem, QLineEdit,
    QToolButton, QVBoxLayout, QHBoxLayout, QLabel, QWidget, QSizePolicy, QApplication, QMenu)
from art import icon

def file_order(name):
    return [int(t) if t.isdecimal() else t for t in re.split(r'(\d+)', name.casefold())]

class FolderPanel(QWidget):
    openFiles = Signal(list)
    hideRequested = Signal()
    chooseRequested = Signal()
    focusEditor = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName('folderPanel')
        self.setAttribute(Qt.WA_StyledBackground)
        self.root = None
        self.active = None
        self.items = {}
        self.matches = []
        self.documents = {}
        self.dark = False
        self.problem = ''
        self.watcher = QFileSystemWatcher(self)
        self.delay = QTimer(self, singleShot=True, interval=230)
        self.watcher.directoryChanged.connect(lambda *_: self.delay.start())
        self.delay.timeout.connect(self.refresh)
        self.setMinimumSize(214,155)
        box = QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(8,6,7,3)
        header.setSpacing(2)
        self.title = QToolButton()
        self.title.setObjectName('folderName')
        self.title.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.title.clicked.connect(self.chooseRequested)
        header.addWidget(self.title,1)
        self.reload = QToolButton()
        self.reload.setToolTip('刷新文件列表  F5')
        self.reload.clicked.connect(self.refresh)
        self.hide_button = QToolButton()
        self.hide_button.setToolTip('隐藏文件列表  Ctrl+Alt+2')
        self.hide_button.clicked.connect(self.hideRequested)
        for b in (self.reload,self.hide_button):
            b.setFixedSize(26,26)
            b.setIconSize(QSize(16,16))
            b.setStyleSheet('padding:3px')
            header.addWidget(b)
        box.addLayout(header)
        field = QHBoxLayout()
        field.setContentsMargins(10,2,10,8)
        self.search = QLineEdit()
        self.search.setObjectName('filter')
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('按文件名查找    Ctrl+P')
        self.search.addAction(icon('find','#8595aa'),QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.open_current)
        self.search.installEventFilter(self)
        field.addWidget(self.search)
        box.addLayout(field)
        self.files = QListWidget()
        self.files.setObjectName('plistFiles')
        self.files.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.files.setTextElideMode(Qt.ElideMiddle)
        self.files.setIconSize(QSize(16,16))
        self.files.setUniformItemSizes(True)
        self.files.itemClicked.connect(self.clicked)
        self.files.itemSelectionChanged.connect(self.update_buttons)
        self.files.installEventFilter(self)
        self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.context)
        self.empty = QLabel()
        self.empty.setObjectName('tip')
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setMinimumHeight(32)
        self.empty.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        box.addWidget(self.files,1)
        box.addWidget(self.empty,1)
        footer = QHBoxLayout()
        footer.setContentsMargins(12,3,8,3)
        self.count = QLabel()
        self.count.setObjectName('quiet')
        footer.addWidget(self.count)
        footer.addStretch()
        self.batch = QToolButton()
        self.batch.setObjectName('openBatch')
        self.batch.setToolTip('按住 Ctrl 或 Shift 可多选，按 Enter 打开所选文件')
        self.batch.clicked.connect(self.open_all)
        footer.addWidget(self.batch)
        box.addLayout(footer)
        self.set_dark(False)
        self.filter()

    def set_dark(self,dark):
        self.dark = dark
        ink = '#b7c8de' if dark else '#536781'
        self.title.setIcon(icon('folder','#64d6c2' if dark else '#007970'))
        self.reload.setIcon(icon('refresh',ink))
        self.hide_button.setIcon(icon('close',ink))
        for path in self.items:
            self.paint_file(path)

    def paint_file(self,path):
        if path in self.documents:
            color = ('#ffc080' if self.dark else '#c16a13') if self.documents[path] else (
                '#6edfcc' if self.dark else '#007d76')
        else:
            color = '#93a8c4' if self.dark else '#74869e'
        item = self.items[path]
        item.setIcon(icon('edit' if self.documents.get(path) else 'file',color))
        item.setToolTip(str(path) + ('\n已修改，尚未保存' if self.documents.get(path) else ''))

    def track(self,active,docs):
        updated = {doc.path:doc.modified() for doc in docs if doc.path}
        old,self.documents = self.documents,updated
        for path in old.keys() | updated.keys():
            if path in self.items and old.get(path)!=updated.get(path):
                self.paint_file(path)
        self.active = active
        if active in self.items and self.items[active].isHidden():
            self.search.clear()
        self.select_active()

    def select_active(self):
        current = self.items.get(self.active)
        if current and not current.isHidden():
            self.files.setCurrentItem(current,QItemSelectionModel.ClearAndSelect)
            self.files.scrollToItem(current)
        else:
            self.files.clearSelection()
            self.files.setCurrentRow(-1)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.show_name()

    def show_name(self):
        if self.root:
            title = self.root.name or str(self.root)
            self.title.setText(self.title.fontMetrics().elidedText(title,Qt.ElideMiddle,
                               max(55,self.width()-119)).replace('&','&&'))
            self.title.setToolTip(f'{self.root}\n点击切换文件夹')

    def set_root(self,path):
        if path!=self.root:
            self.root = path
            self.files.clear()
            self.items.clear()
            self.search.clear()
            self.show_name()
        self.refresh()

    def stop_watching(self):
        self.delay.stop()
        old = self.watcher.directories()
        if old:
            self.watcher.removePaths(old)

    def refresh(self):
        self.delay.stop()
        if not self.root:
            return
        if str(self.root) not in self.watcher.directories():
            self.stop_watching()
            self.watcher.addPath(str(self.root))
        self.problem = ''
        try:
            with os.scandir(self.root) as entries:
                names = [f.name for f in entries if f.name.lower().endswith(('.plist','.bplist')) and f.is_file()]
            names.sort(key=file_order)
        except OSError:
            names = []
            self.problem = '文件夹不可用，请刷新或切换目录。'
        if names==[p.name for p in self.items]:
            if not names:
                self.filter()
            return
        scroll = self.files.verticalScrollBar().value()
        previous = self.selected_paths()
        self.files.setUpdatesEnabled(False)
        self.files.clear()
        self.items.clear()
        for name in names:
            path = self.root / name
            item = QListWidgetItem(name,self.files)
            item.setData(Qt.UserRole,path)
            self.items[path] = item
            self.paint_file(path)
        self.filter()
        if len(previous)>1:
            self.files.clearSelection()
            for path in previous:
                if path in self.items and not self.items[path].isHidden():
                    self.items[path].setSelected(True)
        self.files.verticalScrollBar().setValue(scroll)
        self.files.setUpdatesEnabled(True)

    def filter(self,*_):
        key = self.search.text().strip().casefold()
        self.files.clearSelection()
        self.matches = []
        for p,item in self.items.items():
            show = key in p.name.casefold()
            item.setHidden(not show)
            if show:
                self.matches.append(p)
        self.empty.setText(self.problem or ('没有匹配的文件' if self.items else '此目录下没有 plist 文件'))
        self.files.setVisible(bool(self.matches))
        self.empty.setVisible(not self.matches)
        if key and self.matches:
            self.files.setCurrentItem(self.items[self.matches[0]],QItemSelectionModel.ClearAndSelect)
        else:
            self.select_active()
        self.update_buttons()

    def selected_paths(self):
        return [item.data(Qt.UserRole) for item in self.files.selectedItems() if not item.isHidden()]

    def update_buttons(self):
        n = len(self.selected_paths())
        count = len(self.matches)
        self.count.setText(f'已选 {n} 个' if n>1 else (f'{count} / {len(self.items)} 个文件'
                           if self.search.text().strip() else f'{count} 个文件'))
        self.batch.setEnabled(bool(count))
        self.batch.setText('打开选中' if n>1 else ('打开匹配项' if self.search.text().strip() else '全部打开'))

    def clicked(self,item):
        if QApplication.keyboardModifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
            return
        if len(self.selected_paths())<=1:
            self.openFiles.emit([item.data(Qt.UserRole)])

    def open_current(self):
        paths = self.selected_paths()
        if paths:
            self.openFiles.emit(paths)
        elif self.matches:
            self.openFiles.emit(self.matches[:1])

    def open_all(self):
        paths = self.selected_paths()
        if len(paths)<2:
            paths = self.matches.copy()
        if paths:
            self.openFiles.emit(paths)

    def eventFilter(self,obj,event):
        if event.type()==QEvent.KeyPress:
            key = event.key()
            if key == Qt.Key_Escape:
                self.search.clear()
                self.focusEditor.emit()
                return True
            if obj is self.files and key in (Qt.Key_Enter,Qt.Key_Return):
                self.open_current()
                return True
            if obj is self.search and key in (Qt.Key_Up,Qt.Key_Down) and self.matches:
                current = self.files.currentItem()
                i = self.matches.index(current.data(Qt.UserRole)) if current and not current.isHidden() else -1
                i = (i+(1 if key==Qt.Key_Down else -1))%len(self.matches)
                self.files.setCurrentItem(self.items[self.matches[i]],QItemSelectionModel.ClearAndSelect)
                return True
        return super().eventFilter(obj,event)

    def context(self,point):
        item = self.files.itemAt(point)
        if not item:
            return
        path = item.data(Qt.UserRole)
        menu = QMenu(self)
        menu.addAction('打开选中' if len(self.selected_paths())>1 else '打开', self.open_current)
        menu.addAction('复制完整路径',lambda:QApplication.clipboard().setText(str(path)))
        menu.addAction('切换文件夹…',self.chooseRequested.emit)
        menu.exec(self.files.viewport().mapToGlobal(point))
        menu.deleteLater()
