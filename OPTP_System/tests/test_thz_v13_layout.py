"""THz Emission ThorlabsStage v1.3: F. Min / F. Max usable during a scan; the save path button; Rot3 on one line;
the Mercury iTC box aligned with the plots below it; darker button outlines; Run / Stop / Exit level with Close Instr.;
narrower jog arrows.

Checks on the real GUI (native Qt platform with the window kept off screen, so sizes use the real fonts; no hardware;
settings and data in a temporary folder that is removed at the end):
- during a scan (the real runScan() and scan thread; the worker sends a spectrum and waits until the test lets it go on):
  F. Min and F. Max stay enabled while the other inputs (start position, step, save name, scan mode, Run, Conn. Instr.,
  the "..." button) are disabled; F. Max typed during the scan (Enter) sets the x range of the spectrum plot, and a
  spectrum the worker sends afterwards keeps that range; after the scan every input is enabled again;
- General Config: the "..." button is square, as high as the save path box, on its line (same top and bottom), right
  of it, and ends where the extra-info box above it ends;
- Rot3: Step NO., Curr.NO and Curr. Pos. on one line, each label directly left of its box (centres within 1 px); that
  line starts where the Cali. file box starts (the "Step NO." text at its left edge) and ends where the manual frame
  and the Cali. file box end, with even gaps between the three pairs (within 1 px); Rot3 has no repeat control (no
  earlier version had one); the three buttons at the bottom are as high as Run (36 px), 11 pt, their text fits, as
  wide as each other (within 1 px), together as wide as the Cali. file box (same left and right edge);
- the bottom edges of the Rot3 buttons, Run, Stop, Exit and Close Instr. level; Run / Stop / Exit 36 px high;
- the jog rows of Stage1, Stage2 and Rot1-3: both arrows 30 px wide, the left arrow starting where the position box
  below starts, the right arrow ending where Move to ends, the step box between them;
- Mercury iTC: the box and the polarisation chart below it have the left and right edges of the left plot column, the
  Temperature Scan box those of the right plot column, when the window opens, at 1920 x 1032 and back at the opening
  size; heights unchanged (iTC 178, polarisation chart 150, Temperature Scan 334 px); the temperature display and the
  heater bar at most 120 px wide, as wide as each other, left edges level; "500.000 K" is shown in full;
- button outlines (Windows 11 style only, otherwise reported as skipped): Run and a jog arrow button have a grey outline
  of at most 170 (the style alone: 231-235), a disabled button a lighter one (195-220); pressed, Run keeps the style
  sheet's orange look (no grey outline drawn over it).
The save path, Rot3, bottom edge and jog row checks run when the window opens, at its minimum size and at 1920 x 1032.

    python OPTP_System/tests/test_thz_v13_layout.py [path to the GUI .py, default ThorlabsStage v1.3]

On ThorlabsStage v1.2 the scan, save path, Rot3, iTC alignment and button outline checks fail.
"""
import os
import re
import shutil
import sys
import tempfile
import threading
import time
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
ns = {'__file__': str(SRC), '__name__': 'thz_v13_layout_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_v13_layout_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)


def data_folder(self):
    self.dataSave_path = str(TMP)
    self.ui.dataSavePath.setText(str(TMP))
    return str(TMP)


ns['moSys'].setup_data_folder = data_folder
ns['print'] = lambda *args, **kwargs: None
warnings = []
QMessageBox.warning = staticmethod(lambda *args: warnings.append(args[2]))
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


def pump(until, timeout=5.0):
    deadline = time.monotonic() + timeout
    while not until() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    return until()


def rect(w):
    """(left, top, right, bottom) in window coordinates, right and bottom exclusive."""
    p = w.mapTo(ui, QPoint())
    return p.x(), p.y(), p.x() + w.width(), p.y() + w.height()


ui.setAttribute(Qt.WA_DontShowOnScreen, True)
ui.show()
app.processEvents()

# ---- F. Min / F. Max during a scan ----
for name in ('activeiTC', 'ScanT', 'AutoBlock', 'activeFlipMount', 'activePowerMeter', 'pmRecord', 'realtimeDisp1',
             'realtimeDisp2', 'activeStage1', 'activeStage2', 'activeRot1', 'activeRot2', 'activeRot3', 'activeLockin2'):
    getattr(ui, name).setChecked(False)
ui.activeLockin1.setChecked(True)
m.lockin1 = object()  # only has to be there: the worker below does not read it
m.is_custom_save_path = True
x_mm = np.linspace(10, 13, 128)  # a single-cycle pulse on the delay axis
trace = {'tds_x': list(x_mm), 'tds_y': list(np.exp(-((x_mm - 11.5) / 0.05) ** 2) * np.sin((x_mm - 11.5) * 60))}
sent, go_on = threading.Event(), threading.Event()


def worker(thread):
    thread.tds_update.emit(trace)  # a spectrum is on the plot while the scan runs
    sent.set()
    if not go_on.wait(10):
        raise RuntimeError('test release timeout')
    thread.tds_update.emit(trace)  # and another one after F. Max was changed


m._execute_scan_logic = worker
fds_box = ui.fdsChart.getPlotItem().getViewBox()
DISABLED = ('iPos1', 'stage1Step1', 'dataFileName', 'scanMode', 'runButton', 'connectInstr', 'browseButton')
m.runScan()
running = sent.wait(5) and m.scan_Thread.isRunning()
pump(lambda: ui.fdsChart.getPlotItem().listDataItems()[0].getData()[0] is not None)
during = {n: getattr(ui, n).isEnabled() for n in ('fdsDispMin', 'fdsDispMax') + DISABLED}
f_min = ui.fdsDispMin.value()
ui.fdsDispMax.setFocus(Qt.MouseFocusReason)  # Qt 6 delivers QTest key events to the window's focus widget
ui.fdsDispMax.selectAll()
QTest.keyClicks(ui.fdsDispMax, '5')
QTest.keyClick(ui.fdsDispMax, Qt.Key_Return)
app.processEvents()
range_typed = list(fds_box.viewRange()[0])
go_on.set()
finished = pump(lambda: not m.scan_Thread.isRunning(), 10) and m.scan_Thread.wait(2000)
for _ in range(5):
    app.processEvents()
range_after = list(fds_box.viewRange()[0])
after = {n: getattr(ui, n).isEnabled() for n in ('fdsDispMin', 'fdsDispMax') + DISABLED}
check('during a scan F. Min and F. Max stay enabled; start position, step, save name, scan mode, Run, Conn. Instr. '
      'and "..." are disabled',
      running and during['fdsDispMin'] and during['fdsDispMax'] and not any(during[n] for n in DISABLED),
      f'scan running {running}, enabled {during}, warnings {warnings}')
check(f'F. Max typed during the scan sets the spectrum plot to {f_min:g} - 5 THz, and the next spectrum keeps it',
      ui.fdsDispMax.value() == 5 and np.allclose(range_typed, [f_min, 5]) and np.allclose(range_after, [f_min, 5]),
      f'F. Max {ui.fdsDispMax.value()}, range after typing {range_typed}, after the next spectrum {range_after}')
check('after the scan every input is enabled again', finished and all(after.values()), after)
ui.fdsDispMax.setValue(30)
ui.fdsDispMax.editingFinished.emit()

# ---- layout ----
LOOP = [('opening', None), ('minimum', 'min'), ('1920x1032', (1920, 1032)), ('back at opening', None)]
opening_size = (ui.width(), ui.height())
ROT3_PAIRS = (('label_54', 'rotary3StepNO'), ('label_55', 'rotary3CurrStepNO'), ('label_56', 'rot3CurrPos'))
ROT3_BUTTONS = ('Rot_stages_couple', 'pol_cali_mode', 'load_cali_file')
JOG_ROWS = (('stage1JogL', 'stage1JogStep', 'stage1JogR', 'stage1SetPos', 'stage1MoveTo'),
            ('stage2JogL', 'stage2JogStep', 'stage2JogR', 'stage2SetPos', 'stage2MoveTo'),
            ('rot1JogL', 'rotary1JogStep', 'rot1JogR', 'rot1SetPos', 'rot1MoveTo'),
            ('rot2JogL', 'rotary2JogStep', 'rot2JogR', 'rot2SetPos', 'rot2MoveTo'),
            ('rot3JogL', 'rotary3JogStep', 'rot3JogR', 'rot3SetPos', 'rot3MoveTo'))
for name, size in LOOP:
    if size == 'min':
        size = (ui.minimumSizeHint().width(), ui.minimumSizeHint().height())
    ui.resize(*(size or opening_size))
    for _ in range(3):
        app.processEvents()
    where = f'window {ui.width()}x{ui.height()}'

    if name != 'back at opening':
        b, path, extra = rect(ui.browseButton), rect(ui.dataSavePath), rect(ui.ext_info)
        check(f'{where}: "..." {b[2] - b[0]}x{b[3] - b[1]} square, top/bottom of the path box {path[1]}/{path[3]}, right of '
              f'it, right edge {b[2]} = extra-info box {extra[2]}',
              b[2] - b[0] == b[3] - b[1] and (b[1], b[3]) == (path[1], path[3]) and b[0] >= path[2] and b[2] == extra[2],
              f'button {b}, path box {path}, extra info {extra}')

        bad = []
        for label, box in ROT3_PAIRS:
            lab, bx = rect(getattr(ui, label)), rect(getattr(ui, box))
            gap, centres = bx[0] - lab[2], abs((lab[1] + lab[3]) - (bx[1] + bx[3])) / 2
            text_fits = getattr(ui, label).width() >= getattr(ui, label).sizeHint().width()
            if not (0 <= gap <= 8 and centres <= 1 and text_fits):
                bad.append(f'{label}/{box}: gap {gap}, centres {centres}, label text fits {text_fits}')
        tops = {rect(getattr(ui, box))[1] for _, box in ROT3_PAIRS}
        cali = rect(ui.cali_file_path)
        ends = (rect(ui.rot3CurrPos)[2], rect(ui.rotary3Manual)[2], cali[2])
        starts = (rect(ui.label_54)[0], cali[0])
        text_at_start = ui.label_54.width() == ui.label_54.sizeHint().width()  # right-aligned text: no blank before it
        gaps = (rect(ui.label_55)[0] - rect(ui.rotary3StepNO)[2], rect(ui.label_56)[0] - rect(ui.rotary3CurrStepNO)[2])
        check(f'{where}: Rot3 Step NO. / Curr.NO / Curr. Pos. on one line, label left of its box; the line starts with '
              f'the Cali. file box {starts} and ends with it and the manual frame {ends}; gaps between the pairs {gaps}',
              not bad and len(tops) == 1 and len(set(ends)) == 1 and starts[0] == starts[1] and text_at_start
              and abs(gaps[0] - gaps[1]) <= 1, f'{bad}, box tops {tops}, "Step NO." text at the start {text_at_start}')

        buttons = [getattr(ui, n) for n in ROT3_BUTTONS]
        heights = [w.height() for w in buttons]
        fits = [w.fontMetrics().horizontalAdvance(w.text()) + 12 <= w.width() for w in buttons]
        widths = [w.width() for w in buttons]
        span = (rect(buttons[0])[0], rect(buttons[-1])[2])
        check(f'{where}: Rot3 buttons {heights} px as high as Run ({ui.runButton.height()}), '
              f'{[w.font().pointSize() for w in buttons]} pt, text fits, widths {widths}, from {span[0]} to {span[1]} '
              f'like the Cali. file box',
              heights == [ui.runButton.height()] * 3 == [36] * 3 and all(w.font().pointSize() == 11 for w in buttons)
              and all(fits) and max(widths) - min(widths) <= 1 and span == (cali[0], cali[2]), f'fits {fits}')

        run_stop_exit = [ui.runButton, ui.stopButton, ui.exitApp]
        bottoms = {n: rect(getattr(ui, n))[3] for n in ROT3_BUTTONS + ('runButton', 'stopButton', 'exitApp', 'closeInstr')}
        check(f'{where}: bottom edges of the Rot3 buttons, Run, Stop, Exit and Close Instr. level '
              f'({sorted(set(bottoms.values()))}); Run / Stop / Exit {[w.height() for w in run_stop_exit]} px high',
              len(set(bottoms.values())) == 1 and all(w.height() == 36 for w in run_stop_exit), bottoms)

        bad = []
        for row in JOG_ROWS:
            left, step, right, pos, move = (rect(getattr(ui, n)) for n in row)
            if not (left[2] - left[0] == right[2] - right[0] == 30 and left[0] == pos[0] and right[2] == move[2]
                    and left[2] < step[0] and step[2] < right[0]):
                bad.append(f'{row[0][:-4]}: arrows {left[2] - left[0]}/{right[2] - right[0]} px, row {left[0]}-{right[2]}, '
                           f'Move to row {pos[0]}-{move[2]}')
        check(f'{where}: jog arrows of Stage1, Stage2 and Rot1-3 30 px wide; each jog row starts and ends with its '
              f'Move to row', not bad, bad)

    if name != 'minimum':
        e = {n: rect(getattr(ui, n)) for n in ('groupBox', 'polChart', 'groupBox_2', 'lockin1XChart', 'lockin1YChart')}
        x = lambda n: (e[n][0], e[n][2])
        heights = (ui.groupBox.height(), ui.polChart.height(), ui.groupBox_2.height())
        check(f'{where}: Mercury iTC {x("groupBox")} and polarisation chart {x("polChart")} on the left plot column '
              f'{x("lockin1XChart")}, Temperature Scan {x("groupBox_2")} on the right one {x("lockin1YChart")}; '
              f'heights {heights}',
              x('groupBox') == x('polChart') == x('lockin1XChart') and x('groupBox_2') == x('lockin1YChart')
              and heights == (178, 150, 334), e)

report(f'  minimum window size {ui.minimumSizeHint().width()}x{ui.minimumSizeHint().height()}; Mercury iTC box at least '
       f'{ui.groupBox.minimumSizeHint().width()} px wide')
ui.resize(*opening_size)
app.processEvents()

rot3_names = [w.objectName() for w in ui.rotary3Group.findChildren(QWidget) if re.search('rep', w.objectName(), re.I)]
rot3_texts = [w.text() for w in ui.rotary3Group.findChildren(QLabel) if re.search('rep', w.text(), re.I)]
check('Rot3 has no repeat control (no Rep. Scan / Curr. Scan, as in every earlier version)',
      not rot3_names and not rot3_texts and not hasattr(ui, 'ScanRepNO_R3') and not hasattr(ui, 'Rot3CurrScan'),
      rot3_names + rot3_texts)

disp, bar = rect(ui.realDispiTC), rect(ui.HeaterBar)
check(f'temperature display {disp[2] - disp[0]} px and heater bar {bar[2] - bar[0]} px: at most 120 px, as wide as '
      f'each other, left edges level',
      disp[2] - disp[0] <= 120 and disp[2] - disp[0] == bar[2] - bar[0] and disp[0] == bar[0], (disp, bar))
shown = ui.realDispiTC.text()
full = {}
for text in ('295.400 K', '500.000 K'):
    ui.realDispiTC.setText(text)
    ui.realDispiTC.setCursorPosition(len(text))
    app.processEvents()
    mid = ui.realDispiTC.height() // 2
    full[text] = (ui.realDispiTC.cursorPositionAt(QPoint(3, mid)) == 0
                  and ui.realDispiTC.cursorPositionAt(QPoint(ui.realDispiTC.width() - 3, mid)) == len(text))
ui.realDispiTC.setText(shown)
check('the temperature display shows "295.400 K" and "500.000 K" in full', all(full.values()), full)

# ---- button outlines ----
edge_style = ns.get('ButtonEdgeStyle')
if app.style().name() == 'windows11' or (edge_style and isinstance(app.style(), edge_style)):
    def edge(w, x):
        """Colour of the button's outline at the middle of its left side (x = the style's outline column)."""
        app.processEvents()
        return w.grab().toImage().pixelColor(x, w.height() // 2).getRgb()[:3]
    run, jog = edge(ui.runButton, 2), edge(ui.stage1JogL, 1)
    ui.stopButton.setEnabled(False)
    disabled = edge(ui.stopButton, 2)
    ui.stopButton.setEnabled(True)
    ui.runButton.setDown(True)
    pressed = edge(ui.runButton, 2)
    ui.runButton.setDown(False)
    grey = lambda c, lo, hi: len(set(c)) == 1 and lo <= c[0] <= hi
    check(f'button outlines: Run {run}, jog arrow {jog} darker grey; disabled Stop {disabled} lighter; pressed Run '
          f'{pressed} orange from the style sheet',
          grey(run, 0, 170) and grey(jog, 0, 170) and grey(disabled, 195, 220) and pressed[0] - pressed[2] > 60)
else:
    report(f'SKIP button outlines: the style is {app.style().name()!r}, not Windows 11')

m.stop_console_mirror()
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
