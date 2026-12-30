"""Run the editor interaction tests with python -m unittest -v test_editing."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from editor import CodeEditor
from findbar import FindBar


class EditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = CodeEditor()
        self.active = self.editor
        self.bar = FindBar(lambda: self.active)
        self.editor.show()
        self.bar.open_panel(replace=True)
        self.app.processEvents()

    def tearDown(self):
        self.active = None
        self.bar.sync_editor()
        for widget in (self.bar, self.editor):
            widget.close()
            widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def place(self, pos, end=None):
        cursor = self.editor.textCursor()
        cursor.setPosition(pos)
        if end is not None:
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)

    def replace_all(self):
        button = next(b for b in self.bar.findChildren(QPushButton) if b.text() == "全部替换")
        button.click()

    def test_enter_between_paired_tags_and_undo(self):
        for name, leading, indent in (("dict", "", "\t"), ("array", "    ", "        ")):
            with self.subTest(name=name):
                start, end = f"{leading}<{name}>", f"</{name}>"
                self.editor.setPlainText(start + end)
                self.place(len(start))
                QTest.keyClick(self.editor, Qt.Key.Key_Return)
                self.assertEqual(self.editor.toPlainText(), f"{start}\n{indent}\n{leading}{end}")
                cursor = self.editor.textCursor()
                self.assertEqual((cursor.blockNumber(), cursor.positionInBlock()), (1, len(indent)))
                self.editor.undo()
                self.assertEqual(self.editor.toPlainText(), start + end)

    def test_tab_selection_excludes_end_at_start_of_next_line(self):
        self.editor.setPlainText("a\nb\nc")
        self.place(4, 0)  # Reverse selection, including the newline after b.
        QTest.keyClick(self.editor, Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "\ta\n\tb\nc")
        cursor = self.editor.textCursor()
        self.assertLess(cursor.position(), cursor.anchor())
        QTest.keyClick(self.editor, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.editor.toPlainText(), "a\nb\nc")
        self.editor.undo()
        self.assertEqual(self.editor.toPlainText(), "\ta\n\tb\nc")
        self.editor.undo()
        self.assertEqual(self.editor.toPlainText(), "a\nb\nc")

    def test_wrap_and_line_navigation_preserve_text(self):
        text = "head\none\u00a0two\u2028three\nend"
        self.editor.setPlainText(text)
        self.editor.set_wrap(True)
        self.assertEqual(self.editor.lineWrapMode(), self.editor.LineWrapMode.WidgetWidth)
        self.place(self.editor.document().findBlockByNumber(2).position())
        self.editor.set_wrap(False)
        self.assertEqual(self.editor.lineWrapMode(), self.editor.LineWrapMode.NoWrap)
        self.assertEqual(self.editor.textCursor().block().text(), "end")
        self.assertEqual(self.editor.toPlainText(), text)

    def test_search_reveals_nested_fold_without_expanding_siblings(self):
        text = ("<array>\n<dict>\n<key>名</key>\n<string>🧩</string>\n</dict>\n"
                "<array>\n<true/>\n</array>\n</array>")
        self.editor.setPlainText(text)
        block = self.editor.document().findBlockByNumber
        self.editor.fold_all()
        self.assertFalse(block(3).isVisible())
        self.bar.query.setText("🧩")
        self.bar.step()
        self.assertEqual(self.editor.textCursor().selectedText(), "🧩")
        self.assertTrue(block(3).isVisible())
        self.assertTrue(block(5).isVisible())
        self.assertFalse(block(6).isVisible())
        self.editor.unfold_all()
        self.assertTrue(block(6).isVisible())
        self.assertEqual(self.editor.toPlainText(), text)

    def test_selection_prefill_wraparound_and_escape(self):
        self.editor.setPlainText("字🧩Abc ABCabc abc")
        self.place(3, 6)  # A non-BMP character takes two UTF-16 positions in Qt.
        self.bar.open_panel()
        self.assertEqual(self.bar.query.text(), "Abc")
        self.bar.whole.setChecked(True)
        QTest.keyClick(self.bar.query, Qt.Key.Key_Return)
        self.assertEqual(self.editor.textCursor().selectionStart(), 14)
        self.bar.whole.setChecked(False)
        QTest.keyClick(self.bar.query, Qt.Key.Key_Return)
        self.assertEqual(self.editor.textCursor().selectedText(), "Abc")
        QTest.keyClick(self.bar.query, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.editor.textCursor().selectionStart(), 14)
        self.bar.case.setChecked(True)
        self.bar.step()
        self.assertEqual(self.editor.textCursor().selectedText(), "Abc")
        QTest.keyClick(self.bar.query, Qt.Key.Key_Escape)
        self.assertTrue(self.bar.isHidden())

    def test_replace_once_then_delete_all_and_undo(self):
        self.editor.setPlainText("🐍键 键 键")
        self.bar.query.setText("键")
        self.bar.replacement.setText("新值")
        self.bar.step()
        QTest.keyClick(self.bar.replacement, Qt.Key.Key_Return)
        self.assertEqual(self.editor.toPlainText(), "🐍新值 键 键")
        self.assertEqual(self.editor.textCursor().selectedText(), "键")
        self.bar.replacement.clear()
        self.replace_all()
        self.assertEqual(self.editor.toPlainText(), "🐍新值  ")
        self.editor.undo()
        self.assertEqual(self.editor.toPlainText(), "🐍新值 键 键")
        self.editor.undo()
        self.assertEqual(self.editor.toPlainText(), "🐍键 键 键")

    def test_capture_groups_and_errors_are_atomic(self):
        original = "v12\u00a0v34"
        self.editor.setPlainText(original)
        self.bar.regex.setChecked(True)
        self.bar.query.setText("(")
        self.replace_all()
        self.assertEqual(self.editor.toPlainText(), original)
        self.bar.query.setText(r"(?<prefix>v)(\d+)")
        self.bar.replacement.setText("$3")
        self.replace_all()
        self.assertFalse(self.editor.document().isUndoAvailable())
        self.bar.replacement.setText(r"\g<prefix>[$2]\n\1")
        self.replace_all()
        self.assertEqual(self.editor.toPlainText(), "v[12]\nv\u00a0v[34]\nv")
        self.editor.undo()
        self.assertEqual(self.editor.toPlainText(), original)

    def test_zero_width_navigation_and_replacement(self):
        self.editor.setPlainText("abc\ndef")
        self.bar.regex.setChecked(True)
        self.bar.query.setText("^")
        for position in (0, 4, 0):
            self.bar.step()
            self.assertEqual(self.editor.textCursor().position(), position)
        self.bar.replacement.setText("> ")
        self.replace_all()
        self.assertEqual(self.editor.toPlainText(), "> abc\n> def")

    def test_switching_editors_invalidates_old_matches(self):
        self.editor.setPlainText("A A")
        self.bar.query.setText("A")
        self.bar.step()
        self.active = CodeEditor(self.editor)
        self.active.setPlainText("B A")
        self.bar.sync_editor()
        self.bar.replacement.setText("C")
        self.replace_all()
        self.assertEqual(self.active.toPlainText(), "B C")
        self.assertEqual(self.editor.toPlainText(), "A A")


if __name__ == "__main__":
    unittest.main()
