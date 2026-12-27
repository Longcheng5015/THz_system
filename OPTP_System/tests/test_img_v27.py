"""OPTP Imaging v2.7: the THz Emission PIStage v2.9 queue / recipe / soak / phase changes and the PIStage v3.0
beam-safety fixes as Imaging has them, with the real scan worker and fake instruments that record every call.

1. Static: version strings; every self.ui name exists; Del. Queue in the Scan Queue box; 'Soak after pass (s)' in
   PM config (0 .. 3600 s, default 0); the PM config / Notify tabs inside a 'Settings' group box; the phase boxes
   have arrows of 1 deg; the left half (tabWidget) is not wider than in v2.6 at the opening size, the minimum size
   and 1920 x 1032, and the Lock-in rows' texts fit there (native platform, real fonts).
2. Queue Conf. waits for Run (title 'waiting for Run', nothing moves); a second Queue Conf. is refused while one
   waits; Del. Queue deletes it; Run starts it and it runs to its end; Del. Queue clears an ended queue and is
   disabled during a queued scan; Stop with a queue waiting only deletes it (no ScanLog line, no mail).
3. Soak after pass at both of Imaging's Pass points: without temperature points (Pass -> soak -> data file, the first
   read at least N s after the Pass) and after a temperature point's stabilization; 0 s waits nothing; a Ref. Block
   scan does not soak; Stop during the soak ends the scan at once (no data file, beam blocked); the ScanLog header
   names the soak; the wait runs in steps of 5 s.
4. Recipes: the soak is written only when not 0; a recipe without it loads with 0 s; Imaging v2.6's own validator
   accepts a v2.7 export with soak 0 and a lock-in block and refuses one with a soak. Lock-in settings of each
   connected lock-in are exported outside 'parameters'; on import they are sent to each active connected lock-in and
   read back (wait boxes keep the recipe's values); an inactive lock-in is skipped, a disconnected one gets a
   warning, an invalid block is refused, a readback that differs is an error; a queue applies each file's settings.
5. Phase arrows: a step sends the phase at once and reads it back; typing sends nothing until Enter.
6. The PIStage v2.9 review fixes: a stopped queue's timer does not start a new queue without Run; Run validates the
   waiting files and checks their instruments again; a lock-in readback failure at the first queued scan blocks the
   beam before its one warning; a disconnected lock-in is named when another fails; a failed command still reads
   back; the phase is compared at 0.01 deg (wrapped at +-180) with 2 decimals; the Pass channel note comes first.
7. Beam safety (PIStage v3.0): a queue that never ran blocks with its files' AutoBlock and Pass channel; a plan
   outside the travel is rejected before the Pass (Imaging: in a temperature scan after the Block before the
   change and before the ramp, also at a later temperature point, whose earlier file is kept) and reported after
   the end Block; a two-temperature 2D_IMG scan with descending X and Y runs Block -> plan -> setpoint -> Pass ->
   reads at each point, reads each grid point in Imaging's order and stores each reading at its place; a Stop
   during a slow plan sends no setpoint; Stop while the mount opens (both Pass points; queued with a slow ScanLog line; Exit) ends the
   scan before the data file and any stage move; a queue stopped before any scan writes its stop line to the day's
   ScanLog file of the current folder; one queue timer (a stopped queue's timer, a retried Run start); the window's
   X goes through Exit (last scenario: the real event loop and the real app.quit(); the instruments close only after
   the scan has ended with the beam blocked).

    python OPTP_System/tests/test_img_v27.py [path to the GUI .py, default OPTP Imaging v2.7]

No hardware, no mail (SYS_COM_MAIL_DIR points at an empty temporary folder). Native platform with the window off
screen. QSettings and data go to a temporary folder that is removed at the end. Dialogs are answered by the test.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import h5py
import numpy as np

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
MAIL_DIR = tempfile.mkdtemp(prefix='img_v27_mail_')  # empty: no sender account on this "PC"
os.environ['SYS_COM_MAIL_DIR'] = MAIL_DIR
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'OPTP_image_System/OPTP_iTC_image_v2.7.py')
os.chdir(SRC.parent)  # Imaging loads its .ui by a relative name
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'img_v27_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QDialog, QFileDialog, QGroupBox, QMessageBox

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='img_v27_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)
SCEN = ['init']
V26 = {'page': 826, 'open': 832, 'min': 790, 'max': 948}  # v2.6 measured on the lab PC (windows11, PySide6 6.11)


def data_folder(self):
    folder = TMP / SCEN[0]
    folder.mkdir(exist_ok=True)
    self.dataSave_path = str(folder)
    self.ui.dataSavePath.setText(str(folder))
    return str(folder)


def no_mail(*args, **kwargs):
    raise RuntimeError('no mail in this test')


ns['moSys'].setup_data_folder = data_folder
ns['list_mail_accounts'] = lambda *args, **kwargs: []
ns['verify_mail_account'] = ns['send_mail'] = no_mail
ns['print'] = lambda *args, **kwargs: None
warnings, questions, infos, unexpected, ANSWER = [], [], [], [], [QMessageBox.Yes]
QMessageBox.warning = staticmethod(lambda *args, **kwargs: warnings.append(args[2]))
QMessageBox.question = staticmethod(lambda *args, **kwargs: (questions.append(args[2]), ANSWER[0])[1])
QMessageBox.information = staticmethod(lambda *args, **kwargs: infos.append(args[2]))
QMessageBox.critical = staticmethod(lambda *args, **kwargs: unexpected.append(args[2]))
# no other dialog may appear on the screen: one that is opened is recorded and rejected at once
QDialog.exec = lambda self, *args: (unexpected.append(type(self).__name__), 0)[1]
QMessageBox.exec = lambda self, *args: (unexpected.append('QMessageBox'), 0)[1]

app = QApplication.instance() or QApplication([])
m = ns['moSys']()
ui = m.ui
ui.setAttribute(Qt.WA_DontShowOnScreen, True)
ui.show()
for _ in range(5):
    app.processEvents()
results = []
calls = []  # (time.monotonic(), device, method, argument)
mails = []
m.send_scan_notification = lambda result, block, scan=True: mails.append(result)


def report(msg):
    REAL.write(msg + '\n')
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition else f'  [{detail}]'))


def log(device, method, arg=None):
    calls.append((time.monotonic(), device, method, arg))


class Stage1:
    """Like thorlabs_LinearStage_BBD202.LinearStage (Imaging's Stage1, the THz delay line): mm, move_to() returns
    nothing, position() reads back. delay: seconds per move."""
    def __init__(self, delay=0.0, limits=(0.0, 220.0)):
        self.pos, self.delay, self.limits = 10.0, delay, limits

    def move_to(self, target):
        log('stage1', 'move_to', target)
        time.sleep(self.delay)
        self.pos = target

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.limits


class Axis:
    """Like thorlabs_RotaryStage as Imaging's X / Y stages (Rotary1 / Rotary2): move_to() returns nothing, position()
    reads back. resolve_target() is called by the plan's travel check only: it notes where the flip mount stands and
    takes slow seconds (a slow plan); a 360 deg axis wraps, any other refuses targets outside its travel."""
    def __init__(self, name, low, high, slow=0.0, reject_after=None):
        self.name, self.low, self.high, self.slow, self.pos, self.plan_fm = name, low, high, slow, low, []
        self.reject_after = reject_after  # refuse every target from this many checks on (a later point's plan)

    def resolve_target(self, target):
        self.plan_fm.append(m.flipmount.pos if m.flipmount is not None else None)
        log('plan', 'resolve_target', target)
        time.sleep(self.slow)
        if self.reject_after is not None and len(self.plan_fm) > self.reject_after:
            raise ValueError(f'{target} refused (test)')
        if self.high - self.low == 360:
            return target % 360
        if not self.low <= target <= self.high:
            raise ValueError(f'{target} outside {self.low} .. {self.high}')
        return target

    def move_to(self, target):
        log(self.name, 'move_to', target)
        self.pos = target % 360 if self.high - self.low == 360 else target

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.low, self.high


READINGS = []  # (temperature setpoint, X, Y, Stage1) at every snap() of a Lockin with by_position=True


def position_reading(x, y, s1, kelvin):
    """The reading a by_position Lockin returns where the stages stand and at which setpoint: every grid point, Stage1
    point and temperature point differ."""
    return round(1000.0 * x + y + 1e5 * (s1 - 5.0) + 1e6 * (kelvin - 300.0), 6)


class Lockin:
    """SR830-like: snap(1, 2), settings by index, phase in degrees (shown within +-180); ignore_sets: commands are
    taken but not applied; fail: the name of a method that raises; phase_error: added to a phase that is set."""
    def __init__(self, name='lockin1', sens=23, tc=8, phase=0.0, ignore_sets=False, fail=None, phase_error=0.0,
                 by_position=False):
        self.name, self.sens, self.tc, self.phase, self.ignore = name, sens, tc, phase, ignore_sets
        self.fail, self.phase_error, self.by_position = fail, phase_error, by_position

    def snap(self, *params):
        log(self.name, 'snap')
        if self.by_position:  # X depends on where Rotary1 (X), Rotary2 (Y) and Stage1 stand
            x, y, s1, kelvin = m.rotary1.pos, m.rotary2.pos, m.stage1.pos, m.mercuryiTC.target
            READINGS.append((kelvin, x, y, s1))
            value = position_reading(x, y, s1, kelvin)
            return [value, -value][:len(params)]
        return [1.0, -1.0][:len(params)]

    def set_sensitivity(self, index):
        log(self.name, 'set_sensitivity', index)
        if not self.ignore:
            self.sens = index

    def set_time_constant(self, index):
        log(self.name, 'set_time_constant', index)
        if self.fail == 'set_time_constant':
            raise RuntimeError('timeout')
        if not self.ignore:
            self.tc = index

    def set_phase(self, value):
        log(self.name, 'set_phase', round(value, 2))
        if not self.ignore:
            self.phase = round((value + 180) % 360 - 180 + self.phase_error, 2)

    def get_sensitivity_index(self):
        log(self.name, 'get_sensitivity_index')
        return self.sens

    def get_time_constant_index(self):
        log(self.name, 'get_time_constant_index')
        return self.tc

    def get_phase(self):
        log(self.name, 'get_phase')
        if self.fail == 'get_phase':
            raise RuntimeError('no answer')
        return self.phase


class FlipMount:
    """Like thorlabs_MFF02: positions 1 and 2 (CH1 passes). slow: seconds a move to that position takes; stuck:
    positions it never reaches."""
    def __init__(self, pos=2, slow=None, stuck=()):
        self.pos, self.slow, self.stuck = pos, slow or {}, set(stuck)

    def move_to(self, target):
        log('flipmount', 'move_to', target)
        time.sleep(self.slow.get(target, 0.0))
        if target not in self.stuck:
            self.pos = target

    def position(self):
        log('flipmount', 'position')
        return self.pos


class MercuryiTC:
    """Like Oxford_mercuryiTC_Thread.MercuryiTC as a temperature scan uses it; the sensor reads the setpoint at once."""
    def __init__(self):
        self.io_lock, self.target = threading.RLock(), None

    def set_temp_point(self, uid, target):
        log('itc', 'set_temp_point', target)
        self.target = target
        return target

    def read_temperature(self, uid):
        return self.target if self.target is not None else 295.0

    def enable_auto_pid_table(self, uid, on):
        return True

    def enable_pid_control(self, uid, on):
        return True


m.ask_queue_order = lambda entries: list(range(len(entries)))
CFG = TMP / 'configs'
CFG.mkdir()


def setup(name, soak=0, stage_delay=0.0, points=3, ref_block=False):
    SCEN[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    for box in ('activeStage2', 'activeRot1', 'activeRot2', 'activeRot3', 'activeLockin2', 'activeiTC', 'ScanT',
                'activePowerMeter', 'pmRecord', 'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)  # CH1 passes: Pass = position 1, Block = position 2
    ui.fmRefBlock.setChecked(ref_block)
    ui.wait1.setValue(0)
    ui.wait2.setValue(0)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.iPos1.setValue(5.0)
    ui.stage1Step1.setValue(1)
    ui.stage1Step1NO.setValue(points)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    if hasattr(ui, 'beamSoak'):  # v2.7; without it the beam-safety scenarios still run on v2.6
        ui.beamSoak.setValue(soak)
    m.cali_table = None
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    m.stage1, m.stage2, m.rotary1, m.rotary2, m.rotary3 = Stage1(stage_delay), None, None, None, None
    m.lockin1, m.lockin2 = Lockin(), None
    m.refresh_lockin_settings('lockin1')  # the boxes show this fake's settings, not the previous scenario's
    m.flipmount = FlipMount()
    m.powermeter = m.mercuryiTC = None
    m.setup_data_folder()
    m.update_lockin_controls()
    calls.clear(); warnings.clear(); questions.clear(); mails.clear(); infos.clear()


def temperature_setup(points=(300.0,)):
    m.mercuryiTC, m.uid_TEMP, m.uid_HTR = MercuryiTC(), 'MB1.T1', 'MB0.H1'
    ui.activeiTC.setChecked(True)
    ui.ScanT.setChecked(True)
    ui.T_stab_cnt.setValue(1); ui.Tolerance.setValue(0.3); ui.waitiTC.setValue(1)  # stable at the first read
    m.tp_manager.temp_sequence = list(points)
    m.tp_manager.update_list_widget()


def export(name, keep_lockin=True, **changes):
    """Exp. Conf. (the real path), then changes; keep_lockin=False drops the lock-in block (beam-safety scenarios)."""
    path = Path(m.export_scan_config(str(CFG / name)))
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not keep_lockin:
        payload.pop('lockin_settings', None)
    for key, value in changes.items():
        if key == 'lockin_settings':
            payload['lockin_settings'] = value
        else:
            payload['parameters'][key] = value
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return path


def pump(until, timeout=10.0):
    deadline = time.monotonic() + timeout
    while not until() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    return until()


def idle():
    thread = m.scan_Thread
    return not m._scan_queue_total and not m._scanning and (thread is None or not thread.isRunning())


def scanlog():
    path = getattr(m, '_scan_log_path', None)
    return Path(path).read_text(encoding='utf-8') if path and Path(path).exists() else ''


def last_block():
    text = scanlog()
    return text[text.rfind('Scan started'):]


def h5_files():
    return sorted((TMP / SCEN[0]).glob('*.h5'))


def fm_moves():
    return [arg for _, dev, meth, arg in calls if dev == 'flipmount' and meth == 'move_to']


def queue(paths):
    QFileDialog.getOpenFileNames = staticmethod(lambda *args, **kwargs: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)


def fail_apply(payload, config_dir):
    raise RuntimeError('Calibration file not found (removed after Run)')


REAL_DIALOGS = {name: getattr(QFileDialog, name) for name in ('getOpenFileName', 'getOpenFileNames')}


def scenario(title, body):
    try:
        body()
    except Exception as e:
        import traceback
        check(f'{title}: runs', False, f'{type(e).__name__}: {e} {traceback.format_exc()[-600:]}')
    finally:
        pump(idle, 30)
        for attr in ('apply_scan_config', 'runScan', 'on_scan_thread_finished', 'append_scan_log', 'closeInstruments',
                     '_sleep_unless_stopped', 'scan_log_event', 'get_step_array'):
            m.__dict__.pop(attr, None)
        for name, real in REAL_DIALOGS.items():
            setattr(QFileDialog, name, real)
        if m.__dict__.get('mercuryiTC') is not None:
            m.mercuryiTC = None
        ANSWER[0] = QMessageBox.Yes


SENS = ns['SR830'].get_sensitivity_labels()
TCS = ns['SR830'].get_time_constant_labels()


# ---- 1. static ----
def static_checks():
    version = SRC.stem.split('_')[-1]
    check(f'window title names {version}', version in ui.windowTitle(), ui.windowTitle())
    payload = m.collect_scan_config()
    check(f"export: format 'OPTP_Image.scan_config', application_version {version[1:]}",
          payload['format'] == 'OPTP_Image.scan_config' and payload['application_version'] == version[1:],
          (payload['format'], payload['application_version']))
    names = set(re.findall(r'self\.ui\.(\w+)', source)) - {'findChildren', 'findChild', 'grab', 'setEnabled', 'close', 'show',
                                                           'width', 'height', 'resize', 'setAttribute', 'statusBar', 'style',
                                                           'installEventFilter'}
    missing = sorted(n for n in names if not hasattr(ui, n))
    check(f'every self.ui name used by the program exists ({len(names)})', not missing, missing)
    box = getattr(ui, 'deleteQueue', None)
    check('Del. Queue sits in the Scan Queue box, text fits, clickable look',
          box is not None and ui.queueGroup.isAncestorOf(box) and box.text() == 'Del. Queue'
          and box.sizeHint().width() <= box.width() and box.property('mytype') == 'clickable_button',
          box and (box.parent().objectName(), box.sizeHint().width(), box.width()))
    soak, label = getattr(ui, 'beamSoak', None), getattr(ui, 'fmLabel_soak', None)
    check('Soak after pass (s): in PM config, 0 .. 3600 s, default 0, label text fits',
          soak is not None and label is not None and ui.configTab2.isAncestorOf(soak)
          and (soak.minimum(), soak.maximum(), soak.value()) == (0, 3600, 0)
          and label.text() == 'Soak after pass (s)' and label.sizeHint().width() <= label.width() + 1,
          soak and label and (soak.minimum(), soak.maximum(), soak.value(), label.sizeHint().width(), label.width()))
    group = getattr(ui, 'configGroup', None)
    check("the PM config / Notify tabs sit in a group box titled 'Settings'",
          isinstance(group, QGroupBox) and group.title() == 'Settings' and group.isAncestorOf(ui.configTabs)
          and ui.configTabs.currentIndex() == 0, group and (type(group).__name__, group.title(), ui.configTabs.currentIndex()))
    for n in (1, 2):
        box = getattr(ui, f'phase{n}')
        check(f'phase{n}: arrows of 1 deg (as OPTP v5.0), 2 decimals, typing applies only on Enter',
              box.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.UpDownArrows and box.singleStep() == 1.0
              and box.decimals() == 2 and not box.keyboardTracking(),
              (box.buttonSymbols(), box.singleStep(), box.keyboardTracking()))
    page = ui.tabWidget.widget(0).sizeHint().width()
    check(f"the Scan page asks for no more width than in v2.6 (size hint {page} <= {V26['page']} px)", page <= V26['page'], page)
    opened = (ui.width(), ui.height())
    mins = ui.minimumSizeHint()
    for label, size in (('open', opened), ('min', (mins.width(), mins.height())), ('max', (1920, 1032))):
        ui.resize(*size)
        for _ in range(6):
            app.processEvents()
        rows = []
        for n in (1, 2):
            reading, phase = getattr(ui, f'realDisChart{n}Num'), getattr(ui, f'phase{n}')
            phase.setValue(-123.45)
            app.processEvents()
            need_r = reading.fontMetrics().horizontalAdvance('-1.2345e-02') + 8
            need_p = phase.fontMetrics().horizontalAdvance('-123.45°') + 8
            buttons = [(b.width(), b.fontMetrics().horizontalAdvance(b.text()) + 12)
                       for b in (getattr(ui, f'autoZero{n}'), getattr(ui, f'realtimeDisp{n}'))]
            rows.append((reading.width() >= need_r and phase.lineEdit().width() >= need_p and all(w >= need for w, need in buttons),
                         reading.width(), need_r, phase.lineEdit().width(), need_p, buttons))
            phase.clear()
        left = ui.tabWidget.width()
        check(f"window {ui.width()} x {ui.height()} ({label}): left half {left} px <= v2.6's {V26[label]} px; both Lock-in rows: "
              f"reading box, phase edit (-123.45°), Auto Zero and Realtime fit their text",
              left <= V26[label] and all(r[0] for r in rows), (left, rows))
    ui.resize(*opened)
    for _ in range(6):
        app.processEvents()


scenario('static', static_checks)


# ---- 2. Queue Conf. waits for Run; Del. Queue ----
def queue_waits():
    setup('queue')
    a, b = export('q_a.json'), export('q_b.json')
    queue([a, b])
    rows = [ui.queueList.item(i).text() for i in range(ui.queueList.count())]
    check('after Queue Conf. nothing runs: no scan, no move, the box says "waiting for Run"; the status bar says to press Run',
          not m._scanning and not calls and m.queue_waiting() and len(rows) == 3 and 'waiting for Run' in rows[0]
          and 'press Run' in ui.statusbar.currentMessage(), (m._scanning, calls[:3], rows, ui.statusbar.currentMessage()))
    queue([a, b])
    check('a second Queue Conf. is refused while one waits (Run or Del. Queue)', any('already waiting' in w for w in warnings), warnings)
    warnings.clear()
    ui.deleteQueue.click()
    check('Del. Queue deletes the waiting queue (empty box, no queue)', not m._scan_queue_total and ui.queueList.count() == 0
          and not m.queue_waiting(), (m._scan_queue_total, ui.queueList.count()))
    queue([a, b])
    ui.runButton.click()
    started = pump(lambda: m._scanning, 5)
    title = ui.queueList.item(0).text() if ui.queueList.count() else ''
    status = ui.statusbar.currentMessage()
    check('Run starts the waiting queue (title "started"; the status bar no longer says "press Run")',
          started and 'started' in title and 'press Run' not in status, (started, title, status))
    done = pump(idle, 30)
    log_text = scanlog()
    check('the queue runs to its end: 2 data files, "Queue scan 1/2" ... "Queue finished"',
          done and len(h5_files()) == 2 and 'Queue scan 1/2' in log_text and 'Queue finished' in log_text and not warnings,
          (done, [p.name for p in h5_files()], warnings))
    ui.deleteQueue.click()
    check('Del. Queue clears the list of an ended queue', ui.queueList.count() == 0, ui.queueList.count())


def delete_disabled_during_scan():
    setup('busy', stage_delay=0.05, points=12)
    queue([export('busy.json')])
    ui.runButton.click()
    running = pump(lambda: m._scanning and m.scan_Thread is not None and m.scan_Thread.isRunning(), 5)
    disabled = not ui.deleteQueue.isEnabled()
    m.delete_scan_queue()
    still = m._scan_queue_total == 1
    pump(idle, 30)
    check('Del. Queue is disabled during a queued scan, delete_scan_queue does nothing then, enabled again afterwards',
          running and disabled and still and ui.deleteQueue.isEnabled(), (running, disabled, still, ui.deleteQueue.isEnabled()))


def stop_while_waiting():
    setup('stopwait')
    before = scanlog()
    queue([export('w.json')])
    m.stopscan()
    check('Stop with a queue waiting only deletes it: no ScanLog line, no mail, nothing moves',
          not m._scan_queue_total and scanlog() == before and not mails and not calls, (m._scan_queue_total, mails, calls[:2]))


scenario('queue waits', queue_waits)
scenario('delete disabled', delete_disabled_during_scan)
scenario('stop while waiting', stop_while_waiting)


# ---- 3. Soak after pass ----
def soak_order():
    setup('soak', soak=2)
    queue([export('soak.json')])
    ui.runButton.click()
    pump(idle, 30)
    text = scanlog()
    block = text[text.rfind('Queue scan 1/1'):]
    order = [block.find(s) for s in ('Beam PASS', 'Beam soak: waiting 2 s after the beam pass', 'Beam soak complete', 'Data file:')]
    t_pass = next((t for t, dev, meth, arg in calls if dev == 'flipmount' and arg == 1), None)
    t_read = next((t for t, dev, meth, arg in calls if meth == 'snap'), None)
    dt = t_read - t_pass if t_pass and t_read else -1
    check(f'no temperature points: Pass -> soak waiting 2 s -> soak complete -> data file; first read {dt:.2f} s after the '
          'Pass (>= 2 s); the ScanLog header names the soak',
          all(x >= 0 for x in order) and order == sorted(order) and dt >= 1.95 and 'soak 2 s after pass' in text, (order, dt, text[-600:]))


def soak_after_temperature():
    setup('soakT', soak=2)
    temperature_setup()
    ui.runButton.click()
    pump(idle, 30)
    block = last_block()
    order = [block.find(s) for s in ('Beam BLOCK', 'T point 1/1 = 300.0 K reached', 'Beam PASS', 'Beam soak: waiting 2 s',
                                     'Beam soak complete', 'Data file:')]
    setpoint = next((t for t, dev, meth, arg in calls if dev == 'itc'), None)
    t_pass = next((t for t, dev, meth, arg in calls if dev == 'flipmount' and arg == 1), None)
    t_read = next((t for t, dev, meth, arg in calls if meth == 'snap'), None)
    dt = t_read - t_pass if t_pass and t_read else -1
    check(f'Imaging\'s Pass after a temperature point\'s stabilization soaks too: Block -> 300 K reached -> Pass -> soak -> '
          f'data file; first read {dt:.2f} s after the Pass (>= 2 s)',
          setpoint is not None and all(x >= 0 for x in order) and order == sorted(order) and dt >= 1.95
          and len(h5_files()) == 1, (setpoint, order, dt, [p.name for p in h5_files()], block[-700:]))


def soak_zero_and_ref():
    setup('soak0', soak=0)
    queue([export('s0.json')])
    ui.runButton.click()
    pump(idle, 30)
    zero = 'Beam soak' not in scanlog()[scanlog().rfind('Queue scan'):]
    setup('soakref', soak=2, ref_block=True)
    queue([export('sref.json')])
    ui.runButton.click()
    pump(idle, 30)
    block = scanlog()[scanlog().rfind('Queue scan'):]
    check('soak 0 s: no soak line; a Ref. Block scan does not soak (beam blocked)',
          zero and 'Beam soak' not in block and 'Data file' in block, (zero, block[:400]))


def soak_stop():
    setup('soakstop', soak=30)
    queue([export('sstop.json')])
    ui.runButton.click()
    waiting = pump(lambda: 'Beam soak: waiting 30 s' in scanlog(), 10)
    t0 = time.monotonic()
    ui.stopButton.click()  # the program's Stop, with its question answered Yes
    ended = pump(idle, 10)
    dt = time.monotonic() - t0
    block = scanlog()[scanlog().rfind('Queue scan'):]
    check(f'Stop during the soak ends the scan in {dt:.2f} s, no data file, beam blocked',
          waiting and ended and dt < 3 and not h5_files() and m.flipmount.pos == 2 and 'Beam soak interrupted' in block,
          (waiting, ended, [p.name for p in h5_files()], m.flipmount.pos, block[:500]))


def soak_steps():
    steps, events = [], []
    m._sleep_unless_stopped = lambda s, thread=None: (steps.append(s), True)[1]
    m.scan_log_event = lambda msg, thread=None: events.append(msg)
    ui.beamSoak.setValue(12)
    ok = m.wait_beam_soak()
    first = (ok, list(steps), len(events))
    steps.clear(); events.clear(); ui.beamSoak.setValue(0)
    check('soak of 12 s waits in steps 5, 5, 2 and logs start and end; 0 s: no wait, no line',
          first == (True, [5, 5, 2], 2) and m.wait_beam_soak() and not steps and not events, (first, steps, events))


scenario('soak order', soak_order)
scenario('soak after temperature', soak_after_temperature)
scenario('soak zero / ref', soak_zero_and_ref)
scenario('soak stop', soak_stop)
scenario('soak steps', soak_steps)


# ---- 4. Recipes and lock-in settings ----
def recipes():
    setup('recipes')
    ui.beamSoak.setValue(0)
    p0 = json.loads(export('r0.json').read_text(encoding='utf-8'))
    ui.beamSoak.setValue(30)
    p30 = json.loads(export('r30.json').read_text(encoding='utf-8'))
    check('soak written only when not 0 (absent = 0 s)', 'beamSoak' not in p0['parameters'] and p30['parameters']['beamSoak'] == 30,
          ('beamSoak' in p0['parameters'], p30['parameters'].get('beamSoak')))
    v26 = {**p0, 'application_version': '2.6', 'parameters': {**p0['parameters'], 'stage1Step1NO': 400}}
    v26.pop('lockin_settings', None)  # as v2.6 saves a recipe: no soak field, no lock-in block
    ui.beamSoak.setValue(15)
    m.apply_scan_config(v26, str(CFG))
    check('a recipe as v2.6 saves it (no soak field) loads with soak 0 s', ui.beamSoak.value() == 0 and ui.stage1Step1NO.value() == 400,
          (ui.beamSoak.value(), ui.stage1Step1NO.value()))
    old = SRC.with_name('OPTP_iTC_image_v2.6.py')  # Imaging v2.6's own validator
    src6 = old.read_text(encoding='utf-8-sig')
    ns6 = {'__file__': str(old), '__name__': 'v26_defs'}
    exec(compile(src6[:src6.rindex('app = QApplication()')], str(old), 'exec'), ns6)
    ui6 = ns6['uiLoader'].load(str(old.with_suffix('.ui')))
    fake = types.SimpleNamespace(ui=ui6, SCAN_CONFIG_FIELDS=ns6['moSys'].SCAN_CONFIG_FIELDS)
    ns6['moSys']._init_scanMode_combobox(fake)
    p0['lockin_settings'] = {'lockin1': {'sensitivity': SENS[20], 'time_constant': TCS[10], 'phase_deg': 12.5}}
    try:
        ns6['moSys'].validate_scan_config(fake, p0, str(CFG)); ok6 = True
    except Exception as e:
        ok6 = f'{e}'
    try:
        ns6['moSys'].validate_scan_config(fake, p30, str(CFG)); refused30 = False
    except Exception:
        refused30 = True
    check('Imaging v2.6 loads a v2.7 recipe with soak 0 s and a lock-in block (ignored there) and refuses one with soak 30 s',
          ok6 is True and refused30, (ok6, refused30))
    ui6.deleteLater()


def lockin_settings():
    setup('lockin')
    m.lockin1 = Lockin(sens=20, tc=10, phase=12.34)
    m.refresh_lockin_settings('lockin1')
    m.update_lockin_controls()
    p = json.loads(export('lk.json').read_text(encoding='utf-8'))
    check("export: the connected lock-in's sensitivity, time constant and phase, outside parameters; none for a disconnected one",
          p.get('lockin_settings') == {'lockin1': {'sensitivity': SENS[20], 'time_constant': TCS[10], 'phase_deg': 12.34}},
          p.get('lockin_settings'))
    p['parameters']['wait1'] = 600
    ui.wait1.setValue(300)  # the recipe's 600 ms must be restored, not time constant x multiplier (TC 100 ms x 2)
    p['lockin_settings'] = {'lockin1': {'sensitivity': SENS[23], 'time_constant': TCS[8], 'phase_deg': -45.5}}
    path = CFG / 'lk2.json'; path.write_text(json.dumps(p), encoding='utf-8')
    QFileDialog.getOpenFileName = staticmethod(lambda *args, **kwargs: (str(path), 'JSON (*.json)'))
    calls.clear(); warnings.clear()
    ok = m.import_scan_config()
    sent = [(meth, arg) for _, dev, meth, arg in calls if dev == 'lockin1' and meth.startswith('set_')]
    check('import sends sensitivity, time constant and phase to the active lock-in, reads them back into the boxes; '
          'the wait box keeps the recipe value (600 ms)',
          ok and sent == [('set_sensitivity', 23), ('set_time_constant', 8), ('set_phase', -45.5)]
          and ui.sensitivity1.currentText() == SENS[23] and ui.timeConst1.currentText() == TCS[8] and abs(ui.phase1.value() + 45.5) < 1e-9
          and not warnings and ui.wait1.value() == 600,
          (ok, sent, ui.sensitivity1.currentText(), ui.timeConst1.currentText(), ui.phase1.value(), warnings, ui.wait1.value()))
    p['parameters']['activeLockin1'] = False
    path.write_text(json.dumps(p), encoding='utf-8'); calls.clear()
    m.import_scan_config()
    inactive = not [c for c in calls if c[1] == 'lockin1']
    p['parameters']['activeLockin1'] = True
    path.write_text(json.dumps(p), encoding='utf-8')
    saved, m.lockin1 = m.lockin1, None
    warnings.clear()
    m.import_scan_config()
    disconnected = any('not applied' in w for w in warnings)
    m.lockin1 = saved
    check('a lock-in the recipe marks inactive is not changed; a disconnected active one: warning "not applied"',
          inactive and disconnected, (inactive, warnings))
    bad = dict(p); bad['lockin_settings'] = {'lockin1': {'sensitivity': '7 V'}}
    path.write_text(json.dumps(bad), encoding='utf-8'); calls.clear(); warnings.clear()
    refused = m.import_scan_config() is False and not [c for c in calls if c[1] == 'lockin1'] and bool(warnings)
    m.lockin1 = Lockin(sens=20, tc=10, phase=0.0, ignore_sets=True)
    path.write_text(json.dumps(p), encoding='utf-8'); warnings.clear()
    failed = m.import_scan_config() is False and any('did not take' in w for w in warnings)
    check('an invalid lock-in block is refused (nothing sent); a lock-in that does not take the settings is reported',
          refused and failed, (refused, failed, warnings))


def queue_applies_lockin():
    setup('lkqueue')
    m.lockin1 = Lockin(sens=20, tc=10, phase=0.0)
    a = export('la.json', lockin_settings={'lockin1': {'time_constant': TCS[8]}})
    b = export('lb.json', lockin_settings={'lockin1': {'time_constant': TCS[9]}})
    queue([a, b])
    ui.runButton.click()
    pump(idle, 30)
    seq = [(meth, arg) for _, dev, meth, arg in calls if dev == 'lockin1' and meth in ('set_time_constant', 'snap')]
    first_b = seq.index(('set_time_constant', 9)) if ('set_time_constant', 9) in seq else -1
    check("a queue applies each file's lock-in settings at the start of its scan (TC 8 before scan 1, TC 9 before scan 2)",
          seq and seq[0] == ('set_time_constant', 8) and first_b > 1 and all(s == ('snap', None) for s in seq[1:first_b])
          and seq[first_b + 1:] and all(s == ('snap', None) for s in seq[first_b + 1:]), seq)


scenario('recipes', recipes)
scenario('lock-in settings', lockin_settings)
scenario('queue applies lock-in settings', queue_applies_lockin)


# ---- 5. Phase arrows ----
def phase_arrows():
    setup('phase')
    m.lockin1 = Lockin(phase=10.0)
    m.refresh_lockin_settings('lockin1')
    m.update_lockin_controls()
    box = ui.phase1
    calls.clear()
    box.stepUp()
    app.processEvents()
    sent = [arg for _, dev, meth, arg in calls if meth == 'set_phase']
    order = [meth for _, dev, meth, arg in calls if meth in ('set_phase', 'get_phase')]
    check('an arrow step sends phase +1 deg at once and reads it back', box.isEnabled() and sent == [11.0]
          and abs(box.value() - 11.0) < 1e-9 and order == ['set_phase', 'get_phase'], (box.isEnabled(), sent, box.value(), order))
    calls.clear()
    box.setFocus(Qt.MouseFocusReason)
    box.selectAll()
    QTest.keyClicks(box, '20')
    app.processEvents()
    typed = [arg for _, dev, meth, arg in calls if meth == 'set_phase']
    QTest.keyClick(box, Qt.Key_Return)
    app.processEvents()
    after = [arg for _, dev, meth, arg in calls if meth == 'set_phase']
    check('typing sends nothing; Enter sends the typed phase', typed == [] and after == [20.0], (typed, after))


scenario('phase arrows', phase_arrows)


# ---- 6. The PIStage v2.9 review fixes ----
def stale_timer():
    setup('stale')
    a, b = export('st_a.json'), export('st_b.json')
    queue([a, b])
    ui.runButton.click()
    between = pump(lambda: m._scan_queue_number == 1 and not m._scanning and len(m._scan_queue) == 1, 30)
    m.stopscan()  # Stop between the scans: the timer of scan 2 is still pending
    queue([a])  # another queue at once
    pump(lambda: m._scanning, 2.5)
    check('a queue stopped between scans and replaced at once: the new one still waits for Run (the old timer does not start it)',
          between and m.queue_waiting() and not m._scanning and len(h5_files()) == 1,
          (between, m.queue_waiting(), m._scanning, len(h5_files())))
    ui.deleteQueue.click()


CALI_CSV = 'Point_Idx,Stage1,Stage2,Stage3,Power,Stable\n0,0,0,0,1.0,1\n1,0,22.5,0,1.0,1\n'


def run_rechecks():
    setup('recheck')
    a = export('rc_a.json')
    m.stage2 = Stage1()
    b = export('rc_b.json', activeStage2=True)  # only the second file needs Stage2
    queue([a, b])
    m.stage2 = None  # disconnected while the queue waits
    ui.runButton.click()
    app.processEvents()
    first = (any('rc_b.json' in w and 'Stage2' in w and 'still waits' in w for w in warnings) and m.queue_waiting()
             and not m._scanning and not calls)
    detail = (list(warnings), calls[:2])
    ui.deleteQueue.click()
    cali = CFG / 'cali_rc.csv'
    cali.write_text(CALI_CSV, encoding='utf-8')
    queue([export('rc_c.json', pol_cali_mode=True, cali_file_path=str(cali))])  # queued with its calibration file present
    cali.unlink()  # then removed while the queue waits
    warnings.clear()
    ui.runButton.click()
    app.processEvents()
    check('Run checks the instruments of every waiting file again (Stage2, needed by file 2 only) and validates the files '
          'again (a calibration file gone): a warning each time, it keeps waiting, nothing moves',
          first and any('Calibration file not found' in w and 'still waits' in w for w in warnings) and m.queue_waiting()
          and not calls, (first, detail, warnings, m.queue_waiting(), calls[:2]))
    ui.deleteQueue.click()


def block_before_dialog():
    setup('readback')
    path = export('rb.json', lockin_settings={'lockin1': {'phase_deg': 5.0}})
    queue([path])
    m.lockin1 = Lockin(fail='get_phase')
    m.flipmount.pos = 1  # the beam passes, as after the alignment
    real = QMessageBox.warning, QMessageBox.information
    QMessageBox.warning = staticmethod(lambda *args, **kwargs: (warnings.append(args[2]), log('dialog', 'warning', args[2])))
    QMessageBox.information = staticmethod(lambda *args, **kwargs: (infos.append(args[2]), log('dialog', 'information', args[2])))
    try:
        ui.runButton.click()
        pump(idle, 10)
    finally:
        QMessageBox.warning, QMessageBox.information = real
    events = [(dev, arg) for _, dev, meth, arg in calls if dev in ('dialog', 'flipmount')]
    first_dialog = next((i for i, (dev, _) in enumerate(events) if dev == 'dialog'), -1)
    check('a lock-in readback failure at the first queued scan: no readback dialog, the beam is blocked before the one '
          'warning that names it',
          ('flipmount', 2) in events[:max(first_dialog, 0)] and m.flipmount.pos == 2 and len(warnings) == 1
          and 'could not start' in warnings[0] and 'readback failed' in warnings[0] and not infos, (events, warnings, infos))


def disconnected_named():
    setup('discon')
    m.lockin2 = Lockin(name='lockin2')
    path = export('dn.json', activeLockin2=True, lockin_settings={'lockin1': {'time_constant': TCS[9]},
                                                                  'lockin2': {'time_constant': TCS[9]}})
    m.lockin1, m.lockin2 = None, Lockin(name='lockin2', fail='set_time_constant')
    QFileDialog.getOpenFileName = staticmethod(lambda *args, **kwargs: (str(path), 'JSON (*.json)'))
    warnings.clear()
    failed = m.import_scan_config() is False
    check('Imp. Conf.: Lock-in 1 disconnected and Lock-in 2 failing: one warning names both',
          failed and len(warnings) == 1 and 'Lock-in 2 did not take' in warnings[0] and 'Lock-in 1 not connected' in warnings[0],
          (failed, warnings))


def partial_write():
    setup('partial')
    m.lockin1 = Lockin(sens=20, tc=10, fail='set_time_constant')
    m.refresh_lockin_settings('lockin1')
    path = export('pw.json', lockin_settings={'lockin1': {'sensitivity': SENS[23], 'time_constant': TCS[8]}})
    QFileDialog.getOpenFileName = staticmethod(lambda *args, **kwargs: (str(path), 'JSON (*.json)'))
    warnings.clear()
    failed = m.import_scan_config() is False
    check('a failed lock-in command: the lock-in is read back all the same (Sensitivity shows what it took), the import reports it',
          failed and ui.sensitivity1.currentText() == SENS[23] and ui.timeConst1.currentText() == TCS[10]
          and any('command failed' in w and 'scan parameters were applied' in w for w in warnings),
          (failed, ui.sensitivity1.currentText(), ui.timeConst1.currentText(), warnings))


def phase_compare():
    setup('phasecmp')
    path = CFG / 'pc.json'
    QFileDialog.getOpenFileName = staticmethod(lambda *args, **kwargs: (str(path), 'JSON (*.json)'))
    base = json.loads(export('pc0.json').read_text(encoding='utf-8'))
    out = []
    for label, phase, lockin in (('0.01 deg off', 12.34, Lockin(phase_error=0.01)), ('3 decimals', 12.345, Lockin()),
                                 ('200 deg, read back as -160', 200.0, Lockin())):
        m.lockin1 = lockin
        path.write_text(json.dumps({**base, 'lockin_settings': {'lockin1': {'phase_deg': phase}}}), encoding='utf-8')
        calls.clear(); warnings.clear()
        ok = m.import_scan_config()
        out.append((label, ok, [arg for _, dev, meth, arg in calls if meth == 'set_phase'], lockin.phase, warnings[:1]))
    (_, ok1, _, _, w1), (_, ok2, sent2, _, w2), (_, ok3, _, ph3, w3) = out
    check('phase: a readback 0.01 deg off is an error; a recipe phase with 3 decimals is refused (nothing sent); '
          '200 deg is taken (the lock-in shows -160)',
          ok1 is False and w1 and 'phase' in w1[0] and ok2 is False and not sent2 and ok3 is True and abs(ph3 + 160) < 1e-9
          and not w3, out)


def pass_channel_note():
    setup('passnote')
    path = export('pn.json', fmPassCh=ui.fmPassCh.itemText(1), lockin_settings={'lockin1': {'time_constant': TCS[9]}})
    ui.fmPassCh.setCurrentIndex(0)
    m.lockin1 = Lockin(ignore_sets=True)
    QFileDialog.getOpenFileName = staticmethod(lambda *args, **kwargs: (str(path), 'JSON (*.json)'))
    infos.clear(); warnings.clear()
    failed = m.import_scan_config() is False
    check('lock-in settings that fail come after the Pass channel note (the channel changed, the note is shown)',
          failed and ui.fmPassCh.currentIndex() == 1 and any('Pass channel' in i for i in infos) and any('did not take' in w for w in warnings),
          (failed, ui.fmPassCh.currentIndex(), infos, warnings))
    ui.fmPassCh.setCurrentIndex(0)


scenario('stale timer', stale_timer)
scenario('Run rechecks', run_rechecks)
scenario('block before dialog', block_before_dialog)
scenario('disconnected lock-in named', disconnected_named)
scenario('partial write', partial_write)
scenario('phase compare', phase_compare)
scenario('Pass channel note', pass_channel_note)


# ---- 7. Beam safety (PIStage v3.0) ----
def never_ran_block():
    setup('neverran')
    path = export('nr.json', keep_lockin=False, fmPassCh=ui.fmPassCh.itemText(1))  # the files pass on CH2: Block = position 1
    queue([path])
    ui.fmPassCh.setCurrentIndex(0)  # the window on CH1, whose Block (position 2) is the files' Pass
    m.flipmount.pos = 2  # the beam passes, as after the alignment
    calls.clear()
    m.apply_scan_config = fail_apply  # the first file fails to apply, before it set anything
    ui.runButton.click()
    pump(idle, 5)
    stop = [line for line in scanlog().splitlines() if 'Queue stopped' in line]
    first_fm = next((meth for _, dev, meth, arg in calls if dev == 'flipmount'), None)
    check("first queued scan cannot start, window on CH1: the beam is blocked at the files' Block (position 1); the window "
          "then has the files' Pass channel and shows the beam blocked (no mount read before the Block); the warning and "
          "the stop line say so",
          fm_moves() == [1] and m.flipmount.pos == 1 and stop and 'the beam was blocked' in stop[-1]
          and 'Pass channel was set to' in stop[-1] and ui.fmPassCh.currentIndex() == 1 and m._status_beam == 'BLOCKED'
          and first_fm == 'move_to' and any('could not start' in w and 'Pass channel was set to' in w and 'beam was blocked' in w
                                            for w in warnings),
          (fm_moves(), m.flipmount.pos, stop[-1:], ui.fmPassCh.currentIndex(), m._status_beam, first_fm, warnings))
    m.__dict__.pop('apply_scan_config', None)
    setup('neverran2')
    path = export('nr2.json', keep_lockin=False)  # AutoBlock on in the files
    queue([path])
    ui.AutoBlock.setChecked(False)  # but off in the window
    m.flipmount.pos = 1  # passing
    calls.clear()
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    check('first queued scan cannot start, AutoBlock off in the window but on in the files: the beam is blocked',
          fm_moves() == [2] and m.flipmount.pos == 2, (fm_moves(), m.flipmount.pos))


def plan_before_pass():
    setup('plan', soak=2)
    m.stage1 = Stage1(limits=(500.0, 600.0))  # the planned positions (from 5 mm) are outside the travel
    t0 = time.monotonic()
    ui.runButton.click()
    pump(idle, 15)
    dt = time.monotonic() - t0
    block = last_block()
    check(f'a plan outside the travel is rejected before the Pass: no move to Pass, no soak, no data file ({dt:.2f} s); '
          'the beam stays blocked; "Scan error" ends the block and the mail',
          fm_moves() == [2] and 'Beam PASS' not in block and 'Beam soak' not in block and not h5_files() and dt < 1.5
          and m.flipmount.pos == 2 and 'Scan error' in block and 'do not fit the stage travel' in block
          and mails and mails[0].startswith('Scan error'),
          (fm_moves(), [p.name for p in h5_files()], round(dt, 2), mails, block[-700:]))


def plan_before_temperature():
    setup('planT', soak=2)
    temperature_setup()
    m.stage1 = Stage1(limits=(500.0, 600.0))
    ui.runButton.click()
    pump(idle, 15)
    block = last_block()
    setpoints = [arg for _, dev, meth, arg in calls if dev == 'itc']
    check('Imaging: a temperature scan whose plan is outside the travel is rejected after the Block before the change '
          'and before the ramp: no setpoint, no Pass, no soak, no data file; the Block, then the end Block',
          not setpoints and fm_moves() == [2, 2] and 'Beam PASS' not in block and 'Beam soak' not in block and not h5_files()
          and 0 <= block.find('Beam BLOCK') < block.find('Scan error') and 'do not fit the stage travel' in block,
          (setpoints, fm_moves(), [p.name for p in h5_files()], block[-600:]))


def image_setup(name, reject_after=None, slow=0.05):
    """A 2D_IMG scan over two temperature points: X (Rotary1) 5.0, 4.5 and Y (Rotary2) 45, 22.5 (descending), Stage1
    3 points; a slow plan (slow s per checked target); the plan's step reads and travel checks are logged."""
    setup(name, points=3)
    temperature_setup(points=(300.0, 301.0))
    ui.scanMode.setCurrentText('2D_IMG')
    ui.activeRot1.setChecked(True)
    ui.activeRot2.setChecked(True)  # Independent (setup): an X x Y grid
    ui.iRot1.setValue(5.0); ui.rotary1Step.setValue(-0.5); ui.rotary1StepNO.setValue(2)
    ui.iRot2.setValue(45.0); ui.rotary2Step.setValue(-22.5); ui.rotary2StepNO.setValue(2)
    m.rotary1 = Axis('rotary1', 0.0, 50.0, slow=slow)
    m.rotary2 = Axis('rotary2', 0.0, 360.0, slow=slow, reject_after=reject_after)
    m.lockin1 = Lockin(by_position=True)
    real_steps = type(m).get_step_array.__get__(m)
    m.get_step_array = lambda stage_name: (log('plan', 'get_step_array', stage_name), real_steps(stage_name))[1]
    READINGS.clear()


def history():
    """The scan's events in order, consecutive repeats once: B / P = flip mount moved to block / pass, plan = a step
    read or travel check of the plan, T = temperature setpoint, R = lock-in read."""
    out = []
    for _, dev, meth, arg in calls:
        token = ({2: 'B', 1: 'P'}.get(arg) if (dev, meth) == ('flipmount', 'move_to') else 'plan' if dev == 'plan'
                 else 'T' if dev == 'itc' else 'R' if meth == 'snap' else None)
        if token and (not out or out[-1] != token):
            out.append(token)
    return out


def by_temperature(files, kelvin):
    return next((p for p in files if p.name.endswith(f'_{kelvin}K.h5')), None)


def stored_image_ok(d, kelvin, order, stage):
    """One temperature point's data file: each X / Y reading at its grid and Stage1 index, for that temperature, and the
    scan parameters (signed step arrays)."""
    return (d['lockin1_X'].shape == (3, 1, 1, 1, 4, 1)
            and all(abs(float(d['lockin1_X'][k, 0, 0, 0, p, 0]) - position_reading(x, y, s, kelvin)) < 1e-3
                    and abs(float(d['lockin1_Y'][k, 0, 0, 0, p, 0]) + position_reading(x, y, s, kelvin)) < 1e-3
                    for p, (x, y) in enumerate(order) for k, s in enumerate(stage))
            and float(d['iPos1']) == 5.0 and d['stage1_array'].shape == (2, 3) and np.allclose(d['stage1_array'][:, 0], [0.001, 3])
            and float(d['iRot1']) == 5.0 and float(d['iRot2']) == 45.0 and np.array_equal(d['rep_array'], [1, 1, 1, 1])
            and int(d['beam_blocked']) == 0
            and np.allclose(d['rotary1_array'], [[-0.5], [2]]) and np.allclose(d['rotary2_array'], [[-22.5], [2]]))


IMAGE_KEYS = ('iPos1', 'stage1_array', 'iRot1', 'rotary1_array', 'iRot2', 'rotary2_array', 'rep_array', 'beam_blocked',
              'lockin1_X', 'lockin1_Y')
IMAGE_ORDER = [(x, y) for x in (5.0, 4.5) for y in (45.0, 22.5)]  # Imaging's grid order: X slow, Y fast; Stage1 inside
IMAGE_STAGE = [5.0, 5.001, 5.002]


def image_two_temperatures():
    image_setup('imgT')
    ui.runButton.click()
    done = pump(idle, 60)
    files = h5_files()
    data = {}
    for kelvin in ('300.0', '301.0'):
        path = by_temperature(files, kelvin)
        if path is not None:
            with h5py.File(path, 'r') as f:
                data[kelvin] = {k: np.array(f[k][()]) for k in IMAGE_KEYS}
    plan_fm = m.rotary1.plan_fm + m.rotary2.plan_fm
    order, stage = IMAGE_ORDER, IMAGE_STAGE
    expected_reads = [(x, y, s) for x, y in order for s in stage]
    reads_ok = all([(r[1], r[2], round(r[3], 3)) for r in READINGS if r[0] == kelvin] == expected_reads
                   for kelvin in (300.0, 301.0))
    stored_ok = len(files) == 2 and len(data) == 2 and all(stored_image_ok(d, float(kelvin), order, stage)
                                                          for kelvin, d in data.items())
    setpoints = [arg for _, dev, meth, arg in calls if dev == 'itc']
    check('a two-temperature 2D_IMG scan with descending X and Y: at each point Block -> plan -> setpoint -> Pass -> reads '
          '(the plan built with the beam blocked, not left passing from the previous point), end Block; setpoints 300, '
          '301 K; flip mount 2, 1, 2, 1, 2',
          done and history() == ['B', 'plan', 'T', 'P', 'R', 'B', 'plan', 'T', 'P', 'R', 'B'] and len(plan_fm) == 16
          and set(plan_fm) == {2} and setpoints == [300.0, 301.0] and fm_moves() == [2, 1, 2, 1, 2],
          (done, history(), plan_fm, setpoints, fm_moves()))
    check('... each temperature reads the grid in Imaging\'s order (X 5.0, 4.5 slow; Y 45, 22.5 fast; 3 Stage1 points '
          'each), and exactly two data files hold each reading of their own temperature at its grid and Stage1 index, '
          'with the scan parameters (signed step arrays)',
          reads_ok and stored_ok, (READINGS[:4], len(READINGS), sorted(data),
                                   {k: d['lockin1_X'][:, 0, 0, 0, :, 0].tolist() for k, d in data.items()}))


def image_reject_second_temperature():
    image_setup('imgT2', reject_after=4)  # Rotary2's 4 targets pass at 300 K; at 301 K the plan is refused
    ui.runButton.click()
    done = pump(idle, 60)
    files = h5_files()
    block = last_block()
    setpoints = [arg for _, dev, meth, arg in calls if dev == 'itc']
    first = by_temperature(files, '300.0')
    kept = False
    if first is not None:
        with h5py.File(first, 'r') as f:
            kept = stored_image_ok({k: np.array(f[k][()]) for k in IMAGE_KEYS}, 300.0, IMAGE_ORDER, IMAGE_STAGE)
    i_err = block.find('Scan error')
    blocks = block[:i_err].count('Beam BLOCK (flip mount position 2)') if i_err >= 0 else 0
    check('a plan refused at the second temperature (Rotary2 outside its travel): the first file is kept with all its '
          'readings; the Block before the change, then no setpoint, no Pass, no second file; three confirmed Blocks before '
          '"Scan error"',
          done and setpoints == [300.0] and history() == ['B', 'plan', 'T', 'P', 'R', 'B', 'plan', 'B']
          and fm_moves() == [2, 1, 2, 2] and len(files) == 1 and kept and blocks == 3
          and 'Rotary2: 4 of 4 planned positions are outside its travel' in block
          and len(m.rotary1.plan_fm) == 8 and len(m.rotary2.plan_fm) == 8,
          (done, setpoints, history(), fm_moves(), [p.name for p in files], kept, blocks,
           len(m.rotary1.plan_fm), len(m.rotary2.plan_fm), block[-400:]))


def image_stop_during_plan():
    image_setup('imgTstop', slow=0.3)  # the plan takes 8 x 0.3 s per point
    ui.runButton.click()
    planning = pump(lambda: len(m.rotary1.plan_fm) >= 2, 10)
    ui.stopButton.click()
    ended = pump(idle, 30)
    setpoints = [arg for _, dev, meth, arg in calls if dev == 'itc']
    check('Stop during a slow plan (before the first ramp): no setpoint, no Pass, no data file; the Block before the '
          'change, the plan, then the end Block; "Scan stopped by user"',
          planning and ended and not setpoints and history() == ['B', 'plan', 'B'] and fm_moves() == [2, 2]
          and not h5_files() and 'Scan stopped by user' in last_block(),
          (planning, ended, setpoints, history(), fm_moves(), [p.name for p in h5_files()]))


def plan_error_after_block():
    setup('planmail')
    m.stage1 = Stage1(limits=(500.0, 600.0))
    m.flipmount = FlipMount(pos=1, slow={2: 0.4}, stuck={2})  # passing; the end Block takes 0.4 s and fails
    ui.runButton.click()
    pump(idle, 15)
    block = last_block()
    i_fail, i_err = block.find('Beam BLOCK FAILED'), block.find('Scan error')
    check('a rejected plan is reported after the end Block: the failed Block is in the ScanLog before "Scan error", '
          'and the mail result says the beam was NOT blocked',
          0 <= i_fail < i_err and len(mails) == 1 and 'beam NOT blocked' in mails[0], (i_fail, i_err, mails, block[-700:]))


scenario('queue never ran', never_ran_block)
scenario('plan before pass', plan_before_pass)
scenario('plan before temperature', plan_before_temperature)
scenario('image, two temperatures', image_two_temperatures)
scenario('image, plan refused at the second temperature', image_reject_second_temperature)
scenario('image, Stop during the plan', image_stop_during_plan)
scenario('plan error after block', plan_error_after_block)


def stop_during_pass():
    out = []
    for name, temperature in (('passstop', False), ('passstopT', True)):
        setup(name)
        if temperature:
            temperature_setup()
        m.flipmount = FlipMount(pos=2, slow={1: 0.6})  # the mount takes 0.6 s to open
        ui.runButton.click()
        moving = pump(lambda: 1 in fm_moves(), 10)
        ui.stopButton.click()
        pump(idle, 10)
        block = last_block()
        stage_moves = [c for c in calls if c[1] == 'stage1']
        out.append((name, moving and not h5_files() and not stage_moves and m.flipmount.pos == 2 and fm_moves()[-2:] == [1, 2]
                    and 'Scan stopped by user' in block, moving, [p.name for p in h5_files()], len(stage_moves), fm_moves()))
        m.mercuryiTC = None
    check('Stop pressed while the mount opens, at both Pass points (no temperature points; after the stabilization): no '
          'data file, no stage move, the beam blocked again, "Scan stopped by user"', all(o[1] for o in out), out)


def slow_stop_line(text, real=None):
    if 'Queue stopped' in text:
        time.sleep(1.0)  # a slow disk: the queue's stop line takes 1 s to write
    real(text)


def stop_during_pass_queued():
    out = []
    for name, stop in (('passstopq', lambda: ui.stopButton.click()), ('passexitq', lambda: m.exitApp())):
        setup(name)
        m.flipmount = FlipMount(pos=2, slow={1: 0.4})  # the mount takes 0.4 s to open
        queue([export(f'{name}.json', keep_lockin=False)])
        real_append = m.append_scan_log
        m.append_scan_log = lambda text, real=real_append: slow_stop_line(text, real)  # also the worker's lines (runScan connects it)
        closed = []
        m.closeInstruments = lambda only_active=True: closed.append(only_active)
        real_quit = QApplication.quit
        QApplication.quit = staticmethod(lambda: None)
        try:
            ui.runButton.click()
            moving = pump(lambda: 1 in fm_moves(), 5)
            stop()
            pump(idle, 10)
        finally:
            QApplication.quit = real_quit
            m.__dict__.pop('append_scan_log', None)
            m.__dict__.pop('closeInstruments', None)
            if name == 'passexitq':  # Exit ran with the quit replaced: the window goes on (also on versions without _exit_state)
                m._exit_state = ''
                ui.setEnabled(True)
        out.append((name, moving and not h5_files() and not [c for c in calls if c[1] == 'stage1'] and m.flipmount.pos == 2,
                    moving, [p.name for p in h5_files()], len([c for c in calls if c[1] == 'stage1']), fm_moves()))
    check('queued scan, Stop or Exit while the mount opens and its queue stop line slow to write (1 s): no data file, no '
          'stage move, the beam blocked again', all(o[1] for o in out), out)


scenario('stop during pass', stop_during_pass)
scenario('stop during pass, queued', stop_during_pass_queued)


def stop_line_without_scan():
    setup('nolog')
    m._scan_log_path = None  # as in a session that has not run a scan yet
    queue([export('nl.json', keep_lockin=False)])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    files = sorted((TMP / 'nolog').glob('ScanLog_*.txt'))
    text = files[0].read_text(encoding='utf-8') if files else ''
    first = len(files) == 1 and 'Queue stopped at scan 1/1' in text and 'Queue stopped at scan 1/1' in ui.scanLogText.toPlainText()
    m.__dict__.pop('apply_scan_config', None)
    SCEN[0] = 'nolog_other'
    m.setup_data_folder()  # another save folder before the next queue
    queue([export('nl2.json', keep_lockin=False)])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    other = sorted((TMP / 'nolog_other').glob('ScanLog_*.txt'))
    text2 = other[0].read_text(encoding='utf-8') if other else ''
    check("a queue stopped before any scan of the session writes its stop line to the day's ScanLog file; after the save "
          "folder changed, to the new folder's file, not the first one",
          first and len(other) == 1 and 'Queue stopped at scan 1/1' in text2
          and files[0].read_text(encoding='utf-8').count('Queue stopped') == 1,
          ([p.name for p in files], text[-200:], [p.name for p in other], text2[-200:]))


scenario('stop line without scan', stop_line_without_scan)


def stale_timer_cancelled():
    setup('timer')
    a1, a2, b1, b2 = (export(f't_{n}.json', keep_lockin=False) for n in ('a1', 'a2', 'b1', 'b2'))
    ends, real_end = [], m.on_scan_thread_finished  # connected per scan in runScan, so this wrapper is used
    m.on_scan_thread_finished = lambda: (ends.append(time.monotonic()), real_end())[1]
    queue([a1, a2])
    ui.runButton.click()
    between = pump(lambda: m._scan_queue_number == 1 and not m._scanning and len(m._scan_queue) == 1, 30)
    m.stopscan()  # Stop between the scans: the 1.1 s timer of scan 2 is pending
    starts, real_run = [], m.runScan
    m.runScan = lambda: (starts.append(time.monotonic()), real_run())[1]
    queue([b1, b2])  # a new queue at once, started with Run
    ui.runButton.click()
    pump(lambda: len(starts) >= 2 and idle(), 30)
    due = ends[0] + 1.1 if ends else 0  # when the stopped queue's timer was due
    valid = len(ends) >= 2 and ends[1] < due  # the new queue's first scan ended before that
    gap = starts[1] - ends[1] if len(starts) >= 2 and len(ends) >= 2 else -1
    check(f"a queue stopped between scans and replaced at once (its first scan ended {due - ends[1] if valid else 0:.2f} s "
          f"before the old timer was due): its second scan starts {gap:.2f} s after its first one ended (>= 1.0 s)",
          between and valid and len(starts) == 2 and gap >= 1.0, (between, valid, len(starts), round(gap, 3)))


def retry_after_delete():
    setup('retry')
    a, b = export('rt_a.json', keep_lockin=False), export('rt_b.json', keep_lockin=False)
    queue([a])
    real_modal = QApplication.activeModalWidget
    QApplication.activeModalWidget = staticmethod(lambda: ui)  # a dialog is open when Run starts the queue: retried
    try:
        ui.runButton.click()
        ui.deleteQueue.click()  # the queue is deleted
        queue([b])  # and another one queued at once
    finally:
        QApplication.activeModalWidget = real_modal
    started = pump(lambda: m._scanning, 1.0)
    first = (not started and m.queue_waiting() and not h5_files(), started, m.queue_waiting(), [p.name for p in h5_files()])
    ui.deleteQueue.click()
    setup('retry2')
    cali = CFG / 'cali_rt.csv'
    cali.write_text(CALI_CSV, encoding='utf-8')
    queue([export('rt_c.json', keep_lockin=False, pol_cali_mode=True, cali_file_path=str(cali))])
    QApplication.activeModalWidget = staticmethod(lambda: ui)
    try:
        ui.runButton.click()  # retried: a dialog is open
    finally:
        QApplication.activeModalWidget = real_modal
    cali.unlink()  # the calibration file goes
    ui.runButton.click()  # a second Run finds it gone: warning, the queue keeps waiting
    started = pump(lambda: m._scanning or not m.queue_waiting(), 1.0)
    check("Run's start retried while a dialog is open does not survive: not after Del. Queue and a new queue (it waits for "
          "Run), not after a second Run found a calibration file gone (the queue keeps waiting)",
          first[0] and not started and m.queue_waiting()
          and any('Calibration file not found' in w and 'still waits' in w for w in warnings),
          (first, started, m.queue_waiting(), warnings))
    ui.deleteQueue.click()


scenario('stale timer cancelled', stale_timer_cancelled)
scenario('retry after delete', retry_after_delete)


# ---- the window's X goes through Exit (last: the program quits at its end) ----
def close_asks_exit():
    setup('close', stage_delay=0.05, points=60)
    closed, quit_signal = [], []
    # what Exit's closeInstruments() finds: the scan worker must have ended and the beam be blocked by then
    m.closeInstruments = lambda only_active=True: closed.append((only_active, m.scan_Thread.isRunning(), m.flipmount.pos))
    app.aboutToQuit.connect(lambda: quit_signal.append(ui.isVisible()))
    ui.runButton.click()
    running = pump(lambda: m._scanning and any(c[1] == 'stage1' for c in calls), 5)
    ANSWER[0] = QMessageBox.No
    ui.close()
    ui.close()  # two clicks before the question comes
    pump(lambda: questions, 2)
    pump(lambda: False, 0.3)
    check('X (twice) during a scan: the window stays, one Exit question; No: the scan goes on',
          running and ui.isVisible() and len(questions) == 1 and 'Exit the program' in questions[0]
          and m.scan_Thread.isRunning() and getattr(m, '_exit_state', None) == '',
          (running, ui.isVisible(), questions, getattr(m, '_exit_state', None)))
    ANSWER[0] = QMessageBox.Yes
    questions.clear()
    real_wait = m.stop_workers_for_exit
    flag_at_wait = []

    def x_then_cancel():  # X while Exit waits for the scan; then the wait is cancelled (No at its 30 s question)
        flag_at_wait.append(bool(getattr(m.scan_Thread, 'stop_flag', False)))
        ui.close()
        for _ in range(5):
            app.processEvents()
        return False

    m.stop_workers_for_exit = x_then_cancel
    ui.exitApp.click()
    pump(lambda: False, 0.3)
    m.stop_workers_for_exit = real_wait
    stopped = pump(idle, 10)
    check('Exit button, Yes, X while Exit waits for the scan: no second question; the exit cancelled at the wait: the '
          'window stays and is usable again, the scan still stops (its stop flag set before the wait, "Scan stopped by user")',
          len(questions) == 1 and ui.isVisible() and ui.isEnabled() and stopped and flag_at_wait == [True]
          and 'Scan stopped by user' in last_block() and getattr(m, '_exit_state', None) == '',
          (questions, ui.isVisible(), ui.isEnabled(), stopped, flag_at_wait, last_block()[-200:], getattr(m, '_exit_state', None)))
    questions.clear()
    moves_before = len([c for c in calls if c[1] == 'stage1'])
    ui.runButton.click()  # a scan again for the exit below, closed once the beam passes and Stage1 moves
    passing = pump(lambda: m._scanning and m.flipmount.pos == 1
                   and len([c for c in calls if c[1] == 'stage1']) > moves_before + 2, 5)
    again = []

    def wait_with_second_x():  # X pressed again while Exit waits for the scan to stop
        if not again:
            again.append(1)
            ui.close()
            for _ in range(5):
                app.processEvents()
        return real_wait()

    m.stop_workers_for_exit = wait_with_second_x
    QTimer.singleShot(0, ui.close)
    QTimer.singleShot(20000, lambda: app.exit(2))  # safety: ends the event loop if the quit never comes
    code = app.exec()  # the real event loop and the real app.quit() of Exit
    check('X during a measurement with the beam passing, Yes, in a real event loop: the instruments close only after the scan '
          'has ended with the beam blocked, a second X while Exit waits is ignored (one question), aboutToQuit comes and '
          'the event loop ends',
          passing and code == 0 and closed == [(False, False, 2)] and again and len(questions) == 1 and quit_signal,
          (passing, code, closed, again, questions, quit_signal))
    # app.quit() sends a close event only to windows on screen (Qt 6.11; none to this one, shown off screen): send it
    ui.close()
    check('the close that app.quit() sends to the window passes: the window closes, no other question',
          not ui.isVisible() and len(questions) == 1, (ui.isVisible(), questions))


scenario('close asks exit', close_asks_exit)
check('no unexpected dialog was opened (critical message, other dialog)', not unexpected, unexpected)

m.stop_console_mirror()
shutil.rmtree(TMP, ignore_errors=True)
shutil.rmtree(MAIL_DIR, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
os._exit(0 if all(results) else 1)
