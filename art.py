"""Small original vector glyphs. No system or external icon font is required."""
from functools import lru_cache
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs><linearGradient x1="0" y1="0" x2="0.8" y2="1" id="g"><stop stop-color="#19b99f"/><stop offset="1" stop-color="#006e78"/></linearGradient></defs>
<path fill="url(#g)" d="M8 11Q8 2 17 2H39L56 19V53Q56 62 47 62H17Q8 62 8 53Z"/>
<path fill="#a6f0df" d="M38 2V13Q38 20 45 20H56Z"/>
<path d="m24 28-9 9 9 9m16-18 9 9-9 9M35 25l-6 24" stroke="#fff" stroke-width="4.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""

PATHS = {
    'new':'M14 2H5v20h14V7z M14 2v5h5 M8 14h8m-4-4v8',
    'file':'M14 2H5v20h14V7z M14 2v5h5 M8 12h7m-7 4h5',
    'open':'M2 19V5q0-1 1-1h6l3 3h8v4 M2 19l3-8h17l-3 9H2z',
    'folder':'M2 6a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z M2 10h20',
    'refresh':'M20 10a8.2 8.2 0 0 0-14-4L3 9m0-5v5h5m-4 5a8.2 8.2 0 0 0 14 4l3-3m0 5v-5h-5',
    'save':'M4 3h13l4 4v14H3V3z M8 3v6h8V3M7 21v-8h10v8',
    'all':'M7 3h10l4 4v10H7z M11 3v5h5V3 M3 7v14h14',
    'undo':'M9 5 3 11l6 6M4 11h10q7 0 7 8',
    'redo':'m15 5 6 6-6 6m5-6H10q-7 0-7 8',
    'find':'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0zm-2 5 6 6',
    'replace':'M4 7h16l-4-4M20 17H4l4 4M4 7v3m16 7v-3',
    'format':'M3 4h18M11 9h10M11 14h7M3 20h18M3 8l4 4-4 4',
    'check':'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0zM8 12l3 3 5-6',
    'wrap':'M3 5h18M3 10h14a4 4 0 0 1 0 8h-4m3-3-3 3 3 3M3 17h5',
    'moon':'M20.8 14A9 9 0 0 1 10 3a9 9 0 1 0 10.8 11z',
    'sun':'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0z M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5',
    'panel':'M3 4h18v16H3z M10 4v16M6 8h1m-1 4h1',
    'tree':'M3 3h7v5H3zM6 8v11h6M6 12h6m0-2h9v4h-9zm0 7h9v4h-9z',
    'collapse':'M6 4l6 5 6-5M6 20l6-5 6 5',
    'expand':'M6 8l6-5 6 5M6 16l6 5 6-5',
    'add':'M5 12h14M12 5v14',
    'close':'M6 6l12 12M6 18 18 6',
    'delete':'M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3M10 10v7m4-7v7',
    'edit':'M4 16 16 4q2-2 4 0t0 4L8 20l-5 1z M14 6l4 4',
    'dict':'M9 3H7q-2 0-2 2v4q0 3-3 3 3 0 3 3v4q0 2 2 2h2 M15 3h2q2 0 2 2v4q0 3 3 3-3 0-3 3v4q0 2-2 2h-2',
    'array':'M9 3H5v18h4M15 3h4v18h-4',
    'string':'M4 8V5h16v3m-8-3v14m-4 0h8',
    'integer':'M10 3 6 21M18 3l-4 18M4 9h17M3 15h17',
    'real':'M5 12h1M15 5a5 7 0 1 0 .01 0',
    'date':'M3 5h18v16H3zM8 3v4m8-4v4M3 10h18M7 14h2m5 0h2',
    'bool':'M8 6h8a6 6 0 0 1 0 12H8a6 6 0 0 1 0-12zM18 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
    'data':'M7 6l-5 6 5 6m10-12 5 6-5 6M14 4l-4 16',
    'copy':'M9 8h12v13H9zM5 16H3V3h12v2',
    'notice':'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0zM12 7v6m0 3v.3',
}

def render(svg, size):
    result = QPixmap(size, size)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return result

@lru_cache(maxsize=200)
def icon(name, color='#42536b'):
    if name == 'logo':
        svg = LOGO
    else:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.85" '
               'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    result = QIcon()
    for size in ([16, 24, 32, 48, 64, 128, 256] if name == 'logo' else [16, 18, 20, 24, 32, 36, 40, 48]):
        result.addPixmap(render(svg, size))
    return result

def write_ico(filename):
    # An ICO container can hold several PNGs so Explorer can pick a native size.
    import struct
    from PySide6.QtCore import QBuffer, QIODevice
    sizes = [16, 24, 32, 48, 64, 128, 256]
    offset = 6 + 16 * len(sizes)
    header = struct.pack('<HHH', 0, 1, len(sizes))
    content = b''
    for s in sizes:
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        assert render(LOGO, s).save(buf, 'PNG')
        data = bytes(buf.data())
        header += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        content += data
    with open(filename, 'wb') as f:
        f.write(header + content)

if __name__ == '__main__':
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    write_ico('PlistStudio.ico')
