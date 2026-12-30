"""The XML document editor, syntax highlighting and folding gutter."""
from __future__ import annotations

import re
from bisect import bisect_left

from PySide6.QtCore import QPointF, QRect, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPalette, QPen, QSyntaxHighlighter, QTextBlock,
    QTextCharFormat, QTextCursor, QTextFormat,
)
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QTextEdit, QWidget


_LIGHT = {
    "base": "#ffffff", "text": "#24334b", "current": "#f0f6ff", "select": "#c2dcff",
    "gutter": "#f8fafd", "edge": "#e2e8f1", "number": "#8290a5", "active": "#2355c4",
    "alert": "#ce3949", "warning": "#ffeded",
    "tag": "#45638c", "group": "#3654a5", "bracket": "#7586a1",
    "key": "#2355c4", "string": "#007e78", "number_value": "#b65114",
    "bool": "#8a3baa", "date": "#a43b76", "data": "#805a2b", "entity": "#bf5718",
    "meta": "#79869d", "comment": "#6d8096", "attr": "#7750aa",
}
_DARK = {
    "base": "#171d28", "text": "#dde7f7", "current": "#202c40", "select": "#354e73",
    "gutter": "#151b25", "edge": "#29364a", "number": "#73849e", "active": "#95c5ff",
    "alert": "#ff8692", "warning": "#442832",
    "tag": "#95b3d7", "group": "#82afe8", "bracket": "#72839e",
    "key": "#9fc6ff", "string": "#68d5bb", "number_value": "#ffb269",
    "bool": "#d89bff", "date": "#f69dc3", "data": "#d2b58b", "entity": "#ffab6f",
    "meta": "#94a4bb", "comment": "#8296af", "attr": "#c5a6fa",
}

_TOKEN = re.compile(
    r"(?P<comment><!--.*?(?:-->|$))|(?P<cdata><!\[CDATA\[.*?(?:\]\]>|$))"
    r"|(?P<meta><\?.*?\?>|<!DOCTYPE[^>]*>)"
    r"|(?P<tag><(?P<close>/)?(?P<name>[\w:.-]++)(?P<attrs>[^<>]*?)(?P<empty>/)?>)"
    r"|(?P<entity>&(?:#x[\da-fA-F]+|#\d+|\w+);)"
)
_ATTRIBUTE = re.compile(r"""([\w:.-]+)\s*=\s*("[^"]*"|'[^']*')""")
_NON_BMP = re.compile(r"[\U00010000-\U0010ffff]")
_VALUE_STYLES = ("text", "key", "string", "number_value", "date", "data")
_STYLE_IDS = {"key": 1, "string": 2, "integer": 3, "real": 3, "date": 4, "data": 5}


class _Highlighter(QSyntaxHighlighter):
    def configure(self, colors: dict[str, str]) -> None:
        self._formats = {}
        for name, color in colors.items():
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if name in ("key", "bool"):
                fmt.setFontWeight(QFont.Weight.DemiBold)
            if name == "comment":
                fmt.setFontItalic(True)
            self._formats[name] = fmt
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        # Python string indices count code points; QTextCursor uses UTF-16.
        astral = [m.start() for m in _NON_BMP.finditer(text)] if not text.isascii() else []

        def mark(a: int, b: int, style: str) -> None:
            if b <= a:
                return
            if astral:
                a += bisect_left(astral, a)
                b += bisect_left(astral, b)
            self.setFormat(a, b - a, self._formats[style])

        # Low bits hold the scalar type, higher bits a continued comment/CDATA.
        previous = max(0, self.previousBlockState())
        scalar, mode = previous & 7, previous & ~7
        pos = 0
        if mode:
            delimiter = "-->" if mode == 8 else "]]>"
            end = text.find(delimiter)
            pos = len(text) if end < 0 else end + 3
            mark(0, pos, "comment" if mode == 8 else "string")
            if end >= 0:
                mode = 0
        for token in _TOKEN.finditer(text, pos):
            a, b = token.span()
            if scalar:
                mark(pos, a, _VALUE_STYLES[scalar])
            kind = token.lastgroup
            if kind == "tag":
                name = token["name"]
                style = "group" if name in ("plist", "array", "dict") else "tag"
                if name in ("true", "false"):
                    style = "bool"
                mark(a, b, "bracket")
                mark(*token.span("name"), style)
                scalar = 0 if token["close"] or token["empty"] else _STYLE_IDS.get(name, 0)
                if token["attrs"]:
                    for attr in _ATTRIBUTE.finditer(text, *token.span("attrs")):
                        mark(*attr.span(1), "attr")
                        mark(*attr.span(2), "string")
            elif kind == "comment":
                mark(a, b, "comment")
                if not token[0].endswith("-->"):
                    mode = 8
            elif kind == "cdata":
                mark(a, b, "string")
                if not token[0].endswith("]]>"):
                    mode = 16
            else:
                mark(a, b, kind)
            pos = b
        if scalar:
            mark(pos, len(text), _VALUE_STYLES[scalar])
        self.setCurrentBlockState(scalar | mode)


_GROUP = re.compile(
    r"<!--.*?(?:-->|\Z)|<!\[CDATA\[.*?(?:\]\]>|\Z)|<(/?)(dict|array)\s*>", re.S
)


def _fold_ranges(text: str) -> dict[int, int]:
    """Map each fold heading to the last block hidden beneath it."""
    stack = []
    folds = {}
    line = previous = 0
    for token in _GROUP.finditer(text):
        if not token[2]:
            continue
        line += text.count("\n", previous, token.start())
        previous = token.start()
        if not token[1]:
            stack.append((token[2], line))
        elif stack:
            name, header = stack.pop()
            if name == token[2] and header < line:
                folds[header] = line
    return folds


class _Gutter(QWidget):
    """A click in the numbers selects lines; the chevrons toggle folds."""

    def __init__(self, editor: CodeEditor):
        super().__init__(editor)
        self.editor = editor
        self.setMouseTracking(True)
        self._anchor = None

    def paintEvent(self, event):
        self.editor._draw_gutter(event.rect())

    def _line_at(self, event):
        y = event.position().y()
        for block, top, bottom in self.editor._rows():
            if top <= y < bottom:
                return block
        return None

    def _select(self, block):
        first, last = sorted((self._anchor, block.blockNumber()))
        doc = self.editor.document()
        c = QTextCursor(doc.findBlockByNumber(first))
        after = doc.findBlockByNumber(last + 1)
        c.setPosition(after.position() if after.isValid() else doc.characterCount() - 1,
                      QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(c)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        block = self._line_at(event)
        if block is None:
            return
        self.editor.setFocus()
        if event.position().x() >= self.width() - self.editor._fold_width:
            self.editor._toggle(block.blockNumber())
        else:
            self._anchor = block.blockNumber()
            self._select(block)

    def mouseMoveEvent(self, event):
        block = self._line_at(event)
        hand = (block is not None and block.blockNumber() in self.editor._folds
                and event.position().x() >= self.width() - self.editor._fold_width)
        self.setCursor(Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor)
        if self._anchor is not None and block is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._select(block)

    def mouseReleaseEvent(self, event):
        self._anchor = None


class CodeEditor(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CodeEditor")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setCenterOnScroll(False)
        self.document().setDocumentMargin(10)
        self._colors = _LIGHT
        self._error = None
        self._folds: dict[int, int] = {}
        self._folded: set[int] = set()
        self._anchors: list[QTextBlock] = []
        self._gutter = _Gutter(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._refresh_folds)
        self._highlight = _Highlighter(self.document())
        self.set_font_size(11)
        self.set_dark(False)
        self.blockCountChanged.connect(self._width)
        self.updateRequest.connect(self._scrolled)
        self.cursorPositionChanged.connect(self._cursor_changed)
        self.document().contentsChange.connect(self._changed)

    def set_dark(self, dark: bool) -> None:
        self._colors = colors = _DARK if dark else _LIGHT
        palette = self.palette()
        for role, name in (("Base", "base"), ("Text", "text"), ("Highlight", "select"),
                           ("HighlightedText", "text")):
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(colors[name]))
        self.setPalette(palette)
        # Reformatting emits textChanged even when no source text was edited.
        with QSignalBlocker(self):
            self._highlight.configure(colors)
        self._refresh_lines()

    def set_font_size(self, size: int) -> None:
        font = QFont("Consolas", size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        font.setPointSize(max(8, size - 1))
        self._gutter.setFont(font)
        self._width()

    def set_wrap(self, enabled: bool) -> None:
        mode = self.LineWrapMode.WidgetWidth if enabled else self.LineWrapMode.NoWrap
        if self.lineWrapMode() != mode:
            self.setLineWrapMode(mode)
            self.ensureCursorVisible()
            self._gutter.update()

    def toPlainText(self) -> str:
        # Qt's normal plain-text export also replaces nonbreaking spaces and
        # U+2028 line separators in plist strings. Only convert block boundaries.
        return self.document().toRawText().replace("\u2029", "\n")

    def setPlainText(self, text: str) -> None:
        self._folded.clear()
        self._anchors.clear()
        self._folds.clear()
        super().setPlainText(text)

    def set_error_line(self, line: int | None) -> None:
        self._error = line - 1 if line is not None and line > 0 else None
        self._refresh_lines()

    def _cursor_changed(self):
        if not self.textCursor().block().isVisible():
            self.reveal_cursor()
        self._refresh_lines()

    def _refresh_lines(self):
        items = []
        for line, color in ((self.textCursor().blockNumber(), "current"), (self._error, "warning")):
            if line is not None and line < self.blockCount():
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(self.document().findBlockByNumber(line))
                selection.format.setBackground(QColor(self._colors[color]))
                selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                items.append(selection)
        self.setExtraSelections(items)
        self._gutter.update()

    def _width(self, *_):
        metrics = self._gutter.fontMetrics()
        self._fold_width = max(21, metrics.height())
        digits = max(2, len(str(self.blockCount())))
        width = 21 + digits * metrics.horizontalAdvance("9") + self._fold_width
        self.setViewportMargins(width, 0, 0, 0)
        self._gutter.setGeometry(0, 0, width, self.viewport().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._gutter.resize(self._gutter.width(), self.viewport().height())

    def _scrolled(self, rect, dy):
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if self.viewport().height() != self._gutter.height():
            self._gutter.resize(self._gutter.width(), self.viewport().height())

    def _rows(self):
        block = self.firstVisibleBlock()
        if not block.isValid():
            return
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid() and top < self.viewport().height():
            line = block.blockNumber()
            if block.isVisible():
                bottom = top + self.blockBoundingRect(block).height()
                if bottom > 0:
                    yield block, int(top), int(bottom)
                top = bottom
            if line in self._folded and line in self._folds:
                block = self.document().findBlockByNumber(self._folds[line] + 1)
            else:
                block = block.next()

    def _draw_gutter(self, rect):
        p = QPainter(self._gutter)
        colors, width = self._colors, self._gutter.width()
        height = self.fontMetrics().height()
        p.fillRect(rect, QColor(colors["gutter"]))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.textCursor().blockNumber()
        for block, top, bottom in self._rows():
            if top > rect.bottom() or bottom < rect.top():
                continue
            line = block.blockNumber()
            y = top + height / 2
            if line == active:
                p.fillRect(0, top, width, bottom - top, QColor(colors["current"]))
            if line == self._error:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(colors["alert"]))
                p.drawEllipse(QPointF(7, y), 3.2, 3.2)
            color = "alert" if line == self._error else "active" if line == active else "number"
            p.setPen(QColor(colors[color]))
            p.drawText(QRect(0, top, width - self._fold_width - 5, height),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(line + 1))
            if line in self._folds:
                closed = line in self._folded
                pen = QPen(QColor(colors["active" if closed else "number"]), 1.5)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                x = width - self._fold_width / 2
                if closed:
                    p.drawLine(QPointF(x-2, y-3.5), QPointF(x+1.5, y))
                    p.drawLine(QPointF(x-2, y+3.5), QPointF(x+1.5, y))
                else:
                    p.drawLine(QPointF(x-3.5, y-1.5), QPointF(x, y+2))
                    p.drawLine(QPointF(x+3.5, y-1.5), QPointF(x, y+2))
        p.fillRect(width - 1, rect.y(), 1, rect.height(), QColor(colors["edge"]))
        p.end()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._folded:
            return
        p = QPainter(self.viewport())
        p.setPen(QColor(self._colors["active"]))
        p.setFont(self._gutter.font())
        for block, top, bottom in self._rows():
            line = block.blockNumber()
            if line in self._folded and line in self._folds:
                c = QTextCursor(block)
                c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                rect = self.cursorRect(c)
                p.drawText(QRect(rect.right() + 14, rect.top(), 180, rect.height()),
                           Qt.AlignmentFlag.AlignVCenter, f"⋯  {self._folds[line] - line} 行")
        p.end()

    def _changed(self, position, removed, added):
        if added or removed:
            self._timer.start(120)

    def _refresh_folds(self):
        self._timer.stop()
        self._folds = _fold_ranges(self.toPlainText())
        if self._anchors:
            # QTextBlock handles move with their text when lines are inserted above them.
            line = self.textCursor().blockNumber()
            self._folded = {b.blockNumber() for b in self._anchors
                            if b.isValid() and b.blockNumber() in self._folds
                            and not b.blockNumber() < line <= self._folds[b.blockNumber()]}
            self._apply_folds()
        self._gutter.update()

    def _toggle(self, line):
        if self._timer.isActive():
            self._refresh_folds()
        if line in self._folds:
            self._folded.symmetric_difference_update({line})
            self._apply_folds()

    def fold_all(self) -> None:
        if self._timer.isActive():
            self._refresh_folds()
        self._folded = set(self._folds)
        self._apply_folds()

    def unfold_all(self) -> None:
        if self._folded:
            self._folded.clear()
            self._apply_folds()

    def reveal_cursor(self) -> None:
        if self._folded:
            if self._timer.isActive():
                self._refresh_folds()
            c = self.textCursor()
            start = self.document().findBlock(c.selectionStart()).blockNumber()
            end = self.document().findBlock(c.selectionEnd()).blockNumber()
            covering = {k for k in self._folded if k < end and self._folds[k] >= start}
            if covering:
                self._folded.difference_update(covering)
                self._apply_folds()
        self.ensureCursorVisible()

    def _apply_folds(self):
        doc = self.document()
        self._anchors = [doc.findBlockByNumber(i) for i in self._folded]
        until = -1
        block = doc.firstBlock()
        cursor_line = self.textCursor().blockNumber()
        destination = None
        while block.isValid():
            line = block.blockNumber()
            visible = line > until
            if visible and line in self._folded:
                until = self._folds[line]
                if line < cursor_line <= until:
                    destination = block
            if visible != block.isVisible():
                block.setVisible(visible)
                block.setLineCount(max(1, block.layout().lineCount()) if visible else 0)
            block = block.next()
        if destination is not None:
            c = QTextCursor(destination)
            c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            self.setTextCursor(c)
        doc.markContentsDirty(0, doc.characterCount())
        layout = doc.documentLayout()
        layout.documentSizeChanged.emit(layout.documentSize())
        self.viewport().update()
        self._gutter.update()

    def _indent(self, outdent: bool):
        c, doc = self.textCursor(), self.document()
        if not outdent and not c.hasSelection():
            c.insertText("\t")
            return
        start, end = c.selectionStart(), c.selectionEnd()
        first = doc.findBlock(start).blockNumber()
        last = doc.findBlock(max(start, end - 1)).blockNumber()
        reverse = c.position() < c.anchor()
        selected = c.hasSelection()
        c.beginEditBlock()
        for n in range(last, first - 1, -1):
            block = doc.findBlockByNumber(n)
            cursor = QTextCursor(block)
            at = cursor.position()
            if outdent:
                match = re.match(r"\t| {1,4}", block.text())
                if not match:
                    continue
                count = match.end()
                cursor.setPosition(at + count, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
                if at <= start:
                    start = max(at, start - count)
                end = max(at, end - count)
            else:
                cursor.insertText("\t")
                start += int(at < start)
                end += 1
        c.endEditBlock()
        c.setPosition(end if reverse else start)
        if selected:
            c.setPosition(start if reverse else end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(c)

    def _newline(self):
        c = self.textCursor()
        c.beginEditBlock()
        c.removeSelectedText()
        prefix, suffix = QTextCursor(c), QTextCursor(c)
        prefix.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        suffix.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        before, after = prefix.selectedText(), suffix.selectedText()
        indent = re.match(r"[ \t]*", before)[0]
        group = re.search(r"<(array|dict)\s*>\s*$", before)
        unit = "    " if indent.startswith(" ") else "\t"
        c.insertBlock()
        c.insertText(indent + (unit if group else ""))
        if group and after.startswith(f"</{group[1]}>"):
            pos = c.position()
            c.insertBlock()
            c.insertText(indent)
            c.setPosition(pos)
        c.endEditBlock()
        self.setTextCursor(c)

    def keyPressEvent(self, event):
        if not self.isReadOnly() and event.modifiers() in (Qt.KeyboardModifier.NoModifier,
                                                           Qt.KeyboardModifier.ShiftModifier):
            key = event.key()
            if key in (Qt.Key.Key_Backtab, Qt.Key.Key_Tab):
                self._indent(key == Qt.Key.Key_Backtab or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._newline()
                return
        super().keyPressEvent(event)
