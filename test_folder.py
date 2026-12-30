"""Exercise folder navigation with real Qt widgets and disposable plist files."""
import os
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from main import Studio
from structure import source


class FolderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle('Fusion')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / '测试 文件夹'
        self.root.mkdir()
        self.a = self.root / 'App 设置.plist'
        self.b = self.root / 'APP2.PLIST'
        self.c = self.root / '列表.bplist'
        self.a.write_bytes(plistlib.dumps({'name': '原始值'}))
        self.b.write_bytes(plistlib.dumps([1, 2]))
        self.c.write_bytes(plistlib.dumps({'enabled': True}, fmt=plistlib.FMT_BINARY))
        self.other = self.root / '子目录'
        self.other.mkdir()
        (self.other / self.a.name).write_bytes(plistlib.dumps('子目录文档'))
        (self.root / '旧.plist.bak').write_bytes(b'ignored')
        (self.root / '备注.txt').write_bytes(b'ignored')
        self.start_window()

    def start_window(self):
        prefs = QSettings(str(self.base / 'options.ini'), QSettings.IniFormat)
        self.w = Studio(settings=prefs)
        self.w.show()
        self.w.activateWindow()
        self.app.processEvents()

    def stop_window(self):
        for doc in self.w.editors():
            doc.document().setModified(False)
        self.w.close()
        self.w.deleteLater()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def tearDown(self):
        self.stop_window()

    def visible(self):
        self.app.processEvents()
        files = self.w.folder.files
        items = (files.item(i) for i in range(files.count()))
        return [item.text() for item in items if not item.isHidden()]

    def click(self, path):
        self.app.processEvents()
        files = self.w.folder.files
        item, = files.findItems(path.name, Qt.MatchExactly)
        files.scrollToItem(item)
        pos = files.visualItemRect(item).center()
        QTest.mouseClick(files.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
        self.app.processEvents()
        self.assertEqual(self.w.editor().path, path)

    def test_file_open_lists_only_siblings(self):
        self.w.open_path(self.a)
        self.assertEqual(self.w.folder.root, self.root)
        self.assertCountEqual(self.visible(), [self.a.name, self.b.name, self.c.name])
        self.assertEqual(self.w.tabs.count(), 1)

    def test_directory_path_opens_panel_without_opening_files(self):
        with patch.object(QMessageBox, 'warning') as warn:
            self.w.open_path(self.root)
            warn.assert_not_called()
        self.assertEqual(self.w.folder.root, self.root)
        self.assertEqual(len(self.visible()), 3)
        self.assertTrue(self.w.folder.files.isVisible())
        self.assertIsNone(self.w.editor().path)

    def test_single_click_switches_without_losing_unsaved_text(self):
        self.w.open_folder(self.root)
        self.click(self.a)
        edited = self.w.editor()
        self.assertTrue(edited.find('原始值'))
        edited.insertPlainText('未保存')
        self.click(self.c)
        self.assertEqual(self.w.editor().kind, 'binary')
        self.click(self.a)
        self.assertIs(self.w.editor(), edited)
        self.assertTrue(edited.modified())
        self.assertIn('未保存', source(edited))
        self.assertEqual(self.w.tabs.count(), 2)
        self.assertEqual(plistlib.loads(self.a.read_bytes()), {'name': '原始值'})

    def test_quick_filter_and_enter(self):
        self.w.open_path(self.a)
        QTest.keyClick(self.w.editor(), Qt.Key_P, Qt.ControlModifier)
        self.app.processEvents()
        search = self.w.folder.search
        self.assertTrue(search.hasFocus())
        QTest.keyClicks(search, 'app2')
        self.assertEqual(self.visible(), [self.b.name])
        QTest.keyClick(search, Qt.Key_Return)
        self.app.processEvents()
        self.assertEqual(self.w.editor().path, self.b)

    def test_switching_tabs_and_keyboard_navigation_are_single_select(self):
        self.w.open_path(self.a)
        self.w.open_path(self.b)
        self.assertEqual(self.w.folder.selected_paths(),[self.b])
        self.w.tabs.setCurrentIndex(0)
        self.assertEqual(self.w.folder.selected_paths(),[self.a])
        self.w.quick_open()
        self.w.folder.search.setText('app')
        QTest.keyClick(self.w.folder.search,Qt.Key_Down)
        self.assertEqual(len(self.w.folder.selected_paths()),1)
        self.assertEqual(self.w.folder.selected_paths()[0],self.w.folder.matches[1])

    def test_open_all_matches_reuses_tabs(self):
        self.w.open_path(self.a)
        self.w.folder.search.setText('aPp')
        self.assertCountEqual(self.visible(), [self.a.name, self.b.name])
        self.w.folder.open_all()
        self.assertCountEqual([doc.path for doc in self.w.editors()], [self.a, self.b])
        self.w.folder.search.clear()
        self.w.folder.open_all()
        self.assertCountEqual([doc.path for doc in self.w.editors()], [self.a, self.b, self.c])

    def test_refresh_after_external_rename(self):
        self.w.open_folder(self.root)
        renamed = self.root / '新名字.plist'
        self.b.rename(renamed)
        self.w.folder.refresh()
        self.assertCountEqual(self.visible(), [self.a.name, renamed.name, self.c.name])
        self.click(renamed)

    def test_restarts_in_last_folder_without_reopening_documents(self):
        self.w.open_path(self.a)
        self.w.open_folder(self.other)
        self.stop_window()
        self.start_window()
        self.assertEqual(self.w.folder.root, self.other)
        self.assertEqual(self.visible(), [self.a.name])
        self.assertTrue(self.w.folder.files.isVisible())
        self.assertEqual(self.w.tabs.count(), 1)
        self.assertIsNone(self.w.editor().path)

    def test_same_name_in_another_folder_is_a_distinct_document(self):
        doc = self.w.open_path(self.a)
        self.w.open_folder(self.other)
        self.click(self.other / self.a.name)
        self.assertIsNot(self.w.editor(), doc)
        self.assertIn('子目录文档', source(self.w.editor()))
        self.assertEqual(self.w.tabs.count(), 2)

    def test_ctrl_multiselect_opens_only_selection(self):
        self.w.open_folder(self.root)
        self.app.processEvents()
        files = self.w.folder.files
        for path in (self.a,self.c):
            item, = files.findItems(path.name,Qt.MatchExactly)
            files.scrollToItem(item)
            QTest.mouseClick(files.viewport(),Qt.LeftButton,Qt.ControlModifier,files.visualItemRect(item).center())
        self.assertIsNone(self.w.editor().path)
        self.w.folder.batch.click()
        self.assertCountEqual([d.path for d in self.w.editors()],[self.a,self.c])
        self.assertEqual(self.w.folder.selected_paths(),[self.w.editor().path])

    def test_hidden_list_follows_current_directory_on_quick_open(self):
        self.w.open_path(self.a)
        self.w.folder.hide_button.click()
        self.w.open_path(self.other/self.a.name)
        self.assertTrue(self.w.folder.isHidden())
        self.w.quick_open()
        self.assertEqual(self.w.folder.root,self.other)
        self.assertEqual(self.visible(),[self.a.name])

    def test_stale_folder_and_empty_search(self):
        self.w.open_folder(self.root)
        self.w.folder.search.setText('no such file')
        self.assertFalse(self.visible())
        self.assertFalse(self.w.folder.batch.isEnabled())
        with patch.object(QMessageBox,'warning') as warn:
            self.assertFalse(self.w.open_folder(self.root/'missing'))
            warn.assert_called_once()
        self.assertEqual(self.w.folder.root,self.root)
        self.w.folder.search.clear()
        self.assertEqual(len(self.visible()),3)

    def test_save_as_immediately_lists_new_file(self):
        self.w.open_folder(self.root)
        path = self.root/'新增.plist'
        self.assertTrue(self.w.write_doc(self.w.editor(),path,'xml'))
        self.assertIn(path.name,self.visible())
        self.assertEqual(self.w.folder.selected_paths(),[path])

    def test_switch_matching_names_and_reuse_open_file(self):
        self.w.open_folder(self.other)
        self.click(self.other/self.a.name)
        sibling = self.base/'同名文件'
        sibling.mkdir()
        path = sibling/self.a.name
        path.write_bytes(self.a.read_bytes())
        self.w.open_folder(sibling)
        self.click(path)
        self.w.tabs.setCurrentIndex(0)
        self.assertEqual(self.w.folder.root,self.other)
        self.assertEqual(self.w.folder.selected_paths(),[self.other/self.a.name])


if __name__ == '__main__':
    unittest.main()
