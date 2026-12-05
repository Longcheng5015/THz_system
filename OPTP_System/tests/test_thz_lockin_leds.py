"""THz Emission ThorlabsStage v1.2: Lock-in 1/2 connection LEDs; the 'active' boxes on the line of the Sensitivity box.

Checks on the real GUI (native Qt platform with the window kept off screen, so sizes use the real fonts; no hardware:
a stand-in for the SR830 driver; settings and data in a temporary folder that is removed at the end):
- layout, when the window opens, at its minimum size and at 1920 x 1032, in Lockin 1 and Lockin 2: the 'active' box
  (activeLockin1/2) is the first column of the settings row, beside the Sensitivity column, on the line of the
  Sensitivity box (vertical centres within 1 px, the box within the height of the Sensitivity box, below the label
  line), with a spacer of at least the label height directly above it (spacing 0);
  the connection LED (Lockin1/2_connect) is the first item of the readout row below, in the same column (same x and
  width, LED centre under the tick box); the readout box starts where the Sensitivity box starts; the LED is as large
  as the Stage1, power meter and flip mount LEDs and does not make the readout row higher;
- the two boxes are identical: the same stretch factors, spacing, margins and size constraint of their layouts, the
  same size limits and policies of their controls, and the controls at the same places with the same sizes (1 px);
- the LED tooltips name their lock-in (they were copied from the flip mount LED, which keeps its own);
- logic, as for the other connection LEDs: both LEDs off when the program starts (the LED widgets are made to come up
  on in this test, so only the program can turn them off); Conn. Instr. turns the LED of a lock-in on when it
  connects and shows it at once (events are processed with the LED on); a lock-in that does not open or does not
  answer *IDN? leaves its LED off and the other lock-in's LED as it was; Conn. Instr. on a connected lock-in keeps its
  LED on; Close Instr. turns off the LED of a ticked lock-in and leaves an unticked one connected with its LED on,
  also when close() raises; on exit (closeInstruments(only_active=False), boxes unticked) both LEDs go off, also when
  close() raises.

    python OPTP_System/tests/test_thz_lockin_leds.py [path to the GUI .py, default ThorlabsStage v1.2]

On ThorlabsStage v1.1 (no lock-in LEDs) the test fails.
"""
import os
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
       else ROOT / 'THz_emission_system/THz_emission_system_ThorlabsStage_v1.2.py')
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_lockin_leds_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QPoint, QRect, QSettings, Qt
from PySide6.QtWidgets import QApplication, QLabel, QLayout, QMessageBox, QStyle, QStyleOptionButton

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_lockin_leds_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)


def data_folder(self):
    self.dataSave_path = str(TMP)
    self.ui.dataSavePath.setText(str(TMP))
    return str(TMP)


ns['moSys'].setup_data_folder = data_folder
printed = []
ns['print'] = lambda *args, **kwargs: printed.append(' '.join(str(a) for a in args))
QMessageBox.warning = staticmethod(lambda *args: None)


class FakeSR830(ns['SR830']):
    """The SR830 driver without VISA: open(), *IDN? and close() can be made to fail; the settings reads are fixed."""
    made = []
    open_error = ''    # what open() returns ('' = opened)
    idn_fails = False

    def __init__(self, resource, timeout_ms=1000):
        super().__init__(resource, timeout_ms)  # only keeps the address
        self.opened = self.closed = self.close_fails = False
        FakeSR830.made.append(self)

    def open(self):
        self.opened = not FakeSR830.open_error
        return FakeSR830.open_error

    def idn(self):
        if FakeSR830.idn_fails:
            raise TimeoutError('simulated: no answer to *IDN?')
        return 'Stanford_Research_Systems,SR830,s/n00000,ver1.07'

    def close(self):
        self.closed = True
        if self.close_fails:
            raise RuntimeError('simulated: the session is already gone')

    def get_sensitivity_index(self):
        return 23

    def get_time_constant_index(self):
        return 8

    def get_phase(self):
        return 0.0


ns['SR830'] = FakeSR830
Led = ns['LedIndicator']
led_init = Led.__init__


def led_comes_up_on(self, *args, **kwargs):
    led_init(self, *args, **kwargs)
    self._status = True


Led.__init__ = led_comes_up_on  # an LED the program does not initialise would show "connected"
app = QApplication.instance() or QApplication([])
spare = Led()
comes_up_on = spare.status is True
spare.deleteLater()
m = ns['moSys']()
Led.__init__ = led_init
ui = m.ui
m.qwait_time = lambda ms: None
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


def finish():
    m.stop_realtime_readers()
    m.stop_console_mirror()
    ui.close()
    shutil.rmtree(TMP, ignore_errors=True)
    report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
    sys.exit(0 if results and all(results) else 1)


ui.setAttribute(Qt.WA_DontShowOnScreen, True)
ui.show()
app.processEvents()

have = all(hasattr(ui, f'Lockin{g}_connect') for g in '12')
check('Lock-in 1/2 connection LEDs exist (Lockin1_connect, Lockin2_connect)', have)
if not have:
    finish()
led1, led2 = ui.Lockin1_connect, ui.Lockin2_connect


def leds():
    return led1.status, led2.status


# ---- layout ----
def rect(w, group):
    p = w.mapTo(group, QPoint())
    return QRect(p.x(), p.y(), w.width(), w.height())


def holder(group, thing):
    """(layout of the group that directly holds the widget or layout, index in it)"""
    for lay in group.findChildren(QLayout):
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if item.widget() is thing or item.layout() is thing:
                return lay, i
    return None, -1


def mid_y(r):
    return r.y() + r.height() / 2


def lockin_layout(g):
    """Problems with the 'active' box, its spacer, the LED and the readout box of Lockin g (empty: none)."""
    grp = getattr(ui, f'lockin{g}Group')
    cb, led = getattr(ui, f'activeLockin{g}'), getattr(ui, f'Lockin{g}_connect')
    sens, num = getattr(ui, f'sensitivity{g}'), getattr(ui, f'realDisChart{g}Num')
    label = next((lab for lab in grp.findChildren(QLabel) if lab.text() == 'Sensitivity'), None)
    col, ci = holder(grp, cb)
    row, ri = holder(grp, col) if col is not None else (None, -1)
    sens_col = holder(grp, sens)[0]
    readout_row, li = holder(grp, led)
    bad = []
    if label is None or col is None or row is None or readout_row is None:
        return [f'not found: label {label}, column {col}, row {row}, readout row {readout_row}']
    if not (col.count() == 2 and ci == 1 and col.itemAt(0).spacerItem() is not None and col.spacing() == 0):
        bad.append(f'box column: {col.count()} items, box at {ci}, spacer first {col.itemAt(0).spacerItem() is not None}, '
                   f'spacing {col.spacing()}')
    if not (ri == 0 and row.stretch(0) == 0 and holder(grp, sens_col)[0] is row):
        bad.append(f'settings row: box column at {ri}, stretch {row.stretch(0)}, Sensitivity column in the same row '
                   f'{holder(grp, sens_col)[0] is row}')
    rc, rs, rl, rled, rn = rect(cb, grp), rect(sens, grp), rect(label, grp), rect(led, grp), rect(num, grp)
    sp = col.itemAt(0).geometry()
    if not (sp.height() >= rl.height() and sp.y() + sp.height() == rc.y() and rc.y() >= rl.y() + rl.height()):
        bad.append(f'spacer {sp.getRect()} not of label height {rl.height()} directly above the box {rc.getRect()}, '
                   f'below the label line {rl.getRect()}')
    if not (abs(mid_y(rc) - mid_y(rs)) <= 1 and rc.y() >= rs.y() - 1 and rc.y() + rc.height() <= rs.y() + rs.height() + 1):
        bad.append(f'box {rc.getRect()} not on the line of the Sensitivity box {rs.getRect()}')
    opt = QStyleOptionButton()
    cb.initStyleOption(opt)
    tick = cb.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, cb).translated(rc.topLeft())
    led_mid = rled.x() + rled.width() / 2
    if not (rled.x() == rc.x() and rled.width() == rc.width() and rled.y() >= rc.y() + rc.height()
            and tick.x() <= led_mid <= tick.x() + tick.width()):
        bad.append(f'LED {rled.getRect()} not in the column of the box {rc.getRect()} (tick box {tick.getRect()})')
    if not (li == 0 and readout_row.stretch(0) == 0 and holder(grp, num)[0] is readout_row):
        bad.append(f'readout row: LED at {li}, stretch {readout_row.stretch(0)}')
    if rn.x() != rs.x():
        bad.append(f'readout box starts at x {rn.x()}, Sensitivity box at {rs.x()}')
    others = [i for i in range(readout_row.count()) if i != li]
    if not (readout_row.minimumSize().height() == max(readout_row.itemAt(i).minimumSize().height() for i in others)
            and readout_row.sizeHint().height() == max(readout_row.itemAt(i).sizeHint().height() for i in others)):
        bad.append(f'the LED makes the readout row higher (row min {readout_row.minimumSize().height()}, '
                   f'hint {readout_row.sizeHint().height()})')
    return bad


NAMES = ('activeLockin{}', 'Lockin{}_connect', 'sensitivity{}', 'timeConst{}', 'wait{}multip', 'wait{}', 'realDisChart{}',
         'realDisChart{}Num', 'phase{}', 'autoZero{}', 'realtimeDisp{}')


def places(g):
    grp = getattr(ui, f'lockin{g}Group')
    found = {n.format('N'): rect(getattr(ui, n.format(g)), grp) for n in NAMES}
    found.update({f'label {lab.text()}': rect(lab, grp) for lab in grp.findChildren(QLabel)})
    return grp.size(), found


sizes = (('opening', None), ('minimum', 'min'), ('1920x1032', (1920, 1032)))
for name, size in sizes:
    if size == 'min':
        ui.resize(ui.minimumSizeHint())
    elif size:
        ui.resize(*size)
    app.processEvents()
    bad = {g: lockin_layout(g) for g in '12'}
    check(f'window {ui.width()}x{ui.height()}: in Lockin 1 and 2 the active box is the first column of the settings row, '
          f'on the line of the Sensitivity box under a label-line spacer; the LED below it in the same column; the '
          f'readout box under the Sensitivity box; the LED does not raise the readout row', not any(bad.values()), bad)
    (size1, at1), (size2, at2) = places('1'), places('2')
    off = {k: (at1[k].getRect(), at2.get(k) and at2[k].getRect()) for k in at1
           if k not in at2 or any(abs(a - b) > 1 for a, b in zip(at1[k].getRect(), at2[k].getRect()))}
    check(f'window {ui.width()}x{ui.height()}: Lockin 1 {size1.width()}x{size1.height()} and Lockin 2 '
          f'{size2.width()}x{size2.height()}: the same controls at the same places with the same sizes (within 1 px)',
          not off and set(at1) == set(at2) and abs(size1.width() - size2.width()) <= 1
          and size1.height() == size2.height(), off)

LAYOUTS = (('horizontalLayout_17', 'horizontalLayout_18'), ('horizontalLayout_4', 'horizontalLayout_5'),
           ('verticalLayout_58', 'verticalLayout_61'), ('gridLayout_22', 'gridLayout_21'))


def layout_sig(lay):
    if lay is None:
        return None
    m_ = lay.contentsMargins()
    return (type(lay).__name__, lay.spacing(), (m_.left(), m_.top(), m_.right(), m_.bottom()), lay.sizeConstraint(),
            [lay.stretch(i) for i in range(lay.count())] if hasattr(lay, 'stretch') else None)


def widget_sig(w):
    p = w.sizePolicy()
    return (w.minimumSize().toTuple(), w.maximumSize().toTuple(), p.horizontalPolicy(), p.verticalPolicy())


sigs = {}
for a, b in LAYOUTS:
    sigs[(a, b)] = (layout_sig(ui.findChild(QLayout, a)), layout_sig(ui.findChild(QLayout, b)))
sigs[('box column', '')] = (layout_sig(holder(ui.lockin1Group, ui.activeLockin1)[0]),
                            layout_sig(holder(ui.lockin2Group, ui.activeLockin2)[0]))
for n in NAMES + ('lockin{}Group',):
    sigs[(n.format('1'), n.format('2'))] = (widget_sig(getattr(ui, n.format('1'))), widget_sig(getattr(ui, n.format('2'))))
differ = {k: v for k, v in sigs.items() if v[0] != v[1] or v[0] is None}
check('Lockin 1 and 2: the same stretch factors, spacing, margins and size constraint of their layouts (settings row '
      + str(sigs[LAYOUTS[0]][0] and sigs[LAYOUTS[0]][0][4]) + ', readout row ' + str(sigs[LAYOUTS[1]][0] and sigs[LAYOUTS[1]][0][4])
      + ', box ' + str(sigs[LAYOUTS[2]][0] and sigs[LAYOUTS[2]][0][4]) + ') and the same size limits and policies of their controls',
      not differ, differ)
other = {n: getattr(ui, n).size().toTuple() for n in ('stage1Led', 'PMLed', 'FM_connect')}
check(f'the lock-in LEDs {led1.width()}x{led1.height()} / {led2.width()}x{led2.height()} as large as the other '
      f'connection LEDs {other}', all(s == led1.size().toTuple() == led2.size().toTuple() for s in other.values()))

# ---- tooltips ----
tips = [getattr(ui, f'Lockin{g}_connect').toolTip() for g in '12']
check('LED tooltips: "Lock-in 1/2 connection", what on and off mean and how to connect, no flip mount; the flip mount '
      'LED keeps its own',
      all(f'Lock-in {g} connection' in t and 'On:' in t and 'Off:' in t and 'Conn. Instr.' in t
          and 'flip mount' not in t.lower() for g, t in zip('12', tips))
      and 'Flip mount connection' in ui.FM_connect.toolTip(), tips)

# ---- logic ----
check('when the program starts both lock-in LEDs are off (in this test an LED widget comes up on)',
      comes_up_on and leds() == (False, False), f'comes up on {comes_up_on}, LEDs {leds()}')

seen = []


class SeenApp(QApplication):
    """QApplication as the program sees it: records both LEDs whenever the program processes events."""

    @staticmethod
    def processEvents(*args):
        seen.append(leds())
        QApplication.processEvents(*args)


ns['QApplication'] = SeenApp
for box in ('activeLockin1', 'activeLockin2', 'activeStage1', 'activeStage2', 'activeRot1', 'activeRot2', 'activeRot3',
            'activeiTC', 'activePowerMeter', 'activeFlipMount'):
    getattr(ui, box).setChecked(False)

ui.activeLockin1.setChecked(True)
seen.clear()
m.connectInstruments()
dev1 = m.lockin1
check('Conn. Instr. with Lock-in 1 ticked: it connects, its LED goes on and is shown at once (events processed with the '
      'LED on); the Lock-in 2 LED stays off',
      isinstance(dev1, FakeSR830) and dev1.opened and leds() == (True, False) and (True, False) in seen,
      f'lockin1={dev1}, LEDs {leds()}, LEDs when events were processed {seen}')

made = len(FakeSR830.made)
m.connectInstruments()
check('Conn. Instr. again: Lock-in 1 already connected, the same instrument, its LED stays on',
      m.lockin1 is dev1 and len(FakeSR830.made) == made and leds() == (True, False)
      and any('Lock-in 1 is already connected' in p for p in printed), f'LEDs {leds()}')

ui.activeLockin2.setChecked(True)
for what, setup in (('does not open', lambda: setattr(FakeSR830, 'open_error', 'simulated: resource not found')),
                    ('does not answer *IDN?', lambda: setattr(FakeSR830, 'idn_fails', True))):
    setup()
    made, said = len(FakeSR830.made), len(printed)
    m.connectInstruments()
    FakeSR830.open_error, FakeSR830.idn_fails = '', False
    failed = FakeSR830.made[-1]
    check(f'Lock-in 2 {what}: no instrument, its LED stays off, the driver object closed; Lock-in 1 still connected with '
          f'its LED on',
          m.lockin2 is None and len(FakeSR830.made) == made + 1 and failed.closed and leds() == (True, False)
          and m.lockin1 is dev1 and not dev1.closed and any('Lock-in 2 connection failed' in p for p in printed[said:]),
          f'lockin2={m.lockin2}, LEDs {leds()}')

seen.clear()
m.connectInstruments()
dev2 = m.lockin2
check('Conn. Instr. once more: Lock-in 2 connects, both LEDs on, the Lock-in 2 LED shown at once',
      isinstance(dev2, FakeSR830) and m.lockin1 is dev1 and leds() == (True, True) and (True, True) in seen,
      f'LEDs {leds()}, LEDs when events were processed {seen}')

ui.activeLockin1.setChecked(False)
m.closeInstruments(only_active=True)
check('Close Instr. with only Lock-in 2 ticked: Lock-in 2 closed and its LED off; Lock-in 1 (unticked) stays connected, '
      'LED on',
      dev2.closed and m.lockin2 is None and m.lockin1 is dev1 and not dev1.closed and leds() == (True, False),
      f'LEDs {leds()}')

ui.activeLockin1.setChecked(True)
dev1.close_fails = True
m.closeInstruments(only_active=True)
check('Close Instr. with Lock-in 1 ticked and its close() raising: reference dropped, LED off',
      dev1.closed and m.lockin1 is None and leds() == (False, False)
      and any('error while closing Lock-in1' in p for p in printed), f'LEDs {leds()}')

m.connectInstruments()
d1, d2 = m.lockin1, m.lockin2
both_on = isinstance(d1, FakeSR830) and isinstance(d2, FakeSR830) and leds() == (True, True)
ui.activeLockin1.setChecked(False)
ui.activeLockin2.setChecked(False)
d2.close_fails = True
m.stop_realtime_readers()
m.closeInstruments(only_active=False)
check('exit (closeInstruments(only_active=False), boxes unticked): both lock-ins closed, both LEDs off, also the one '
      'whose close() raises',
      both_on and d1.closed and d2.closed and m.lockin1 is None and m.lockin2 is None and leds() == (False, False),
      f'connected before {both_on}, LEDs {leds()}')

finish()
