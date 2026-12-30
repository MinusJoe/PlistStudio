"""Inline search and replace for a tabbed QPlainTextEdit window."""
from __future__ import annotations

import re
from array import array
from bisect import bisect_left, bisect_right
from collections.abc import Callable

from PySide6.QtCore import QEvent, QRegularExpression, Qt, QTimer
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QWidget,
)


# Substitution syntax is enabled only in regular expression mode.
_TOKEN = re.compile(r"\\(?:\d+|g<[^>]+>|[nrt\\$])|\$(?:\d+|\{[^}]+\}|[$&])")
_ESCAPES = {r"\n": "\n", r"\r": "\r", r"\t": "\t", "\\\\": "\\", r"\$": "$", "$$": "$"}


def _replacement_parts(text: str, expr: QRegularExpression) -> list[str | int]:
    """Check every capture reference before changing the document."""
    parts = []
    end = 0
    for token in _TOKEN.finditer(text):
        parts.append(text[end:token.start()])
        end = token.end()
        item = token.group()
        if item in _ESCAPES:
            parts.append(_ESCAPES[item])
            continue
        if item.startswith(r"\g<"):
            name = item[3:-1]
        elif item.endswith("}"):
            name = item[2:-1]
        else:
            name = "0" if item == "$&" else item[1:]
        if name.isdecimal() and len(name) < 10 and int(name) <= expr.captureCount():
            parts.append(int(name))
        elif name in expr.namedCaptureGroups():
            parts.append(expr.namedCaptureGroups().index(name))
        else:
            raise ValueError(f"找不到捕获组 {item}")
    parts.append(text[end:])
    return parts


class FindBar(QWidget):
    def __init__(self, get_editor: Callable[[], QPlainTextEdit | None], parent=None):
        super().__init__(parent)
        self.setObjectName("findBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFont(QFont("Microsoft YaHei UI", 9))
        self._get_editor = get_editor
        self._editor = None
        self._busy = False
        self._timer = QTimer(self, singleShot=True, interval=170)
        self._timer.timeout.connect(self._scan)
        self.hide()
        self._invalidate()

        def button(text, tip, toggle=False):
            b = QPushButton(text, self)
            b.setCheckable(toggle)
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.installEventFilter(self)
            return b

        self._expand = button("▸", "显示或隐藏替换", True)
        self.query = QLineEdit(self, placeholderText="输入查找内容")
        self.replacement = QLineEdit(self, placeholderText="留空可删除匹配内容")
        for field in (self.query, self.replacement):
            field.setMinimumWidth(110)
            field.installEventFilter(self)
        self.query.setAccessibleName("查找")
        self.replacement.setAccessibleName("替换为")
        self._status = QLabel(self)
        self._status.setFixedWidth(110)
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        previous = button("↑", "上一项  Shift+F3")
        following = button("↓", "下一项  F3")
        close = button("×", "关闭  Esc")
        for b in (previous, following, close, self._expand):
            b.setFixedWidth(28)
            b.setObjectName("symbol")
        self.case = button("区分大小写", "区分大小写", True)
        self.whole = button("全词", "只匹配完整的词", True)
        self.regex = button("正则", "使用正则表达式", True)
        self._replace_title = QLabel("替换", self)
        self._actions = QWidget(self)
        one = button("替换", "替换选中项并查找下一项")
        one.setObjectName("primary")
        all_matches = button("全部替换", "替换当前文档中的所有匹配项")
        self._hint = QLabel(r"捕获组用 $1 或 \1")
        self._hint.hide()
        self._hint.setToolTip(r"用 $1、\1、\g<名称> 引用捕获组，\n 换行，\t 制表符，\\ 反斜杠。")
        actions = QHBoxLayout(self._actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(6)
        for w in (one, all_matches, self._hint):
            actions.addWidget(w)
        actions.addStretch()
        grid = QGridLayout(self)
        grid.setContentsMargins(10, 7, 10, 7)
        grid.setSpacing(6)
        grid.setColumnStretch(2, 1)
        for col, w in enumerate((self._expand, QLabel("查找"), self.query, self._status,
                                 previous, following, self.case, self.whole, self.regex, close)):
            grid.addWidget(w, 0, col)
        grid.addWidget(self._replace_title, 1, 1)
        grid.addWidget(self.replacement, 1, 2)
        grid.addWidget(self._actions, 1, 3, 1, 7)
        self._expand.toggled.connect(self._show_replace)
        self._show_replace(False)
        close.clicked.connect(self.dismiss)
        following.clicked.connect(lambda: self.step(False))
        previous.clicked.connect(lambda: self.step(True))
        one.clicked.connect(lambda: self._replace(False))
        all_matches.clicked.connect(lambda: self._replace(True))
        self.query.textChanged.connect(self._invalidate)
        for b in (self.case, self.whole, self.regex):
            b.toggled.connect(self._invalidate)
        self.regex.toggled.connect(self._hint.setVisible)
        self.set_dark(False)

    def set_dark(self, dark: bool):
        bg, field, fg, border, hover, selected, accent, self._error = (
            ("#202838", "#171d28", "#e2e8f0", "#3d4a60", "#2c394e", "#194d4c", "#71ded3", "#ff998d")
            if dark else
            ("#f5f7fa", "#ffffff", "#24334b", "#cfd8e4", "#e5ebf1", "#d9f4ef", "#007e78", "#b42318")
        )
        self.setStyleSheet(f"""
            QWidget#findBar {{ background: {bg}; border-top: 1px solid {border}; }}
            #findBar QLabel {{ color: {fg}; background: transparent; border: 0; }}
            #findBar QPushButton, #findBar QLineEdit {{
                color: {fg}; background: {field}; border: 1px solid {border};
                border-radius: 4px; padding: 0 8px; min-height: 27px;
            }}
            #findBar QLineEdit {{ selection-background-color: #007e78; selection-color: white; }}
            #findBar QPushButton#symbol {{ font: 15px "Segoe UI"; padding: 0; border-color: transparent; background: transparent; }}
            #findBar QPushButton:hover {{ background: {hover}; }}
            #findBar QPushButton:checked {{ color: {accent}; background: {selected}; border-color: {accent}; }}
            #findBar QPushButton#primary {{ color: white; background: #007e78; border-color: #007e78; }}
            #findBar QPushButton#primary:hover {{ background: #006d68; }}
            #findBar QLineEdit:focus, #findBar QPushButton:focus {{ border-color: {accent}; }}
        """)

    def _show_replace(self, visible):
        self._expand.setText("▾" if visible else "▸")
        for w in (self._replace_title, self.replacement, self._actions):
            w.setVisible(visible)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                self.dismiss()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and isinstance(obj, QLineEdit):
                backward = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                if obj is self.replacement and not backward:
                    self._replace(False)
                else:
                    self.step(backward)
                return True
        return super().eventFilter(obj, event)

    def sync_editor(self):
        editor = self._get_editor()
        if editor is self._editor:
            return
        if self._editor is not None:
            try:
                self._editor.textChanged.disconnect(self._invalidate)
                self._editor.cursorPositionChanged.disconnect(self._cursor_moved)
                self._editor.selectionChanged.disconnect(self._cursor_moved)
            except (RuntimeError, TypeError):
                pass  # Closing a tab can delete the previous editor first.
        self._editor = editor
        if editor is not None:
            editor.textChanged.connect(self._invalidate)
            editor.cursorPositionChanged.connect(self._cursor_moved)
            editor.selectionChanged.connect(self._cursor_moved)
        self._invalidate()

    def open_panel(self, replace: bool = False):
        self.sync_editor()
        if self._editor is not None:
            cursor = self._editor.textCursor()
            if cursor.hasSelection() and cursor.selectionEnd() - cursor.selectionStart() <= 4096:
                text = cursor.selectedText()
                if "\u2029" not in text and (self._dirty or self._current(cursor) is None):
                    self.query.setText(QRegularExpression.escape(text) if self.regex.isChecked() else text)
        self._expand.setChecked(replace)
        self.show()
        self.query.setFocus()
        self.query.selectAll()
        self._scan()
        if self._starts:
            self._counts()

    def dismiss(self):
        self.hide()
        self._timer.stop()
        editor = self._get_editor()
        if editor is not None:
            editor.setFocus()

    def _report(self, text, error=False):
        self._status.setToolTip(text)
        self._status.setStyleSheet(f"color: {self._error};" if error else "")
        self._status.setText(self._status.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 108))

    def _invalidate(self, *_):
        if self._busy:
            return
        self._dirty = True
        self._source = ""
        self._zero = None
        self._starts, self._ends = array("i"), array("i")
        if not self.isHidden():
            self._report("")
            self._timer.start()

    def _scan(self):
        self._timer.stop()
        if not self._dirty:
            return
        self._dirty = False
        text = self.query.text()
        if self._editor is None or not text:
            self._report("")
            return
        pattern = text if self.regex.isChecked() else QRegularExpression.escape(text)
        # PCRE's \C matches a single UTF-16 code unit and could leave a broken
        # surrogate pair in the document when a single occurrence is replaced.
        if self.regex.isChecked() and re.search(r"(?<!\\)(?:\\\\)*\\C", pattern):
            self._report(r"不支持 \C，请用 . 匹配完整字符", True)
            return
        if self.whole.isChecked():
            pattern = r"(?<!\w)(?:" + pattern + r")(?!\w)"
        opt = QRegularExpression.PatternOption
        options = opt.UseUnicodePropertiesOption | opt.MultilineOption
        if not self.case.isChecked():
            options |= opt.CaseInsensitiveOption
        self._expression = QRegularExpression(pattern, options)
        if not self._expression.isValid():
            self._report("正则有误 · " + self._expression.errorString(), True)
            return
        # Both QRegularExpression and QTextCursor use UTF-16 offsets. Keep the
        # original non-breaking spaces, which toPlainText() would normalize.
        self._source = self._editor.document().toRawText().replace("\u2029", "\n")
        results = self._expression.globalMatch(self._source)
        while results.hasNext():
            match = results.next()
            self._starts.append(match.capturedStart())
            self._ends.append(match.capturedEnd())
        if not results.isValid():
            self._starts, self._ends = array("i"), array("i")
            self._report("正则匹配失败", True)
            return
        self._counts()

    def _current(self, cursor):
        if not cursor.hasSelection():
            return self._zero
        a, b = cursor.selectionStart(), cursor.selectionEnd()
        i = bisect_right(self._starts, a) - 1
        if i >= 0 and self._starts[i] == a and self._ends[i] == b:
            return i
        return None

    def _cursor_moved(self):
        self._zero = None
        if not self.isHidden() and not self._busy and not self._dirty and self._starts:
            self._counts()

    def _counts(self):
        n = len(self._starts)
        i = self._current(self._editor.textCursor())
        self._report(f"{i+1} / {n}" if i is not None else (f"共 {n} 项" if n else "无匹配项"))

    def _select(self, index):
        i = index % len(self._starts)
        cursor = self._editor.textCursor()
        cursor.setPosition(self._starts[i])
        cursor.setPosition(self._ends[i], QTextCursor.MoveMode.KeepAnchor)
        self._editor.setTextCursor(cursor)
        self._zero = i if self._starts[i] == self._ends[i] else None
        if hasattr(self._editor, "reveal_cursor"):
            self._editor.reveal_cursor()
        self._editor.ensureCursorVisible()
        self._counts()

    def step(self, backward: bool = False):
        self.sync_editor()
        if self._editor is None:
            return
        if not self.query.text():
            self.open_panel()
            return
        self._scan()
        if not self._starts:
            if self.isHidden():
                self.show()
                self.query.setFocus()
            return
        cursor = self._editor.textCursor()
        i = self._current(cursor)
        if i is not None:
            self._select(i + (-1 if backward else 1))
        elif backward:
            self._select(bisect_right(self._ends, cursor.selectionStart()) - 1)
        else:
            self._select(bisect_left(self._starts, cursor.selectionEnd()))

    def _replace(self, replace_all):
        self.sync_editor()
        self._scan()
        if not self._starts or self._editor.isReadOnly():
            return
        cursor = self._editor.textCursor()
        i = self._current(cursor)
        if not replace_all and i is None:
            self.step()
            return
        value = self.replacement.text()
        try:
            parts = _replacement_parts(value, self._expression) if self.regex.isChecked() else [value]
        except ValueError as exc:
            self._report(str(exc), True)
            return

        def expand(match):
            return "".join(p if isinstance(p, str) else (match.captured(p) or "") for p in parts)

        count = len(self._starts)
        if replace_all:
            # Construct the result once, avoiding repeated document relayout
            # and any rescanning of replacement text during the operation.
            encoded = self._source.encode("utf-16-le")
            out = bytearray()
            end = 0
            matches = self._expression.globalMatch(self._source)
            while matches.hasNext():
                m = matches.next()
                out.extend(encoded[end:2*m.capturedStart()])
                out.extend(expand(m).encode("utf-16-le"))
                end = 2*m.capturedEnd()
            out.extend(encoded[end:])
            value = out.decode("utf-16-le")
            if value == self._source:
                self._report("内容未变")
                return
            cursor.select(QTextCursor.SelectionType.Document)
        else:
            zero = self._starts[i] == self._ends[i]
            match = self._expression.match(self._source, self._starts[i])
            if (match.capturedStart(), match.capturedEnd()) != (self._starts[i], self._ends[i]):
                # A non-empty alternative may follow a zero-width match at the same offset.
                matches = self._expression.globalMatch(self._source)
                for _ in range(i+1):
                    match = matches.next()
            value = expand(match)
        self._busy = True
        cursor.beginEditBlock()
        try:
            cursor.insertText(value)
        finally:
            cursor.endEditBlock()
            self._busy = False
        if replace_all:
            cursor.setPosition(min(self._starts[0], cursor.document().characterCount() - 1))
        self._editor.setTextCursor(cursor)
        self._invalidate()
        self._scan()
        if replace_all:
            self._report(f"已替换 {count} 项")
        elif self._starts:
            self._select(bisect_left(self._starts, cursor.position() + int(zero)))
        else:
            self._report("已替换 1 项")
