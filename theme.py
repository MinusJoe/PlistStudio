from PySide6.QtGui import QPalette, QColor
from PySide6.QtWidgets import QApplication

def apply_theme(dark):
    if dark:
        bg,entry,bar,alt,ink,muted,edge,accent,chosen,hover,scroll = (
            '#171d28','#171d28','#202838','#242d3e','#e1e9f6','#a4b4c9','#354155',
            '#61d9c7','#154442','#2a374b','#45536b')
    else:
        bg,entry,bar,alt,ink,muted,edge,accent,chosen,hover,scroll = (
            '#ffffff','#ffffff','#f8fafc','#edf1f6','#24334b','#607189','#dce3ed',
            '#007971','#d9f2ee','#e8eef5','#c6d0dc')
    app = QApplication.instance()
    pal = app.style().standardPalette()
    for role,c in [('Window',bar),('WindowText',ink),('Text',ink),('Base',entry),('AlternateBase',alt),
                   ('Button',bar),('ButtonText',ink),('Highlight',chosen),('HighlightedText',ink),
                   ('ToolTipBase',bg),('ToolTipText',ink),('Link',accent),('PlaceholderText',muted)]:
        pal.setColor(getattr(QPalette,role), QColor(c))
    for role in (QPalette.ButtonText,QPalette.Text,QPalette.WindowText):
        pal.setColor(QPalette.Disabled,role,QColor('#607088' if dark else '#a7b3c2'))
    app.setPalette(pal)
    app.setStyleSheet(f"""
        QMainWindow, QDialog {{ background: {bar}; }}
        QMenuBar {{ background:{bg}; border-bottom:1px solid {edge}; padding:2px 5px; }}
        QMenuBar::item {{ padding:4px 10px; border-radius:4px; background:transparent; }}
        QMenuBar::item:selected, QMenuBar::item:pressed {{background:{hover};}}
        QMenu {{ background:{bg}; border:1px solid {edge}; padding:5px; }}
        QMenu::item {{ padding:6px 23px 6px 25px; border-radius:3px; }}
        QMenu::separator {{ height:1px; background:{edge}; margin:4px 7px; }}
        QMenu::item:selected {{ background:{chosen}; color:{ink}; }}
        QToolBar {{ background:{bg}; border:0; border-bottom:1px solid {edge}; padding:5px 9px; spacing:3px; }}
        QToolBar::separator {{background:{edge}; width:1px; margin:4px 7px;}}
        QToolButton {{border:0; background:transparent; border-radius:5px; padding:5px 7px;}}
        QToolButton:hover {{background:{hover};}}
        QToolButton:pressed, QToolButton:checked {{background:{chosen}; color:{accent};}}
        QToolButton#validate {{background:{chosen}; color:{accent}; font-weight:600;}}
        QToolButton#validate:hover {{border:1px solid {accent}; padding:4px 6px;}}
        QTabWidget::pane {{border:0; background:{bg};}}
        QTabWidget#documents, QTabBar {{background:{alt};}}
        QTabBar::tab {{border-right:1px solid {edge}; border-top:2px solid transparent;
             padding:6px 10px 7px 13px; min-height:23px; min-width:100px; max-width:248px;
             color:{muted}; background:{alt}; }}
        QTabBar::tab:hover {{background:{hover}; color:{ink};}}
        QTabBar::tab:selected {{background:{bg}; color:{ink}; border-top:2px solid {accent};}}
        QToolButton#tabClose {{padding:0; margin:0; border-radius:4px;}}
        QToolButton#tabClose:hover {{background:{scroll};}}
        QPlainTextEdit#CodeEditor {{background-color:{bg}; color:{ink}; border:0;
            selection-background-color:{'#354e73' if dark else '#c2dcff'}; selection-color:{ink};}}
        QSplitter::handle {{background:{edge};}}
        QSplitter::handle:hover {{background:{accent};}}
        QWidget#outline, QWidget#folderPanel {{background:{bar};}}
        QToolButton#folderName {{font-size:14px; font-weight:600; color:{ink}; padding:5px 4px; text-align:left;}}
        QToolButton#openBatch {{font-size:12px; color:{accent}; font-weight:600;}}
        QToolButton#openBatch:disabled {{color:{muted};}}
        QListWidget#plistFiles {{background:{bar}; border:0; outline:none; padding:0 6px;}}
        QListWidget#plistFiles::item {{height:28px; padding:0 7px; border-radius:4px;}}
        QListWidget#plistFiles::item:hover {{background:{hover};}}
        QListWidget#plistFiles::item:selected {{background:{chosen}; color:{ink};}}
        QLabel#heading {{font-size:14px; font-weight:600; color:{ink};}}
        QLabel#quiet, QLabel#tip {{font-size:12px; color:{muted};}}
        QLabel#tip {{padding:14px;}}
        QLabel#warning {{color:{'#ff8b7e' if dark else '#b83232'};}}
        QLineEdit, QComboBox, QSpinBox, QDialog QPlainTextEdit {{
            background:{entry}; color:{ink}; border:1px solid {edge}; border-radius:5px; padding:5px 7px;
            selection-background-color:#007d76; selection-color:white; }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDialog QPlainTextEdit:focus {{border-color:{accent};}}
        QLineEdit#filter {{padding:5px 4px; font-size:12px;}}
        QTreeWidget {{background:{bar}; border:0; border-bottom:1px solid {edge}; outline:none; padding:0 4px 4px 5px;}}
        QTreeWidget::item {{height:28px; border:0; padding:0 2px;}}
        QTreeWidget::item:hover {{background:{hover};}}
        QTreeWidget::item:selected {{background:{chosen}; color:{ink};}}
        QToolTip {{color:{ink}; background:{bg}; padding:5px; border:1px solid {edge};}}
        QPushButton {{border-radius:4px; background:{bg}; border:1px solid {edge}; padding:5px 12px;}}
        QDialog QPushButton {{min-width:56px;}}
        QPushButton:hover {{background:{hover};}}
        QPushButton:default {{color:white;background:#007d76;border:1px solid #007d76;}}
        QFrame#status {{border-top:1px solid {edge};background:{bar};}}
        QFrame#status QLabel {{font-size:12px; color:{muted}; padding:0 10px; border-left:1px solid {edge};}}
        QFrame#status QToolButton {{font-size:12px; padding:2px 7px;}}
        QScrollBar:vertical {{width:12px; margin:0; background:{bar};}}
        QScrollBar:horizontal {{height:12px; margin:0; background:{bar};}}
        QScrollBar::handle {{background:{scroll}; margin:2px; border-radius:4px; min-width:28px; min-height:28px;}}
        QScrollBar::handle:hover {{background:{muted};}}
        QScrollBar::sub-line, QScrollBar::add-line {{width:0; height:0; border:none;}}
        QScrollBar::add-page, QScrollBar::sub-page {{background:transparent;}}
    """)
