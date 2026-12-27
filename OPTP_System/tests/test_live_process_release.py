"""The Live Process file is not held open between writes (THz Emission PIStage v3.0, in place).

Before, LiveProcess_YYYY-MM-DD.txt stayed open from the first write until the program quit, so Windows
refused to move it, and zip tools that open a file without allowing writers (7-Zip, for example) could not
read it, until the program was closed. The file is now opened and closed at each write, as the ScanLog file.

    python OPTP_System/tests/test_live_process_release.py [path to the GUI .py, default THz PIStage v3.0]

No hardware. QSettings and the data folder go to a temporary directory. Windows only (it uses CreateFileW to
open the file the way a zip tool does).
"""
import ctypes
import io
import os
import sys
import tempfile
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
       else REPO / 'THz_emission_system' / 'THz_emission_system_PIStage_v3.0.py')
sys.path.insert(0, str(SRC.parent))
os.chdir(SRC.parent)  # OPTP Imaging loads its .ui relative to the working directory
os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
REAL = sys.__stdout__


def report(msg):  # results go straight to the real console, not through the mirror
    REAL.write(msg + "\n")
    REAL.flush()


kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                 wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
INVALID = wintypes.HANDLE(-1).value
GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING = 0x80000000, 0x1, 3


def open_like_zip_tool(path):
    """Open for reading while refusing other writers, as 7-Zip does. Returns (handle or None, error code)."""
    h = kernel32.CreateFileW(str(path), GENERIC_READ, FILE_SHARE_READ, None, OPEN_EXISTING, 0, None)
    if h == INVALID or h is None:
        return None, ctypes.get_last_error()
    return h, 0


source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'live_process_release_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
report(f'GUI under test: {SRC.name}')

TODAY = f'{datetime.now():%Y-%m-%d}'
HEADER = '\n' + '=' * 72 + '\n'
terminal = []


class Terminal(io.StringIO):
    def write(self, text):
        terminal.append(text)
        return super().write(text)


with tempfile.TemporaryDirectory(prefix='live_process_release_') as tmp:
    folder = Path(tmp)
    ns['QSettings'] = lambda org, name: QSettings(str(folder / f'{org}.{name}.ini'), QSettings.IniFormat)

    def setup_folder(self):
        self.dataSave_path = str(folder)
        self.ui.dataSavePath.setText(str(folder))
        print(f"Data save path set in UI: {folder}")
    ns['moSys'].setup_data_folder = setup_folder

    today_file = folder / f'LiveProcess_{TODAY}.txt'
    out, err = Terminal(), Terminal()
    sys.stdout, sys.stderr = out, err
    try:
        m = ns['moSys']()
        print('BEFORE_MOVE line')
        assert 'BEFORE_MOVE line\n' in today_file.read_text(encoding='utf-8')

        # ---- a zip tool can open it, and it can be moved, while the program runs ----
        h, code = open_like_zip_tool(today_file)
        assert h is not None, f'a zip tool cannot open the file while the program runs (Windows error {code})'
        kernel32.CloseHandle(h)
        moved = folder / 'moved' / today_file.name
        moved.parent.mkdir()
        os.replace(today_file, moved)  # PermissionError (WinError 32) while the file is held open
        report('PASS while the program runs the file opens as a zip tool opens it, and it can be moved')

        # ---- the next print starts a new file in its place, with a session header ----
        print('AFTER_MOVE line')
        new_text = today_file.read_text(encoding='utf-8')
        assert new_text.startswith(HEADER + 'Session started ' + TODAY), new_text[:200]
        assert new_text.endswith('AFTER_MOVE line\n') and 'BEFORE_MOVE' not in new_text
        old_text = moved.read_text(encoding='utf-8')
        assert old_text.endswith('BEFORE_MOVE line\n') and 'AFTER_MOVE' not in old_text
        report('PASS after the move the next print starts a new file there with a session header')

        # ---- a zip tool holding the file at the moment of a write: one warning, then writes resume ----
        h, code = open_like_zip_tool(today_file)
        assert h is not None, code
        before = len(terminal)
        try:
            print('WHILE_HELD 1')
            print('WHILE_HELD 2')
        finally:
            kernel32.CloseHandle(h)
        warnings = [t for t in terminal[before:] if 'could not write Live Process file' in t]
        assert len(warnings) == 1, terminal[before:]
        print('AFTER_RELEASE line')
        text = today_file.read_text(encoding='utf-8')
        assert text.endswith('AFTER_RELEASE line\n') and 'WHILE_HELD' not in text
        assert text.count('Session started') == 1
        report('PASS a write while another program holds the file: one warning, the next write goes in')

        app.aboutToQuit.emit()
        assert sys.stdout is out and sys.stderr is err
        m.ui.close()
    finally:
        if 'm' in globals():
            m.stop_console_mirror()
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
report('All Live Process release checks passed.')
