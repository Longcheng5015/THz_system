"""THz Emission ThorlabsStage v1.1 / PIStage v2.1: Live Process on the main measurement page, compact Scan tab.

Checks on the real GUI (native Qt platform with the window kept off screen, so sizes use the real fonts;
no hardware; settings and data in a temporary folder that is removed at the end):
- the title is kept at 18 pt and the window title carries the version of the file;
- the main area and Live Process sit in a vertical splitter: Live Process across the full width below the main
  area, visible on both tabs, at least 3 lines at the default size; ScanLog alone in its column of the second tab;
- the scan progress readouts (Scan, Step, No., Pos.) are read-only boxes without arrows and with a grey background
  (an input box stays white), the program can still set them, typing does not change them, and each label sits
  right next to its own box;
- every `self.ui.<name>` the program uses exists in the window.
When the PI driver (pipython) is not installed, an import-only stand-in is used; no stage is opened.

    python OPTP_System/tests/test_thz_main_live_process.py [path to the GUI .py, default ThorlabsStage v1.1]

On ThorlabsStage v1.0 / PIStage v2.0 (Live Process on the second tab) the layout and readout checks fail.
"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
import importlib.util
import types

if importlib.util.find_spec('pipython') is None:  # PI driver not installed: an import-only stand-in (no stage is opened here)
    pi = types.ModuleType('pipython')
    pi.GCSDevice, pi.GCSError = object, type('GCSError', (Exception,), {})
    pi.pitools = types.ModuleType('pipython.pitools')
    pi.pitools.waitonreferencing = lambda *args, **kwargs: None
    sys.modules['pipython'], sys.modules['pipython.pitools'] = pi, pi.pitools

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')  # the program is PySide6; with PyQt6 also installed pyqtgraph would load PyQt6 first
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
       else ROOT / 'THz_emission_system/THz_emission_system_ThorlabsStage_v1.1.py')
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_main_live_process_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLabel, QMessageBox, QSplitter

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_main_live_process_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)


def data_folder(self):
    self.dataSave_path = str(TMP)
    self.ui.dataSavePath.setText(str(TMP))
    return str(TMP)


ns['moSys'].setup_data_folder = data_folder
ns['print'] = lambda *args, **kwargs: None
QMessageBox.warning = staticmethod(lambda *args: None)
app = QApplication.instance() or QApplication([])
m = ns['moSys']()
ui = m.ui
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


def top_left(w):
    return w.mapTo(ui, QPoint())


ui.setAttribute(Qt.WA_DontShowOnScreen, True)
ui.show()
app.processEvents()
version = re.search(r'_v(\d+\.\d+)\.py$', SRC.name).group(1)
LP, box = ui.scanProgressGroup, ui.scanProgressText

# ---- title ----
check(f'title kept at 18 pt; window title ends with v{version}',
      ui.titlelabel.isVisible() and ui.titlelabel.font().pointSize() == 18 and ui.windowTitle().endswith('v' + version),
      f'{ui.titlelabel.font().pointSize()} pt, {ui.windowTitle()!r}')

# ---- splitter: main area above, Live Process below ----
spl = ui.findChild(QSplitter, 'mainSplitter')
check('main area and Live Process in a vertical splitter (main area first)',
      spl is not None and spl.orientation() == Qt.Vertical and spl.count() == 2
      and spl.widget(0).objectName() == 'mainArea' and spl.widget(1) is LP,
      'no mainSplitter' if spl is None else [spl.widget(i).objectName() for i in range(spl.count())])
check('Live Process is not on the second tab any more; ScanLog stays there',
      not ui.tab_2.isAncestorOf(LP) and ui.tab_2.isAncestorOf(ui.ScanLog))
check('Live Process box unchanged: title, read-only, 1000-line cap',
      LP.title() == 'Live Process' and box.isReadOnly() and box.maximumBlockCount() == 1000)

tabs = ui.tab_2.parentWidget().parentWidget()
line = box.fontMetrics().lineSpacing()
for size in ((1749, 989), (1920, 1032)):
    ui.resize(*size)
    app.processEvents()
    shown = []
    for i in range(tabs.count()):
        tabs.setCurrentIndex(i)
        app.processEvents()
        shown.append(LP.isVisible())
    tabs.setCurrentIndex(0)
    app.processEvents()
    lines = box.viewport().height() // line
    main = ui.mainArea if spl is not None else None
    below = main is not None and top_left(LP).y() >= top_left(main).y() + main.height()
    full = spl is not None and LP.width() == spl.width() and spl.width() >= 0.95 * ui.centralWidget().width()
    check(f'window {ui.width()}x{ui.height()}: Live Process {LP.width()}x{LP.height()} below the main area, '
          f'full width, on every tab, {lines} lines',
          below and full and all(shown) and lines >= 3,
          f'below={below}, full={full}, shown={shown}, lines={lines}')
report(f'  minimum window size {ui.minimumSizeHint().width()}x{ui.minimumSizeHint().height()}')

# ---- readouts ----
READOUTS = ['stage1CurrScan', 'stage1CurrStep', 'stage1CurrStepNO', 'stage1CurrPos',
            'stage2CurrScan', 'stage2CurrStep', 'stage2CurrStepNO', 'stage2CurrPos',
            'Rot1CurrScan', 'rotary1CurrStepNO', 'rot1CurrPos',
            'Rot2CurrScan', 'rotary2CurrStepNO', 'rot2CurrPos',
            'rotary3CurrStepNO', 'rot3CurrPos']
boxes = [getattr(ui, n) for n in READOUTS]
bad = [n for n, w in zip(READOUTS, boxes)
       if not (w.isReadOnly() and w.buttonSymbols() == QAbstractSpinBox.NoButtons and w.property('mytype') == 'readout')]
check('readouts read-only, no arrows, marked as readout', not bad, bad)


def inner_rgb(w):
    c = w.grab().toImage().pixelColor(w.width() - 4, w.height() // 2)
    return c.red(), c.green(), c.blue()


grey = {n: inner_rgb(w) for n, w in zip(READOUTS, boxes)}
white = inner_rgb(ui.iPos1)
off = {n: c for n, c in grey.items() if max(abs(v - 238) for v in c) > 6}
check(f'readouts grey (about 238,238,238), an input box stays light (iPos1 {white})',
      not off and min(white) >= 245, off)

ui.stage1CurrPos.setValue(12.345)
ui.stage1CurrScan.setValue(3)
set_ok = abs(ui.stage1CurrPos.value() - 12.345) < 1e-9 and ui.stage1CurrScan.value() == 3
ui.stage1CurrScan.setFocus()
QTest.keyClicks(ui.stage1CurrScan, '7')
QTest.keyClick(ui.stage1CurrScan, Qt.Key_Up)
check('the program sets a readout; typing or the arrow key does not change it',
      set_ok and ui.stage1CurrScan.value() == 3, f'{ui.stage1CurrPos.value()}, {ui.stage1CurrScan.value()}')

far = []
for n, w in zip(READOUTS, boxes):
    group, wtl = w.parentWidget(), w.mapTo(w.parentWidget(), QPoint())
    labels = [lab for lab in group.findChildren(QLabel) if lab.isVisible() and lab.parentWidget() is group
              and abs(lab.mapTo(group, QPoint()).y() + lab.height() / 2 - wtl.y() - w.height() / 2) <= 4
              and 0 <= wtl.x() - (lab.mapTo(group, QPoint()).x() + lab.width()) <= 8]
    if len(labels) != 1 or not labels[0].alignment() & Qt.AlignRight:
        far.append(n)
check('each readout label right-aligned next to its own box', not far, far)

# ---- every self.ui.<name> of the program exists ----
names = sorted(set(re.findall(r'self\.ui\.([A-Za-z_]\w*)', source)))
missing = [n for n in names if not hasattr(ui, n)]
check(f'all {len(names)} self.ui names used by the program exist', not missing, missing)

m.stop_console_mirror()
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
