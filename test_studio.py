import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt, QSettings, QEvent, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog
from main import Studio, TEMPLATE, DEMO, FILTERS
from plist_codec import parse
from structure import source, editable, ValueDialog

class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle('Fusion')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.prefs = QSettings(str(self.root/'prefs.ini'), QSettings.IniFormat)
        self.w = Studio(settings=self.prefs)
        self.w.show()
        self.w.activateWindow()
        self.app.processEvents()
        self.doc = self.w.editor()

    def tearDown(self):
        for doc in self.w.editors():
            doc.document().setModified(False)
        self.w.close()
        self.w.deleteLater()
        self.app.sendPostedEvents(None,QEvent.DeferredDelete)
        self.tmp.cleanup()

    def test_create_and_convert(self):
        self.assertEqual(source(self.doc),TEMPLATE)
        self.doc.insertPlainText('<key>字段😀</key><string>测试 &amp; A\u00a0B</string>')
        self.assertTrue(self.doc.modified())
        p = self.root/'中文 空格.plist'
        with patch.object(QFileDialog,'getSaveFileName',return_value=(str(p),FILTERS['xml'])):
            self.assertTrue(self.w.save())
        self.assertFalse(self.doc.modified())
        self.assertEqual(plistlib.loads(p.read_bytes()),{'字段😀':'测试 & A\u00a0B'})
        q = self.root/'二进制.plist'
        with patch.object(QFileDialog,'getSaveFileName',return_value=(str(q),FILTERS['binary'])):
            self.assertTrue(self.w.save_as('binary'))
        self.assertEqual(self.doc.kind,'binary')
        self.assertEqual(plistlib.loads(q.read_bytes()),plistlib.loads(p.read_bytes()))
        self.assertTrue(q.read_bytes().startswith(b'bplist00'))
        self.assertEqual(self.w.open_path(p).kind,'xml')
        self.assertIs(self.w.open_path(q),self.doc)
        self.assertEqual(self.w.tabs.count(),2)
        self.assertEqual([Path(name) for name in self.w.recent],[p,q])

    def test_binary_preserved_and_reload(self):
        p = self.root/'binary.plist'
        p.write_bytes(plistlib.dumps({'k':'旧'},fmt=plistlib.FMT_BINARY))
        doc = self.w.open_path(p)
        self.assertEqual(self.w.tabs.count(),1)
        self.assertTrue(doc.find('旧'))
        doc.insertPlainText('新')
        self.assertTrue(self.w.save())
        self.assertTrue(p.read_bytes().startswith(b'bplist00'))
        self.assertEqual(plistlib.loads(p.read_bytes()),{'k':'新'})
        p.write_bytes(plistlib.dumps({'k':7}))
        self.w.reload()
        self.assertEqual(doc.kind,'xml')
        self.assertEqual(parse(source(doc)),{'k':7})

    def test_disabled_invalid_write_and_line(self):
        p = self.root/'test.plist'
        raw = b'<plist>\r\n<dict><key>a</key></dict>\r\n</plist>'
        p.write_bytes(raw)
        d = self.w.open_path(p)
        self.assertEqual(d.error.line,2)
        with patch.object(QMessageBox,'warning') as warn:
            self.assertFalse(self.w.save())
            warn.assert_called_once()
        self.assertEqual(p.read_bytes(),raw)
        self.assertEqual(d.textCursor().blockNumber(),1)
        d.setPlainText('<plist>\n<false/>\n</plist>')
        self.assertTrue(self.w.save())
        self.assertEqual(p.read_bytes(), b'<plist>\r\n<false/>\r\n</plist>')

    def test_no_silent_overwrite(self):
        p = self.root/'test.plist'
        p.write_text(TEMPLATE,encoding='utf8')
        d = self.w.open_path(p)
        self.w.jump(5)
        d.insertPlainText('<key>x</key><true/>')
        p.write_bytes(b'updated on disk')
        with patch.object(QMessageBox,'warning',return_value=QMessageBox.No):
            self.assertFalse(self.w.save())
        self.assertEqual(p.read_bytes(),b'updated on disk')
        self.assertTrue(d.modified())
        self.w.new()
        with patch.object(QMessageBox,'warning') as warn:
            self.assertFalse(self.w.write_doc(self.w.editor(),p,'xml'))
            warn.assert_called_once()
        self.assertEqual(p.read_bytes(),b'updated on disk')

    def test_confirm_close_keeps_edits(self):
        self.doc.insertPlainText('<!-- abc -->')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Cancel):
            self.assertFalse(self.w.close_tab(0))
            self.assertFalse(self.w.close())
        self.assertIn('abc',source(self.w.editor()))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Save), \
                patch.object(QFileDialog,'getSaveFileName',return_value=('','')):
            self.assertFalse(self.w.close_tab(0))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.Discard):
            self.assertTrue(self.w.close_tab(0))
        self.assertEqual(self.w.tabs.count(),1)
        self.assertEqual(source(self.w.editor()),TEMPLATE)

    def test_ui_tree_edit_undo(self):
        outline = self.w.outline
        def add():
            dlg = QApplication.activeModalWidget()
            if isinstance(dlg,ValueDialog):
                dlg.key.setText('清单')
                dlg.kind.setCurrentIndex(dlg.kind.findData('array'))
                dlg.accept()
        QTimer.singleShot(20,add)
        outline.act('add')
        self.assertEqual(parse(source(self.doc)),{'清单':[]})
        self.assertEqual(len(outline.nodes),2)
        self.doc.undo()
        self.assertEqual(source(self.doc),TEMPLATE)
        self.assertTrue(self.w.validate())
        self.assertEqual(len(outline.nodes),1)

    def test_special_characters(self):
        s = '<plist><dict><key>k</key><string><![CDATA[a\u2029b]]>&#13;c&#8232;</string></dict></plist>'
        self.doc.setPlainText(editable(s))
        self.w.validate()
        self.assertEqual(parse(source(self.doc)),parse(s))
        dlg = ValueDialog(self.w.outline,self.w.outline.nodes[1],'edit')
        dlg.accept()
        a,b,new = dlg.edit
        raw = self.w.outline.raw
        self.assertEqual((raw[:a]+new.encode()+raw[b:]).decode(),source(self.doc))

    def test_shortcuts_and_themes(self):
        QTest.keyClick(self.doc,Qt.Key_N,Qt.ControlModifier)
        self.assertEqual(self.w.tabs.count(),2)
        doc = self.w.editor()
        QTest.keyClick(doc,Qt.Key_H,Qt.ControlModifier)
        self.assertTrue(self.w.findbar.replacement.isVisible())
        QTest.keyClick(self.w.findbar.query,Qt.Key_Escape)
        self.assertFalse(self.w.findbar.isVisible())
        self.w.actions_map['dark'].trigger()
        self.w.actions_map['wrap'].trigger()
        self.assertFalse(doc.modified())
        self.assertTrue(self.w.dark and self.w.wrap)
        self.doc.close_button.click()
        self.assertEqual(self.w.tabs.count(),1)
        self.assertIs(self.w.editor(),doc)

    def test_format_and_tree_jump(self):
        d = self.w.new(True)
        self.w.pretty()
        self.assertEqual(parse(source(d)),parse(DEMO))
        self.assertIn('\t',source(d))
        self.w.outline.tree.setCurrentItem(self.w.outline.nodes[2].item)
        self.w.outline.navigate(None,0)
        self.assertEqual(d.textCursor().block().text().strip(),'<key>Version</key>')
        d.undo()
        self.assertEqual(source(d),DEMO)
        self.assertFalse(d.modified())

if __name__=='__main__':
    unittest.main()
