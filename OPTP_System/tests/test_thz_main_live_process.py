"""THz Emission ThorlabsStage v1.1 / v1.2 / v1.3 / PIStage v2.1 / v2.2: Live Process on the main measurement page, compact Scan tab.

Checks on the real GUI (native Qt platform with the window kept off screen, so sizes use the real fonts;
no hardware; settings and data in a temporary folder that is removed at the end):
- the title is kept at 18 pt and the window title carries the version of the file;
- Live Process sits below the six plots of the right-hand column, in a vertical splitter with them (the divider can be
  dragged), visible on both tabs, 8 lines when the window opens; ScanLog alone in its column of the second tab;
- after many print() lines (each writes its line break separately) Live Process shows the newest lines down to its
  bottom line, with no empty line below the newest one (from v1.2: the last line break is held back until more text comes);
- every chart is at least as high as listed in MIN_H, at the size the window opens at and at 1920 x 1032: the Lockin 1/2
  realtime charts 96 px (their minimum in this layout), the polarisation chart 150 px (lowered from
  165 / 178 in v1.0 so that Live Process shows two more lines), the six right-hand plots at least this layout's measured
  height less 5 px (a layout change that squeezes a chart fails here);
- the realtime charts are no higher than 126 px; with the window maximised they reach 126 px, the other rows of the Scan
  tab keep their height, its first and last row keep their distance from the top and bottom of the tab, and the rest
  of the height goes evenly (within 1 px) into the four gaps between the rows;
- the bottom edges of General Config and Rot3 (the last row of the Scan tab) are level with the bottom edge of Live
  Process, and the tops of General Config and Rot3 are level;
- the scan progress readouts (Scan, Step, No., Pos.) are read-only boxes without arrows and with a grey background
  (an input box stays white), the program can still set them, typing does not change them, and each label sits
  directly above its own box (two lines, as in v1.0); from ThorlabsStage v1.3 and PIStage v2.2 the two Rot3 readouts
  (Curr.NO, Curr. Pos.) sit directly right of their labels, on one line;
- every `self.ui.<name>` the program uses exists in the window.
When the PI driver (pipython) is not installed, an import-only stand-in is used; no stage is opened.

    python OPTP_System/tests/test_thz_main_live_process.py [path to the GUI .py, default ThorlabsStage v1.3]

On ThorlabsStage v1.0 / PIStage v2.0 (Live Process on the second tab) the layout and readout checks fail; on the first
v1.1 layout (Live Process across the full width at the bottom) the realtime chart heights fail. With PySide6 6.11 (conda
env opto_test) ThorlabsStage v1.1 and PIStage v2.1 fail the level bottom edges (Live Process 2 px higher) and the
126 px realtime charts at 1920 x 1032 (122 px): their fixed height caps were measured with PySide6 6.10, whose controls
are smaller; ThorlabsStage v1.2 takes these caps from the contents and passes with both. ThorlabsStage v1.1, PIStage
v2.1 and v1.2 as first committed (4d31041) leave the bottom line of Live Process empty after print() (7 of its 8 lines
show text) and fail the print() check.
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
       else ROOT / 'THz_emission_system/THz_emission_system_ThorlabsStage_v1.3.py')
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_main_live_process_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QGridLayout, QLabel, QMessageBox, QSplitter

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
# Minimum heights in px, at the opening size and at 1920 x 1032. realDisChart1/2: their minimum in this layout (96);
# polChart: its height in this layout (150, its maximum); the six right-hand
# plots: this layout as measured on 2026-12-03 (lockin 100 / 111, tds and fds 150 / 167) less 5.
MIN_H = {'opening': dict(realDisChart1=96, realDisChart2=96, polChart=150, lockin1XChart=95, lockin1YChart=95,
                         lockin2XChart=95, lockin2YChart=95, tdsChart=145, fdsChart=145),
         '1920x1032': dict(realDisChart1=96, realDisChart2=96, polChart=150, lockin1XChart=106, lockin1YChart=106,
                           lockin2XChart=106, lockin2YChart=106, tdsChart=162, fdsChart=162)}
REALTIME_MAX = 126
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
scan_grid = ui.findChild(QGridLayout, 'gridLayout_24')   # the rows of the Scan tab (Lockin 1/2, flip mount, Stage, Rot)


def scan_rows():
    """(top margin, row heights, gaps between rows, bottom margin) of the Scan tab, in px."""
    if scan_grid is None:
        return None
    rows = sorted((scan_grid.getItemPosition(i)[0], i) for i in range(scan_grid.count())
                  if scan_grid.itemAt(i).spacerItem() is None)   # the blanks between the rows are left out
    rects = [scan_grid.itemAt(i).geometry() for _, i in rows]
    page = scan_grid.parentWidget()
    return (rects[0].y(), [r.height() for r in rects], [b.y() - (a.y() + a.height()) for a, b in zip(rects, rects[1:])],
            page.height() - (rects[-1].y() + rects[-1].height()))


opening_rows = None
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
    enough = lines == 8 if name == 'opening' else lines >= 8
    check(f'window {ui.width()}x{ui.height()}: Live Process {LP.width()}x{LP.height()} below the six plots in the '
          f'right-hand column, on every tab, {lines} lines',
          below and right and width and all(shown) and enough,
          f'below={below}, right={right}, width={width}, shown={shown}, lines={lines}')
    edges = {w.objectName(): (top_left(w).y(), top_left(w).y() + w.height()) for w in (ui.rotary3Group, ui.scanGroup, LP)}
    check(f'window {ui.width()}x{ui.height()}: (top, bottom) of Rot3 {edges["rotary3Group"]} and General Config '
          f'{edges["scanGroup"]} level, bottom level with Live Process {edges["scanProgressGroup"]}',
          edges['rotary3Group'] == edges['scanGroup'] and edges['scanGroup'][1] == edges['scanProgressGroup'][1])
    heights = {n: getattr(ui, n).height() for n in CHARTS}
    low = {n: f'{h} < {MIN_H[name][n]}' for n, h in heights.items() if h < MIN_H[name][n]}
    check(f'window {ui.width()}x{ui.height()}: chart heights ' + ', '.join(f'{n} {h}' for n, h in heights.items())
          + ' at least as listed in MIN_H', not low, low)
    realtime = [heights['realDisChart1'], heights['realDisChart2']]
    rows = scan_rows()
    if name == 'opening':
        opening_rows = rows
        check(f'window {ui.width()}x{ui.height()}: realtime charts {realtime} no higher than {REALTIME_MAX} px, '
              f'gaps between the Scan tab rows {rows and rows[2]} even within 1 px',
              rows is not None and max(realtime) <= REALTIME_MAX and max(rows[2]) - min(rows[2]) <= 1, rows)
    else:
        ok = (rows is not None and opening_rows is not None and realtime == [REALTIME_MAX] * 2
              and rows[1][1:] == opening_rows[1][1:] and rows[0] == opening_rows[0] and rows[3] == opening_rows[3]
              and max(rows[2]) - min(rows[2]) <= 1 and min(rows[2]) > max(opening_rows[2]))
        check(f'window {ui.width()}x{ui.height()}: realtime charts {realtime} reach {REALTIME_MAX} px; the other Scan tab '
              f'rows keep their height, top and bottom margin, and the rest goes evenly into the gaps {rows and rows[2]}',
              ok, f'now (top, rows, gaps, bottom) {rows}, when opened {opening_rows}')
report(f'  minimum window size {ui.minimumSizeHint().width()}x{ui.minimumSizeHint().height()}')

# ---- Live Process after print(): the newest lines fill the box, no empty line below the newest ----
for i in range(30):
    m.mirror_console_text(f'LP_LINE {i:02d}')   # what print() writes: the text ...
    m.mirror_console_text('\n')                 # ... then the line break, as a separate write
app.processEvents()
shown_lines, block = [], box.document().firstBlock()
while block.isValid():
    r = box.cursorRect(QTextCursor(block))
    if r.top() >= 0 and r.bottom() < box.viewport().height():   # the whole line is in view
        shown_lines.append(block.text())
    block = block.next()
n = len(shown_lines)
check(f'Live Process after 30 print() lines: the newest {n} fill the box down to its bottom line, no empty line',
      n >= 8 and shown_lines == [f'LP_LINE {i:02d}' for i in range(30 - n, 30)], shown_lines)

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

# from ThorlabsStage v1.3 the Rot3 readouts are on one line, right of their labels (Rot3 has no Rep. Scan)
ROT3_ONE_LINE = (('rotary3CurrStepNO', 'rot3CurrPos') if ('ThorlabsStage' in SRC.name and float(version) >= 1.3)
                 or ('PIStage' in SRC.name and float(version) >= 2.2) else ())
far = []
for n, w in zip(READOUTS, boxes):
    group, wtl = w.parentWidget(), w.mapTo(w.parentWidget(), QPoint())
    if n in ROT3_ONE_LINE:   # directly left of the box, centres within 1 px
        labels = [lab for lab in group.findChildren(QLabel) if lab.isVisible() and lab.parentWidget() is group
                  and 0 <= wtl.x() - (lab.mapTo(group, QPoint()).x() + lab.width()) <= 8
                  and abs(2 * lab.mapTo(group, QPoint()).y() + lab.height() - 2 * wtl.y() - w.height()) <= 2]
    else:
        labels = [lab for lab in group.findChildren(QLabel) if lab.isVisible() and lab.parentWidget() is group
                  and 0 <= wtl.y() - (lab.mapTo(group, QPoint()).y() + lab.height()) <= 8
                  and lab.mapTo(group, QPoint()).x() < wtl.x() + w.width() and lab.mapTo(group, QPoint()).x() + lab.width() > wtl.x()]
    if len(labels) != 1:
        far.append(n)
check('each readout label directly above its own box (two lines, as in v1.0)'
      + ('; Rot3 Curr.NO and Curr. Pos. directly left of their box, one line (ThorlabsStage v1.3, PIStage v2.2)' if ROT3_ONE_LINE else ''), not far, far)

# ---- every self.ui.<name> of the program exists ----
names = sorted(set(re.findall(r'self\.ui\.([A-Za-z_]\w*)', source)))
missing = [n for n in names if not hasattr(ui, n)]
check(f'all {len(names)} self.ui names used by the program exist', not missing, missing)

m.stop_console_mirror()
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
