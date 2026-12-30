"""Create a navigable index over validated XML; edit individual source spans."""
from __future__ import annotations
import base64
import re
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timezone
from xml.parsers import expat
from xml.sax.saxutils import escape
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QLineEdit, QDialog, QDialogButtonBox, QLabel, QFormLayout, QPlainTextEdit, QComboBox,
    QMenu, QToolButton, QMessageBox, QHeaderView, QPushButton, QAbstractItemView)
from PySide6.QtGui import QColor, QAction
from art import icon
from plist_codec import parse, PlistError

CONTAINERS = ('dict', 'array')
NAMES = {'string':'字符串', 'integer':'整数', 'real':'实数', 'true':'布尔值 · true', 'false':'布尔值 · false',
         'date':'日期', 'data':'数据', 'dict':'字典', 'array':'数组'}

def xml(value):
    return escape(value).replace('\r','&#13;').replace('\u2028','&#8232;').replace('\u2029','&#8233;')

def utf16len(s):
    return len(s.encode('utf-16-le')) // 2

def source(editor):
    return editor.document().toRawText().replace('\u2029', '\n')

def editable(s):
    # QTextDocument treats U+2029 as a hard line break.
    if not ('\u2029' in s or '\u2028' in s):
        return s
    def fix(match):
        s = match[0]
        if s.startswith('<![CDATA['):
            return re.sub('[\u2028\u2029]',lambda m: ']]>&#'+str(ord(m[0]))+';<![CDATA[',s)
        return s.replace('\u2029','&#8233;').replace('\u2028','&#8232;')
    return re.sub(r'<!\[CDATA\[.*?\]\]>|<!--.*?-->|[\u2028\u2029]',fix,s,flags=re.S)

@dataclass(eq=False)
class Node:
    tag: str
    value: object
    key: str | int | None
    parent: Node | None
    start: int
    line: int
    key_span: tuple | None = None
    children: list = field(default_factory=list)
    close: int = 0
    end: int = 0
    last_line: int = 0

    @property
    def title(self):
        if self.parent is None:
            return 'Root'
        if self.key_span:
            return self.key or '""'
        return f'[{self.key}]'

    @property
    def label(self):
        if self.tag in CONTAINERS:
            return f'{NAMES[self.tag]} · {len(self.value)}'
        if self.tag == 'data':
            return f'{len(self.value):,} B'
        return self.text.replace('\n',' ↵ ').replace('\t','  ')[:100] or '""'

    @property
    def text(self):
        if self.tag == 'data':
            return base64.b64encode(self.value).decode('ascii')
        if self.tag == 'date':
            return self.value.isoformat()+'Z'
        if self.tag in ('true','false'):
            return self.tag
        if self.tag in CONTAINERS:
            return ''
        return str(self.value)

    def path(self):
        parts, cur = [], self
        while cur.parent is not None:
            parts.append(cur.key)
            cur = cur.parent
        return tuple(reversed(parts))

def index(raw: bytes, value):
    """Called only after validation. Expat offsets count bytes, Qt counts UTF-16 units."""
    stack, entries = [], []
    pending = None
    p = expat.ParserCreate('UTF-8')
    def start(tag, attrs):
        nonlocal pending
        if tag == 'plist':
            return
        at = p.CurrentByteIndex
        if tag == 'key':
            pending = (at, p.CurrentLineNumber)
            return
        parent = stack[-1][0] if stack else None
        key, item, span, line = None, value, None, p.CurrentLineNumber
        if parent is not None:
            if parent.tag == 'dict':
                key = next(stack[-1][1])
                span, line = pending[:2], pending[2]
                pending = None
            else:
                key = len(parent.children)
            item = parent.value[key]
        node = Node(tag, item, key, parent, at, line, span)
        if parent:
            parent.children.append(node)
        entries.append(node)
        if len(entries) > 12000 or len(stack) >= 150:
            raise OverflowError
        stack.append((node, iter(item) if tag == 'dict' else None))

    def end(tag):
        nonlocal pending
        if tag == 'plist':
            return
        at = p.CurrentByteIndex
        # For a self-closing tag, the end event is just after '/>'.
        begin = pending[0] if tag == 'key' else stack[-1][0].start
        stand_alone = raw[raw.index(b'>', begin)-1] == 47
        stop = at if stand_alone else raw.index(b'>', at) + 1
        if tag == 'key':
            pending = (pending[0], stop, pending[1])
        else:
            node = stack.pop()[0]
            node.close, node.end = at, stop
            node.last_line = p.CurrentLineNumber
    p.StartElementHandler, p.EndElementHandler = start, end
    p.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    try:
        p.Parse(raw, True)
    finally:
        del p
    return entries

def value_xml(tag, value):
    if tag in ('true','false'):
        return f'<{tag}/>'
    if tag in CONTAINERS:
        return f'<{tag}/>'
    return f'<{tag}>{xml(value)}</{tag}>'

def change(raw, node, operation, key='', tag='', value=''):
    """Return (begin byte, end byte, XML replacement), preserving unrelated formatting."""
    begin = node.key_span[0] if node.key_span else node.start
    if operation == 'delete':
        if node.parent is None:
            raise PlistError('不能删除根节点。')
        end = node.end
        line = raw.rfind(b'\n', 0, begin)+1
        if not raw[line:begin].strip() and raw[end:end+1] == b'\n':
            begin, end = line, end+1
        return begin, end, ''
    if operation == 'edit':
        original = raw[node.start:node.end].decode()
        result = original if node.tag in CONTAINERS or (node.tag == tag and node.text == value) else value_xml(tag, value)
        if node.key_span:
            before = raw[begin:node.key_span[1]].decode() if key == node.key else f'<key>{xml(key)}</key>'
            result = before + raw[node.key_span[1]:node.start].decode() + result
        return begin, node.end, result
    if node.tag not in CONTAINERS:
        raise PlistError('只能在字典或数组中添加子项。')
    def indentation(pos):
        leading = raw[raw.rfind(b'\n',0,pos)+1:pos].decode()
        return leading[:len(leading)-len(leading.lstrip(' \t'))]
    base = indentation(node.start)
    indent = base + ('    ' if '    ' in base else '\t')
    if node.children:
        child = node.children[-1]
        old = indentation(child.key_span[0] if child.key_span else child.start)
        if len(old) > len(base):
            indent = old
    extra = f'<key>{xml(key)}</key>\n{indent}' if node.tag == 'dict' else ''
    new = indent + extra + value_xml(tag,value)
    if node.close == node.end:
        return node.start, node.end, f'<{node.tag}>\n{new}\n{base}</{node.tag}>'
    prior = node.children[-1].end if node.children else raw.index(b'>',node.start)+1
    gap = raw[prior:node.close]
    if gap.strip():
        prior = node.close - len(gap) + len(gap.rstrip())
    return prior, node.close, f'\n{new}\n{base}'

class ValueDialog(QDialog):
    def __init__(self, parent, node, operation):
        super().__init__(parent)
        self.setWindowTitle('添加子项' if operation=='add' else '编辑项目')
        form = QFormLayout(self)
        form.setSpacing(12)
        form.setContentsMargins(20,18,20,18)
        self.resize(450, 260)
        edit = operation == 'edit'
        has_key = (node.key_span is not None) if edit else node.tag=='dict'
        self.key = QLineEdit()
        self.key.setMaxLength(2**30)
        self.key.setText(str(node.key) if edit and has_key else '')
        if has_key:
            form.addRow('键名',self.key)
        self.kind = QComboBox()
        for tag, name in NAMES.items():
            self.kind.addItem(name,tag)
        self.kind.setCurrentIndex(self.kind.findData(node.tag) if edit else 0)
        self.kind.setEnabled(not (edit and node.tag in CONTAINERS))
        form.addRow('类型',self.kind)
        self.value = QPlainTextEdit()
        self.value.setMaximumHeight(134)
        self.value.setTabChangesFocus(True)
        if edit:
            self.value.setPlainText(node.text)
        form.addRow('内容',self.value)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setObjectName('warning')
        form.addRow(self.warning)
        self.warning.hide()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('确定')
        buttons.button(QDialogButtonBox.Cancel).setText('取消')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.kind.currentIndexChanged.connect(self.update_kind)
        self.update_kind()
        self.node, self.operation = node, operation
        if not has_key or edit:
            self.value.setFocus()

    def update_kind(self):
        tag = self.kind.currentData()
        self.layout().setRowVisible(self.value,tag not in ('true','false','array','dict'))
        self.value.setPlaceholderText({'date':'UTC 时间，例如 2026-01-31T10:30:00Z', 'data':'Base64 数据',
            'integer':'整数，例如 42', 'real':'实数，例如 3.14'}.get(tag,'输入文本'))
        if tag == 'date' and not source(self.value):
            self.value.setPlainText(datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))

    def accept(self):
        raw = self.parent().raw
        try:
            key, val = self.key.text(), source(self.value)
            if self.operation == 'edit':
                if self.node.key_span and not self.key.isModified():
                    key = self.node.key
                if not self.value.document().isModified() and self.kind.currentData()==self.node.tag:
                    val = self.node.text
            self.edit = change(raw,self.node,self.operation,key,self.kind.currentData(),val)
            a,b,s = self.edit
            parse((raw[:a]+s.encode()+raw[b:]).decode())
        except PlistError as exc:
            self.warning.setText(str(exc))
            self.warning.show()
            return
        super().accept()

class Outline(QWidget):
    jump = Signal(int, int)
    replace = Signal(int, int, str)
    def __init__(self):
        super().__init__()
        self.dark = False
        self.setObjectName('outline')
        self.setMinimumWidth(205)
        box = QVBoxLayout(self)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(14,9,8,6)
        head.setSpacing(3)
        self.title = QLabel('文档结构')
        self.title.setObjectName('heading')
        head.addWidget(self.title)
        head.addStretch()
        self.buttons = {}
        for name, hint, func in [('add','添加子项',lambda:self.act('add')),('expand','展开全部',lambda:self.tree.expandAll()),
                                 ('collapse','折叠全部',lambda:self.tree.collapseAll())]:
            button = QToolButton()
            button.setToolTip(hint)
            button.setFixedSize(26,26)
            button.setIconSize(QSize(17,17))
            button.setStyleSheet('padding:2px;')
            if name=='add':
                button.setText('添加')
                button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                button.setFixedSize(58,26)
            button.clicked.connect(func)
            self.buttons[name] = button
            head.addWidget(button)
        box.addLayout(head)
        field = QHBoxLayout()
        field.setContentsMargins(10,3,10,10)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('筛选键名或值')
        self.search.setObjectName('filter')
        self.glass = self.search.addAction(icon('find'), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.filter)
        field.addWidget(self.search)
        box.addLayout(field)
        self.tip = QLabel()
        self.tip.setTextFormat(Qt.PlainText)
        self.tip.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.tip.setWordWrap(True)
        self.tip.setObjectName('tip')
        self.tree = QTreeWidget()
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context)
        self.tree.setRootIsDecorated(True)
        self.tree.setHeaderLabels(['键名','值'])
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setColumnWidth(0,150)
        self.tree.setIndentation(15)
        self.tree.setAnimated(False)
        self.tree.setIconSize(QSize(15,15))
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.tree.itemClicked.connect(self.navigate)
        self.tree.itemDoubleClicked.connect(lambda *_:self.act('edit'))
        self.tree.itemSelectionChanged.connect(self.controls)
        self.tree.setTextElideMode(Qt.ElideRight)
        self.tree.header().setMinimumSectionSize(35)
        self.tree.header().setStretchLastSection(True)
        box.addWidget(self.tree, 1)
        box.addWidget(self.tip, 1)
        footer = QHBoxLayout()
        footer.setSpacing(4)
        footer.setContentsMargins(8,7,8,7)
        for name, text, op in [('edit','编辑','edit'),('delete','删除','delete')]:
            button = QToolButton()
            button.setText(text)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            button.clicked.connect(lambda _,k=op:self.act(k))
            self.buttons[name] = button
            footer.addWidget(button)
        footer.addStretch()
        self.count = QLabel()
        self.count.setObjectName('quiet')
        footer.addWidget(self.count)
        box.addLayout(footer)
        self.raw = b''
        self.nodes = []
        self.lines = []
        self.items = []
        self.expanded = set()
        self.set_dark(False)

    def set_dark(self, dark):
        self.dark = dark
        for name,bt in self.buttons.items():
            bt.setIcon(icon(name,'#aabbd1' if dark else '#51657e'))
        self.glass.setIcon(icon('find','#8595aa'))
        self.paint_nodes()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.tree.setColumnWidth(0, int(self.width()*0.61))

    def paint_nodes(self):
        for i,node in enumerate(self.nodes):
            item = self.items[i]
            glyph = 'bool' if node.tag in ('true','false') else node.tag
            c = ('#62b3fa' if self.dark else '#3069bc') if glyph in CONTAINERS else (
                 ('#51c9b0' if self.dark else '#007c72') if glyph=='string' else
                 ('#c6a5ff' if self.dark else '#8653b4'))
            item.setIcon(0,icon(glyph,c))
            item.setForeground(1,QColor('#a8b6cb' if self.dark else '#64748b'))

    def display(self, text='', value=None, error='', reset=False):
        if reset:
            self.expanded.clear()
            self.search.clear()
        elif self.nodes and not self.search.text():
            self.expanded = {n.path() for n,i in zip(self.nodes,self.items) if i.isExpanded()}
        old = self.selected()
        selected = old.path() if old and not reset else ()
        self.tree.setUpdatesEnabled(False)
        self.nodes, self.items = [], []
        self.lines = []
        self.tree.clear()
        self.raw = text.encode()
        if not error:
            try:
                self.nodes = index(self.raw,value)
            except (OverflowError,expat.ExpatError):
                error = '文档结构较大或编码特殊，请在代码区编辑。'
        self.tip.setText(error)
        self.tip.setVisible(bool(error))
        self.tree.setVisible(not error)
        self.search.setEnabled(not error)
        current = None
        for n,node in enumerate(self.nodes):
            item = QTreeWidgetItem([node.title, node.label])
            item.setData(0, Qt.UserRole,n)
            item.setToolTip(0, f'{node.title}   ·   {NAMES[node.tag]}   ·   第 {node.line} 行')
            item.setToolTip(1,node.label)
            if node.parent:
                node.parent.item.addChild(item)
            else:
                self.tree.addTopLevelItem(item)
            node.item = item
            self.items.append(item)
            self.lines.append(node.line)
            item.setExpanded(node.path() in self.expanded or (reset and len(node.path())<2) or node.parent is None)
            if node.path()==selected:
                current = item
        self.paint_nodes()
        self.tree.setCurrentItem(current or (self.items[0] if self.items else None))
        self.tree.setUpdatesEnabled(True)
        self.count.setText(f'{len(self.nodes):,} 项' if self.nodes else '')
        self.filter(self.search.text())
        self.controls()

    def filter(self, text):
        keyword = text.casefold().strip()
        for node, item in reversed(list(zip(self.nodes,self.items))):
            show = not keyword or keyword in (node.title+' '+node.label).casefold() or any(not n.item.isHidden() for n in node.children)
            item.setHidden(not show)
            if keyword and show:
                item.setExpanded(True)
        if self.items:
            hits = not self.items[0].isHidden()
            self.tip.setVisible(not hits)
            if not hits:
                self.tip.setText('没有匹配的项目。')
            self.tree.setVisible(hits)
        self.controls()

    def selected(self):
        item = self.tree.currentItem()
        return self.nodes[item.data(0,Qt.UserRole)] if item and self.nodes and not item.isHidden() else None

    def track(self,line):
        if not self.nodes or self.search.text() or not self.isEnabled():
            return
        idx = bisect_right(self.lines,line)-1
        # On compact single-line documents the tree selection is less ambiguous.
        if idx>0 and self.lines[idx]==line and self.lines[idx-1]==line:
            return
        n = self.nodes[max(0,idx)]
        while n.parent and n.last_line<line:
            n = n.parent
        if n.item is not self.tree.currentItem():
            self.tree.setCurrentItem(n.item)
            self.tree.scrollToItem(n.item)

    def controls(self):
        n = self.selected()
        self.buttons['delete'].setEnabled(bool(n and n.parent))
        self.buttons['edit'].setEnabled(bool(n and (n.tag not in CONTAINERS or n.key_span)))
        self.buttons['add'].setEnabled(bool(n and (n.tag in CONTAINERS or n.parent)))

    def navigate(self,item,column):
        n = self.selected()
        if n:
            at = n.key_span[0] if n.key_span and column==0 else n.start
            self.jump.emit(n.line,utf16len(self.raw[:at].decode()))

    def context(self, point):
        item = self.tree.itemAt(point)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        menu = QMenu(self)
        for name, label in [('edit','编辑项目…'),('add','添加子项…'),('delete','删除项目…')]:
            action = menu.addAction(self.buttons[name].icon(),label)
            action.setEnabled(self.buttons[name].isEnabled())
            action.triggered.connect(lambda _,op=name:self.act(op))
        menu.exec(self.tree.viewport().mapToGlobal(point))
        menu.deleteLater()

    def act(self, op):
        node = self.selected()
        if not node:
            return
        if op == 'delete':
            if node.parent is None:
                return
            if QMessageBox.question(self,'删除项目',f'确定删除“{node.title}”及其内容？',QMessageBox.Yes|QMessageBox.No,
                                    QMessageBox.No) != QMessageBox.Yes:
                return
            edit = change(self.raw, node, op)
        else:
            if op=='add' and node.tag not in CONTAINERS:
                node = node.parent
                if not node:
                    return
            if op=='edit' and node.tag in CONTAINERS and not node.key_span:
                node.item.setExpanded(not node.item.isExpanded())
                return
            dlg = ValueDialog(self,node,op)
            if dlg.exec() != QDialog.Accepted:
                dlg.deleteLater()
                return
            edit = dlg.edit
            dlg.deleteLater()
        a,b,s = edit
        start = utf16len(self.raw[:a].decode())
        self.replace.emit(start,start + utf16len(self.raw[a:b].decode()),s)
