"""THz Emission ThorlabsStage v1.1 / PIStage v2.1: Live Process on the main measurement page, compact Scan tab.

Checks on the real GUI (native Qt platform with the window kept off screen, so sizes use the real fonts;
no hardware; settings and data in a temporary folder that is removed at the end):
- the title is kept at 18 pt and the window title carries the version of the file;
- Live Process sits below the six plots of the right-hand column, in a vertical splitter with them (the divider can be
  dragged), visible on both tabs, 6 lines when the window opens; ScanLog alone in its column of the second tab;
- every chart is at least as high as listed in MIN_H, at the size the window opens at and at 1920 x 1032: the Lockin 1/2
  realtime charts and the polarisation chart at least as in v1.0, the six right-hand plots at least this layout's
  measured height less 5 px (a layout change that squeezes a chart fails here); the realtime charts are also no higher
  than 118 px (their height in v1.0 with the window maximised) and the Lockin 1/2 boxes no higher than their contents,
  the remaining height of the Scan tab being blank at its bottom;
- the scan progress readouts (Scan, Step, No., Pos.) are read-only boxes without arrows and with a grey background
  (an input box stays white), the program can still set them, typing does not change them, and each label sits
  right next to its own box;
- every `self.ui.<name>` the program uses exists in the window.
When the PI driver (pipython) is not installed, an import-only stand-in is used; no stage is opened.

    python OPTP_System/tests/test_thz_main_live_process.py [path to the GUI .py, default ThorlabsStage v1.1]

On ThorlabsStage v1.0 / PIStage v2.0 (Live Process on the second tab) the layout and readout checks fail; on the first
v1.1 layout (Live Process across the full width at the bottom) the realtime chart heights fail.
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

# ---- right-hand column: the six plots above, Live Process below, in a splitter ----
PLOTS = ('lockin1XChart', 'lockin1YChart', 'lockin2XChart', 'lockin2YChart', 'tdsChart', 'fdsChart')
CHARTS = ('realDisChart1', 'realDisChart2', 'polChart') + PLOTS
# Minimum heights in px. realDisChart1/2 and polChart: v1.0 (ThorlabsStage v1.0, same fonts) at the opening size and at
# 1920 x 1032; the six right-hand plots: this layout as measured on 2026-12-03 (lockin 97 / 107, tds and fds 146 / 160) less 5.
MIN_H = {'opening': dict(realDisChart1=64, realDisChart2=64, polChart=165, lockin1XChart=92, lockin1YChart=92,
                         lockin2XChart=92, lockin2YChart=92, tdsChart=141, fdsChart=141),
         '1920x1032': dict(realDisChart1=118, realDisChart2=118, polChart=178, lockin1XChart=102, lockin1YChart=102,
                           lockin2XChart=102, lockin2YChart=102, tdsChart=155, fdsChart=155)}
spl = ui.findChild(QSplitter, 'rightSplitter')
plots_area = spl.widget(0) if spl is not None and spl.count() else None
check('the six plots (above) and Live Process (below) in a vertical splitter of the right-hand column',
      spl is not None and spl.orientation() == Qt.Vertical and spl.count() == 2
      and plots_area.objectName() == 'plotsArea' and spl.widget(1) is LP
      and all(plots_area.isAncestorOf(getattr(ui, n)) for n in PLOTS) and not ui.tabWidget.isAncestorOf(LP),
      'no rightSplitter' if spl is None else [spl.widget(i).objectName() for i in range(spl.count())])
check('Live Process is not on the second tab any more; ScanLog stays there',
      not ui.tab_2.isAncestorOf(LP) and ui.tab_2.isAncestorOf(ui.ScanLog))
check('Live Process box unchanged: title, read-only, 1000-line cap',
      LP.title() == 'Live Process' and box.isReadOnly() and box.maximumBlockCount() == 1000)

tabs = ui.tab_2.parentWidget().parentWidget()
line = box.fontMetrics().lineSpacing()
for name, size in (('opening', None), ('1920x1032', (1920, 1032))):   # as opened (the .ui size raised to the minimum), then maximised
    if size:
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
    below = top_left(LP).y() >= max(top_left(getattr(ui, n)).y() + getattr(ui, n).height() for n in PLOTS)
    right = top_left(LP).x() >= top_left(ui.tabWidget).x() + ui.tabWidget.width()
    width = plots_area is not None and LP.width() == plots_area.width()
    enough = lines == 6 if name == 'opening' else lines >= 6
    check(f'window {ui.width()}x{ui.height()}: Live Process {LP.width()}x{LP.height()} below the six plots in the '
          f'right-hand column, on every tab, {lines} lines',
          below and right and width and all(shown) and enough,
          f'below={below}, right={right}, width={width}, shown={shown}, lines={lines}')
    heights = {n: getattr(ui, n).height() for n in CHARTS}
    low = {n: f'{h} < {MIN_H[name][n]}' for n, h in heights.items() if h < MIN_H[name][n]}
    check(f'window {ui.width()}x{ui.height()}: chart heights ' + ', '.join(f'{n} {h}' for n, h in heights.items())
          + ' at least as listed in MIN_H', not low, low)
    tall = {n: heights[n] for n in ('realDisChart1', 'realDisChart2') if heights[n] > 118}
    loose = {g.objectName(): (g.height(), g.sizeHint().height()) for g in (ui.lockin1Group, ui.lockin2Group)
             if g.height() > g.sizeHint().height()}
    check(f'window {ui.width()}x{ui.height()}: realtime charts no higher than 118 px, Lockin 1/2 boxes no higher than their contents',
          not tall and not loose, f'too high: {tall}, boxes (height, contents): {loose}')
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
