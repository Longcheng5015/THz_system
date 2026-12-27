"""MO v3.7: the changes of THz Emission PIStage v2.9 and v3.0 in the MO system, with the real scan worker and fake MO
instruments that record every call (a Thorlabs Stage1, the Newport PM500 Stage2 in um, a lock-in with SR830 settings
and the Stage2 peak search's read, the flip mount, a Mercury iTC).

1. Static: version strings; every self.ui name exists; Del. Queue in the Scan Queue box; 'Soak after pass (s)' in PM
   config (0 .. 3600 s, default 0); the PM config / Notify tabs inside a 'Settings' group box; the phase boxes have
   arrows of 1 deg; the left half of the Scan tab is not wider than in v3.6 and the Lock-in row texts fit (native
   platform, real fonts).
2. Queue Conf. waits for Run (nothing moves); a second Queue Conf. is refused; Del. Queue deletes it; Run starts it and
   it runs to its end; Del. Queue clears an ended queue and is disabled during a queued scan; Stop with a queue
   waiting only deletes it.
3. Soak after pass: Pass -> soak -> data file and first read (at least N s later); 0 s waits nothing; no soak for Ref.
   Block; Stop during the soak; the ScanLog header; steps of 5 s. MO: at a temperature point in 1D_THz the soak comes
   before the Stage2 peak search, and Stop during it leaves no search read and no data file.
4. Recipes: the soak written only when not 0; a recipe as v3.6 saves it loads with 0 s; MO v3.6's own validator
   accepts a v3.7 recipe with soak 0 and a lock-in block and refuses soak 30. Lock-in settings exported, imported
   (sent to the active connected lock-in and read back; wait boxes keep the recipe's values), skipped when inactive,
   warned when disconnected, refused when invalid, an error when the readback differs; each queued file's settings
   at the start of its scan.
5. Phase arrows: a step sends the phase at once and reads it back; typing sends nothing until Enter.
6. PIStage v2.9 review fixes: a stopped queue's timer does not start a new queue; Run checks the instruments and the
   calibration file of every waiting file again; a lock-in failure at the first queued scan blocks the beam before
   its one warning; a disconnected lock-in is named when another fails; a failed command still reads back; the phase
   is compared at 0.01 deg; the Pass channel note comes before a lock-in failure.
7. PIStage v3.0 beam-safety fixes: a queue that never ran blocks with its files' AutoBlock and Pass channel; a plan
   outside the travel is rejected before the Pass and the soak (MO: also at a temperature point, before the Pass and
   the Stage2 peak search); the plan error is reported after the end Block; Stop or Exit while the mount opens (also
   with a slow queue stop line) ends the scan before the data file and any stage move; a queue that stops before any
   scan of the session writes its line to the day's ScanLog (also after a folder change); the queue timer (a stopped
   queue's timer, Run's pending start after Del. Queue or a failed second Run); the window's X goes through Exit (last).
8. MO: the plan is made before the Pass with the iPos2 from before the Stage2 peak search; after the search Stage2
   starts at the peak (its moves, the iPos2 box and the data file's iPos2).

    python OPTP_System/tests/test_mo_v37.py [path to the GUI .py, default MO v3.7]

No hardware, no mail (SYS_COM_MAIL_DIR points at an empty temporary folder). Native platform with the window off
screen. QSettings and data go to a temporary folder that is removed at the end.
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

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
os.environ['SYS_COM_MAIL_DIR'] = tempfile.mkdtemp(prefix='mo_v37_nomail_')  # no account file is ever read
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'MO_System/MO_system_iTC_v3.7.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'mo_v37_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

import h5py
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QFileDialog, QGroupBox, QMessageBox

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='mo_v37_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)
SCEN = ['init']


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
warnings, questions, infos, ANSWER = [], [], [], [QMessageBox.Yes]
QMessageBox.warning = staticmethod(lambda *args, **kwargs: warnings.append(args[2]))
QMessageBox.question = staticmethod(lambda *args, **kwargs: (questions.append(args[2]), ANSWER[0])[1])
QMessageBox.information = staticmethod(lambda *args, **kwargs: infos.append(args[2]))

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
    """Like thorlabs_LinearStage (MO's Stage1, the pump delay): move_to() returns nothing, position() reads back."""
    def __init__(self, limits=(0.0, 220.0)):
        self.pos, self.limits = 50.0, limits

    def move_to(self, target):
        log('stage1', 'move_to', target)
        self.pos = target

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.limits


class PM500:
    """Like newport_PM500 (MO's Stage2, the THz delay line): um; go_and_wait_abs() returns when the move is done;
    no travel_limits(). Every axis used is recorded (MO drives axis 'X')."""
    def __init__(self, delay=0.0):
        self.pos_um, self.delay, self.axes = 0.0, delay, set()

    def go_and_wait_abs(self, axis, pos_um, timeout=10.0):
        self.axes.add(axis)
        log('stage2', 'move_to', round(pos_um / 1000, 6))
        time.sleep(self.delay)
        self.pos_um = pos_um

    def read_pos(self, axis):
        self.axes.add(axis)
        return self.pos_um


PEAK_MM = 9.949  # the THz peak the fake lock-in shows on Stage2 (from iPos2 10 mm: the 50th of the 201 search positions)


def stage2_mm():
    return round(m.stage2.pos_um / 1000, 6) if isinstance(m.stage2, PM500) else None


class Lockin:
    """SR830-like: settings by index, phase in degrees (shown within +-180); ignore_sets: commands are taken but not
    applied; fail: the name of a method that raises; phase_error: added to a phase that is set. get_x: the Stage2 peak
    search's read: 1 with Stage2 at PEAK_MM, else 0. snap() takes the parameters the driver takes and records where
    Stage2 stands."""
    def __init__(self, name='lockin1', sens=23, tc=8, phase=0.0, ignore_sets=False, fail=None, phase_error=0.0):
        self.name, self.sens, self.tc, self.phase, self.ignore = name, sens, tc, phase, ignore_sets
        self.fail, self.phase_error = fail, phase_error

    def snap(self, *params):
        if not 2 <= len(params) <= 6 or any(p not in range(1, 12) for p in params):  # as stanford_SR830.snap
            raise ValueError(f'invalid SNAP parameters {params}')
        log(self.name, 'snap', stage2_mm())
        return [1.0, -1.0][:len(params)]

    def get_x(self):
        log(self.name, 'get_x', stage2_mm())
        return float(stage2_mm() is not None and abs(stage2_mm() - PEAK_MM) < 5e-4)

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
    """Positions 1 and 2 (CH1 passes). slow: seconds a move to that position takes; stuck: positions it never reaches."""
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
        self.io_lock, self.target, self.setpoints = threading.RLock(), None, []

    def set_temp_point(self, uid, target):
        log('itc', 'set_temp_point', target)
        self.setpoints.append(target)
        self.target = target
        return True  # as the driver: True when the iTC accepted the setpoint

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
    """THz_Scan: Stage1 holds iPos1 (one point), Stage2 (PM500) sweeps `points` points of 1 um from iPos2 10 mm."""
    SCEN[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeStage2', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    for box in ('activeRot1', 'activeRot2', 'activeRot3', 'activeLockin2', 'activeiTC', 'ScanT', 'activePowerMeter',
                'pmRecord', 'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)  # CH1 passes: Pass = position 1, Block = position 2
    ui.fmRefBlock.setChecked(ref_block)
    ui.wait1.setValue(0)
    ui.wait2.setValue(0)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.iPos1.setValue(50.0)
    ui.stage1Step1.setValue(0)
    ui.stage1Step1NO.setValue(1)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.iPos2.setValue(10.0)
    ui.stage2Step1.setValue(1)
    ui.stage2Step1NO.setValue(points)
    ui.stage2Step2NO.setValue(0)
    ui.stage2Step3NO.setValue(0)
    if hasattr(ui, 'beamSoak'):  # v3.6 has no soak: the other checks still run there
        ui.beamSoak.setValue(soak)
    ui.ext_info.setText('')
    m.cali_table = None
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    m.stage1, m.stage2, m.rotary1, m.rotary2, m.rotary3 = Stage1(), PM500(stage_delay), None, None, None
    m.lockin1, m.lockin2 = Lockin(), None
    m.refresh_lockin_settings('lockin1')  # the boxes show this fake's settings, not the previous scenario's
    m.flipmount = FlipMount()
    m.powermeter = m.mercuryiTC = None
    m.setup_data_folder()
    m.update_lockin_controls()
    calls.clear(); warnings.clear(); questions.clear(); mails.clear(); infos.clear()


def temperature_setup(points=(300.0,)):
    m.mercuryiTC, m.uid_TEMP, m.uid_HTR = MercuryiTC(), 'MB1.T1', 'MB0.H1'
    ui.activeiTC.setChecked(True); ui.ScanT.setChecked(True)
    ui.T_stab_cnt.setValue(1); ui.WaitSamStable.setValue(0); ui.Tolerance.setValue(0.3)
    m.tp_manager.temp_sequence = list(points)
    m.tp_manager.update_list_widget()


def temperature_cleanup():
    m.mercuryiTC = None
    ui.activeiTC.setChecked(False); ui.ScanT.setChecked(False)
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    ui.scanMode.setCurrentText('THz_Scan')


def export(name, **changes):
    path = Path(m.export_scan_config(str(CFG / name)))
    if changes:
        payload = json.loads(path.read_text(encoding='utf-8'))
        for key, value in changes.items():
            if key == 'lockin_settings':
                payload['lockin_settings'] = value
            else:
                payload['parameters'][key] = value
        path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return path


def export_plain(name, **changes):
    """A recipe without the lock-in block (for the beam-safety scenarios)."""
    path = Path(m.export_scan_config(str(CFG / name)))
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload.pop('lockin_settings', None)
    payload['parameters'].update(changes)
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


def stage_moves():
    return [c for c in calls if c[1] in ('stage1', 'stage2')]


def queue(paths):
    QFileDialog.getOpenFileNames = staticmethod(lambda *args, **kwargs: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)


def fail_apply(payload, config_dir):
    raise RuntimeError('Calibration file not found (removed after Run)')


DIALOGS = {name: getattr(QFileDialog, name) for name in ('getOpenFileName', 'getOpenFileNames')}


def scenario(title, body):
    try:
        body()
    except Exception as e:
        import traceback
        check(f'{title}: runs', False, f'{type(e).__name__}: {e} {traceback.format_exc()[-600:]}')
    finally:
        pump(idle, 30)
        for name in ('apply_scan_config', 'runScan', 'on_scan_thread_finished', 'append_scan_log', 'closeInstruments'):
            m.__dict__.pop(name, None)
        for name, real in DIALOGS.items():
            setattr(QFileDialog, name, real)
        if m.mercuryiTC is not None:
            temperature_cleanup()


SENS = ns['SR830'].get_sensitivity_labels()
TCS = ns['SR830'].get_time_constant_labels()


# ---- 1. static ----
def static_checks():
    version = SRC.stem.split('_')[-1]
    check(f'window title names {version}', version in ui.windowTitle(), ui.windowTitle())
    payload = m.collect_scan_config()
    check(f"export application_version is {version[1:]}", payload['application_version'] == version[1:], payload['application_version'])
    names = set(re.findall(r'self\.ui\.(\w+)', source)) - {'findChildren', 'findChild', 'grab', 'setEnabled', 'close', 'show',
                                                           'width', 'height', 'resize', 'setAttribute', 'statusBar', 'style',
                                                           'installEventFilter'}
    missing = sorted(n for n in names if not hasattr(ui, n))
    check(f'every self.ui name used by the program exists ({len(names)})', not missing, missing)
    box = ui.deleteQueue
    check('Del. Queue sits in the Scan Queue box, text fits, clickable look',
          ui.queueGroup.isAncestorOf(box) and box.text() == 'Del. Queue' and box.sizeHint().width() <= box.width()
          and box.property('mytype') == 'clickable_button', (box.parent().objectName(), box.sizeHint().width(), box.width()))
    soak = ui.beamSoak
    check('Soak after pass (s): in PM config, 0 .. 3600 s, default 0, label text fits',
          ui.configTab2.isAncestorOf(soak) and (soak.minimum(), soak.maximum(), soak.value()) == (0, 3600, 0)
          and ui.fmLabel_soak.text() == 'Soak after pass (s)' and ui.fmLabel_soak.sizeHint().width() <= ui.fmLabel_soak.width() + 1,
          (soak.minimum(), soak.maximum(), soak.value(), ui.fmLabel_soak.sizeHint().width(), ui.fmLabel_soak.width()))
    group = ui.configGroup
    check("the PM config / Notify tabs sit in a group box titled 'Settings'",
          isinstance(group, QGroupBox) and group.title() == 'Settings' and group.isAncestorOf(ui.configTabs)
          and ui.configTabs.currentIndex() == 0 and ui.tabWidget.currentIndex() == 0,
          (type(group).__name__, group.title(), ui.configTabs.currentIndex(), ui.tabWidget.currentIndex()))
    for n in (1, 2):
        box = getattr(ui, f'phase{n}')
        check(f'phase{n}: arrows of 1 deg, 2 decimals, typing applies only on Enter',
              box.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.UpDownArrows and box.singleStep() == 1.0
              and box.decimals() == 2 and not box.keyboardTracking(), (box.buttonSymbols(), box.singleStep(), box.keyboardTracking()))
    # MO v3.6 (lab PC, windows11 style, PySide6 6.11): Scan page size hint 826 px, left half 832 px at the opening size
    page = ui.tabWidget.widget(0).sizeHint().width()
    left = ui.tabWidget.width()
    check(f'the left half is not wider than in v3.6 (Scan page size hint {page} <= 826 px, left half {left} <= 832 px '
          f'at the opening width {ui.width()})', page <= 826 and left <= 832, (page, left))
    opened = ui.width()
    for width in (opened, ui.minimumSizeHint().width()):
        ui.resize(width, ui.height())
        for _ in range(5):
            app.processEvents()
        for n in (1, 2):
            reading, phase = getattr(ui, f'realDisChart{n}Num'), getattr(ui, f'phase{n}')
            phase.setValue(-123.45)
            need_r = reading.fontMetrics().horizontalAdvance('-1.2345e-02') + 8
            need_p = phase.fontMetrics().horizontalAdvance('-123.45°') + 8
            buttons = [(b.width(), b.fontMetrics().horizontalAdvance(b.text()) + 12)
                       for b in (getattr(ui, f'autoZero{n}'), getattr(ui, f'realtimeDisp{n}'))]
            check(f'Lock-in {n} row at window width {ui.width()}: reading box {reading.width()} >= {need_r} px, phase edit '
                  f'{phase.lineEdit().width()} >= {need_p} px, Auto Zero / Realtime fit their text {buttons}',
                  reading.width() >= need_r and phase.lineEdit().width() >= need_p and all(w >= need for w, need in buttons),
                  (reading.width(), phase.lineEdit().width(), buttons))
        m.show_lockin_phase('lockin1', None); m.show_lockin_phase('lockin2', None)
    ui.resize(opened, ui.height())
    for _ in range(5):
        app.processEvents()


scenario('static', static_checks)


# ---- 2. Queue Conf. waits for Run; Del. Queue ----
def queue_waits():
    setup('queue')
    a, b = export('q_a.json'), export('q_b.json')
    queue([a, b])
    rows = [ui.queueList.item(i).text() for i in range(ui.queueList.count())]
    waiting = getattr(m, 'queue_waiting', lambda: False)()
    lockin_sets = [c for c in calls if c[1] == 'lockin1' and c[2].startswith('set_')]
    check('after Queue Conf. nothing runs: no scan, no move, no lock-in command, the box says "waiting for Run"',
          not m._scanning and not stage_moves() and not fm_moves() and not lockin_sets and waiting and len(rows) == 3
          and 'waiting for Run' in rows[0], (m._scanning, calls[:3], rows))
    check('the status bar says to press Run', 'press Run' in ui.statusbar.currentMessage(), ui.statusbar.currentMessage())
    queue([a, b])
    check('a second Queue Conf. is refused while one waits (Run or Del. Queue)', any('already waiting' in w for w in warnings), warnings)
    warnings.clear()
    ui.deleteQueue.click()
    check('Del. Queue deletes the waiting queue (empty box, no queue)', not m._scan_queue_total and ui.queueList.count() == 0,
          (m._scan_queue_total, ui.queueList.count()))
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
    check('Del. Queue is disabled during a queued scan', running and not ui.deleteQueue.isEnabled(), (running, ui.deleteQueue.isEnabled()))
    m.delete_scan_queue()
    check('delete_scan_queue does nothing while a queue runs', m._scan_queue_total == 1, m._scan_queue_total)
    pump(idle, 30)
    check('Del. Queue enabled again after the queue', ui.deleteQueue.isEnabled())


def stop_while_waiting():
    setup('stopwait')
    before = scanlog()
    queue([export('w.json')])
    ANSWER[0] = QMessageBox.Yes
    m.stopscan()
    check('Stop with a queue waiting only deletes it: no ScanLog line, no mail, nothing moves',
          not m._scan_queue_total and scanlog() == before and not mails and not stage_moves() and not fm_moves(),
          (m._scan_queue_total, mails, calls[:2]))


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
    check('ScanLog: Pass -> soak waiting 2 s -> soak complete -> data file', all(x >= 0 for x in order) and order == sorted(order), order)
    t_pass = next((t for t, dev, meth, arg in calls if dev == 'flipmount' and arg == 1), None)
    t_read = next((t for t, dev, meth, arg in calls if meth == 'snap'), None)
    dt = t_read - t_pass if t_pass and t_read else -1
    check(f'first lock-in read {dt:.2f} s after the Pass (>= 2 s)', dt >= 1.95, dt)
    check('ScanLog header names the soak', 'soak 2 s after pass' in text, text[-800:])


def soak_zero_and_ref():
    setup('soak0', soak=0)
    queue([export('s0.json')])
    ui.runButton.click()
    pump(idle, 30)
    check('soak 0 s: no soak line', 'Data file' in scanlog() and 'Beam soak' not in scanlog()[scanlog().rfind('Queue scan'):])
    setup('soakref', soak=2, ref_block=True)
    ANSWER[0] = QMessageBox.Yes
    queue([export('sref.json')])
    ui.runButton.click()
    pump(idle, 30)
    block = scanlog()[scanlog().rfind('Queue scan'):]
    check('a Ref. Block scan does not soak (beam blocked)', 'Beam soak' not in block and 'Data file' in block, block[:400])


def soak_stop():
    setup('soakstop', soak=30)
    queue([export('sstop.json')])
    ui.runButton.click()
    waiting = pump(lambda: 'Beam soak: waiting 30 s' in scanlog(), 10)
    t0 = time.monotonic()
    ANSWER[0] = QMessageBox.Yes
    ui.stopButton.click()  # the program's Stop, with its question answered Yes
    ended = pump(idle, 10)
    block = scanlog()[scanlog().rfind('Queue scan'):]
    check(f'Stop during the soak ends the scan in {time.monotonic() - t0:.2f} s, no data file, beam blocked',
          waiting and ended and time.monotonic() - t0 < 3 and not h5_files() and m.flipmount.pos == 2 and 'Beam soak interrupted' in block,
          (waiting, ended, [p.name for p in h5_files()], m.flipmount.pos, block[:500]))


def soak_steps():
    steps, events = [], []
    real_sleep, real_event = m._sleep_unless_stopped, m.scan_log_event
    m._sleep_unless_stopped = lambda s, thread=None: (steps.append(s), True)[1]
    m.scan_log_event = lambda msg, thread=None: events.append(msg)
    try:
        ui.beamSoak.setValue(12)
        ok = m.wait_beam_soak()
        check('soak of 12 s waits in steps 5, 5, 2 and logs start and end', ok and steps == [5, 5, 2] and len(events) == 2, (steps, events))
        steps.clear(); events.clear(); ui.beamSoak.setValue(0)
        check('soak of 0 s: no wait, no line', m.wait_beam_soak() and not steps and not events, (steps, events))
    finally:
        m.__dict__.pop('_sleep_unless_stopped', None)
        m.__dict__.pop('scan_log_event', None)


def soak_before_peak_search():
    """MO: at a temperature point in 1D_THz the soak follows the Pass and comes before the Stage2 peak search."""
    setup('soakpeak', soak=2)
    ui.scanMode.setCurrentText('1D_THz')
    temperature_setup()
    m.runScan()
    pump(idle, 40)
    block = last_block()
    order = [block.find(s) for s in ('Beam PASS', 'Beam soak: waiting 2 s', 'Beam soak complete', 'Stage2 peak tracking: peak at',
                                     'Data file:')]
    t_pass = next((t for t, dev, meth, arg in calls if dev == 'flipmount' and arg == 1), None)
    t_x = next((t for t, dev, meth, arg in calls if meth == 'get_x'), None)
    dt = t_x - t_pass if t_pass and t_x else -1
    check(f'1D_THz at a temperature point: Pass -> soak -> Stage2 peak search -> data file; first search read {dt:.2f} s '
          f'after the Pass (>= 2 s)', all(x >= 0 for x in order) and order == sorted(order) and dt >= 1.95, (order, round(dt, 2)))


def soak_stop_before_peak_search():
    setup('soakpeakstop', soak=30)
    ui.scanMode.setCurrentText('1D_THz')
    temperature_setup()
    m.runScan()
    waiting = pump(lambda: 'Beam soak: waiting 30 s' in scanlog(), 15)
    ANSWER[0] = QMessageBox.Yes
    ui.stopButton.click()
    pump(idle, 10)
    reads = [c for c in calls if c[2] == 'get_x']
    check('Stop during the soak at a temperature point: no Stage2 peak search read, no data file, beam blocked',
          waiting and not reads and not h5_files() and m.flipmount.pos == 2 and 'Scan stopped by user' in last_block(),
          (waiting, len(reads), [p.name for p in h5_files()], fm_moves()))


scenario('soak order', soak_order)
scenario('soak zero / ref', soak_zero_and_ref)
scenario('soak stop', soak_stop)
scenario('soak steps', soak_steps)
scenario('soak before peak search', soak_before_peak_search)
scenario('soak stop before peak search', soak_stop_before_peak_search)


# ---- 4. Recipes and lock-in settings ----
def recipes():
    setup('recipes')
    ui.beamSoak.setValue(0)
    p0 = json.loads(export('r0.json').read_text(encoding='utf-8'))
    ui.beamSoak.setValue(30)
    p30 = json.loads(export('r30.json').read_text(encoding='utf-8'))
    check('soak written only when not 0 (absent = 0 s)', 'beamSoak' not in p0['parameters'] and p30['parameters'].get('beamSoak') == 30,
          ('beamSoak' in p0['parameters'], p30['parameters'].get('beamSoak')))
    v36 = {**p0, 'application_version': '3.6', 'parameters': {**p0['parameters'], 'stage2Step1NO': 400}}
    v36.pop('lockin_settings', None)  # as v3.6 saves a recipe: no soak field, no lock-in block
    ui.beamSoak.setValue(15)
    m.apply_scan_config(v36, str(CFG))
    check('a recipe as v3.6 saves it (no soak field) loads with soak 0 s', ui.beamSoak.value() == 0 and ui.stage2Step1NO.value() == 400,
          (ui.beamSoak.value(), ui.stage2Step1NO.value()))
    old = SRC.with_name('MO_system_iTC_v3.6.py')  # MO v3.6's own validator
    src6 = old.read_text(encoding='utf-8')
    ns6 = {'__file__': str(old), '__name__': 'v36_defs'}
    exec(compile(src6[:src6.index('\napp = QApplication()')], str(old), 'exec'), ns6)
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
    check('MO v3.6 loads a v3.7 recipe with soak 0 s and a lock-in block (the block is ignored there)', ok6 is True, ok6)
    check('MO v3.6 refuses a recipe with soak 30 s (unknown field), as expected', refused30)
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
    ui.wait1.setValue(300)  # the recipe says 600 ms; the time constant x multiplier would give another value
    p['parameters']['wait1'] = 600
    p['lockin_settings'] = {'lockin1': {'sensitivity': SENS[23], 'time_constant': TCS[8], 'phase_deg': -45.5}}
    path = CFG / 'lk2.json'; path.write_text(json.dumps(p), encoding='utf-8')
    QFileDialog.getOpenFileName = staticmethod(lambda *args, **kwargs: (str(path), 'JSON (*.json)'))
    calls.clear(); warnings.clear()
    ok = m.import_scan_config()
    sent = [(meth, arg) for _, dev, meth, arg in calls if dev == 'lockin1' and meth.startswith('set_')]
    check('import sends sensitivity, time constant and phase to the active lock-in and reads them back into the boxes',
          ok and sent == [('set_sensitivity', 23), ('set_time_constant', 8), ('set_phase', -45.5)]
          and ui.sensitivity1.currentText() == SENS[23] and ui.timeConst1.currentText() == TCS[8] and abs(ui.phase1.value() + 45.5) < 1e-9
          and not warnings, (ok, sent, ui.sensitivity1.currentText(), ui.timeConst1.currentText(), ui.phase1.value(), warnings))
    check('the wait box keeps the recipe value (600 ms), not time constant x multiplier', ui.wait1.value() == 600, ui.wait1.value())
    p['parameters']['activeLockin1'] = False
    path.write_text(json.dumps(p), encoding='utf-8'); calls.clear()
    m.import_scan_config()
    check('a lock-in the recipe marks inactive is not changed', not [c for c in calls if c[1] == 'lockin1'], calls[:3])
    p['parameters']['activeLockin1'] = True
    path.write_text(json.dumps(p), encoding='utf-8')
    saved, m.lockin1 = m.lockin1, None
    warnings.clear()
    m.import_scan_config()
    check('a disconnected active lock-in: warning that its settings were not applied', any('not applied' in w for w in warnings), warnings)
    m.lockin1 = saved
    bad = dict(p); bad['lockin_settings'] = {'lockin1': {'sensitivity': '7 V'}}
    path.write_text(json.dumps(bad), encoding='utf-8'); calls.clear(); warnings.clear()
    refused = m.import_scan_config() is False
    check('an invalid lock-in block is refused and nothing is sent', refused and not [c for c in calls if c[1] == 'lockin1'] and warnings,
          (refused, warnings))
    m.lockin1 = Lockin(sens=20, tc=10, phase=0.0, ignore_sets=True)
    path.write_text(json.dumps(p), encoding='utf-8'); warnings.clear()
    failed = m.import_scan_config() is False
    check('a lock-in that does not take the settings: the import reports it', failed and any('did not take' in w for w in warnings),
          (failed, warnings))


def queue_applies_lockin():
    setup('lkqueue')
    m.lockin1 = Lockin(sens=20, tc=10, phase=0.0)
    a = export('la.json', lockin_settings={'lockin1': {'time_constant': TCS[8]}})
    b = export('lb.json', lockin_settings={'lockin1': {'time_constant': TCS[9]}})
    queue([a, b])
    before_run = [c for c in calls if c[1] == 'lockin1' and c[2].startswith('set_')]
    at_run = len(calls)
    ui.runButton.click()
    pump(idle, 30)
    seq = [(meth, 'snap' if meth == 'snap' else arg) for _, dev, meth, arg in calls[at_run:]
           if dev == 'lockin1' and meth in ('set_time_constant', 'snap')]
    first_b = seq.index(('set_time_constant', 9)) if ('set_time_constant', 9) in seq else -1
    check("a queue applies each file's lock-in settings at the start of its scan, after Run (none at Queue Conf.; "
          "TC 8 before scan 1, TC 9 before scan 2)",
          not before_run and seq and seq[0] == ('set_time_constant', 8) and first_b > 1
          and all(s == ('snap', 'snap') for s in seq[1:first_b]) and seq[first_b + 1:]
          and all(s == ('snap', 'snap') for s in seq[first_b + 1:]), (before_run, seq))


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
    check('an arrow step sends phase +1 deg at once and reads it back', box.isEnabled() and sent == [11.0] and abs(box.value() - 11.0) < 1e-9
          and order == ['set_phase', 'get_phase'], (box.isEnabled(), sent, box.value(), order))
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


# ---- 6. PIStage v2.9 review fixes ----
def stale_timer():
    setup('stale')
    a, b = export('st_a.json'), export('st_b.json')
    queue([a, b])
    ui.runButton.click()
    between = pump(lambda: m._scan_queue_number == 1 and not m._scanning and len(m._scan_queue) == 1, 30)
    ANSWER[0] = QMessageBox.Yes
    m.stopscan()  # Stop between the scans: the 1.1 s timer of scan 2 is still pending
    queue([a])  # another queue at once
    pump(lambda: m._scanning, 2.5)
    waiting = getattr(m, 'queue_waiting', lambda: False)()
    check('a queue stopped between scans and replaced at once: the new one still waits for Run (the old timer does not start it)',
          between and waiting and not m._scanning and len(h5_files()) == 1, (between, waiting, m._scanning, len(h5_files())))
    ui.deleteQueue.click()


def run_rechecks():
    setup('recheck')
    a = export('rc_a.json', activeStage2=False)  # only the second file needs Stage2
    b = export('rc_b.json')
    queue([a, b])
    m.stage2 = None  # disconnected while the queue waits
    ui.runButton.click()
    app.processEvents()
    check('Run checks the instruments of every file of the waiting queue again (Stage2, needed by file 2 only): a warning, '
          'it keeps waiting, nothing starts', any('rc_b.json' in w and 'Stage2' in w and 'still waits' in w for w in warnings)
          and m.queue_waiting() and not m._scanning and not stage_moves() and not fm_moves(), (warnings, calls[:2]))
    ui.deleteQueue.click()
    m.stage2 = PM500()
    cali = CFG / 'cali_rc.csv'
    cali.write_text('Point_Idx,Stage1,Stage2,Stage3,Power,Stable\n0,0,0,0,1.0,1\n1,0,22.5,0,1.0,1\n', encoding='utf-8')
    queue([export('rc_c.json', pol_cali_mode=True, cali_file_path=str(cali))])  # queued with its calibration file present
    cali.unlink()  # then removed while the queue waits
    warnings.clear()
    ui.runButton.click()
    app.processEvents()
    check('Run validates the waiting files again (a calibration file gone): a warning, it keeps waiting, nothing moves',
          any('Calibration file not found' in w and 'still waits' in w for w in warnings) and m.queue_waiting()
          and not stage_moves() and not fm_moves(), (warnings, calls[:2]))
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
    events = [(dev, arg) for _, dev, meth, arg in calls if dev == 'dialog' or (dev == 'flipmount' and meth == 'move_to')]
    first_dialog = next((i for i, (dev, _) in enumerate(events) if dev == 'dialog'), -1)
    check('a lock-in readback failure at the first queued scan: no readback dialog, the beam is blocked before the one '
          'warning that names it', ('flipmount', 2) in events[:max(first_dialog, 0)] and m.flipmount.pos == 2 and len(warnings) == 1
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
          failed and len(warnings) == 1 and 'Lock-in 2 did not take' in warnings[0] and 'Lock-in 1 not connected' in warnings[0], (failed, warnings))
    m.lockin2 = None
    ui.activeLockin2.setChecked(False)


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
          ok1 is False and w1 and 'phase' in w1[0] and ok2 is False and not sent2 and ok3 is True and abs(ph3 + 160) < 1e-9 and not w3, out)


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


# ---- 7. PIStage v3.0 beam-safety fixes ----
def never_ran_block():
    setup('neverran')
    path = export_plain('nr.json', fmPassCh=ui.fmPassCh.itemText(1))  # the files pass on CH2: Block = position 1
    queue([path])
    ui.fmPassCh.setCurrentIndex(0)  # the window on CH1, whose Block (position 2) is the files' Pass
    m.flipmount.pos = 2  # the beam passes, as after the alignment
    calls.clear()
    m.apply_scan_config = fail_apply  # the first file fails to apply, before it set anything
    ui.runButton.click()
    pump(idle, 5)
    stop = [line for line in scanlog().splitlines() if 'Queue stopped' in line]
    check("first queued scan cannot start, window on CH1: the beam is blocked at the files' Block (position 1), not the window's",
          fm_moves() == [1] and m.flipmount.pos == 1 and stop and 'the beam was blocked' in stop[-1]
          and any('could not start' in w for w in warnings), (fm_moves(), m.flipmount.pos, stop[-1:], warnings))
    first_fm = next((meth for _, dev, meth, arg in calls if dev == 'flipmount'), None)
    check("then the window has the files' Pass channel (CH2) and shows the beam blocked (no mount read before the Block); "
          "the warning and the stop line say that the channel was set",
          ui.fmPassCh.currentIndex() == 1 and m._status_beam == 'BLOCKED' and first_fm == 'move_to'
          and any('Pass channel was set to' in w and 'beam was blocked' in w for w in warnings) and stop and 'Pass channel was set to' in stop[-1],
          (ui.fmPassCh.currentIndex(), m._status_beam, first_fm, warnings, stop[-1:]))
    m.__dict__.pop('apply_scan_config', None)
    setup('neverran2')
    path = export_plain('nr2.json')  # AutoBlock on in the files
    queue([path])
    ui.AutoBlock.setChecked(False)  # but off in the window
    m.flipmount.pos = 1  # passing
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    check('first queued scan cannot start, AutoBlock off in the window but on in the files: the beam is blocked',
          fm_moves() == [2] and m.flipmount.pos == 2, (fm_moves(), m.flipmount.pos))


def plan_before_pass():
    setup('plan', soak=2)
    m.stage1 = Stage1(limits=(500.0, 600.0))  # iPos1 50 mm is outside the travel
    t0 = time.monotonic()
    ui.runButton.click()
    pump(idle, 15)
    dt = time.monotonic() - t0
    block = last_block()
    check(f'a plan outside the travel is rejected before the Pass: no move to Pass, no soak, no data file ({dt:.2f} s); '
          'the beam stays blocked; "Scan error" ends the block and the mail',
          fm_moves() == [2] and 'Beam PASS' not in block and 'Beam soak' not in block and not h5_files() and dt < 1.5
          and m.flipmount.pos == 2 and 'Scan error' in block and 'do not fit the stage travel' in block
          and mails and mails[0].startswith('Scan error'), (fm_moves(), [p.name for p in h5_files()], round(dt, 2), mails, block[-700:]))


def plan_before_pass_temperature():
    """MO: at a temperature point the plan is checked after the ramp, before the Pass and the Stage2 peak search."""
    setup('plantemp', soak=2)
    ui.scanMode.setCurrentText('1D_THz')
    temperature_setup()
    itc = m.mercuryiTC
    m.stage1 = Stage1(limits=(500.0, 600.0))
    m.runScan()
    pump(idle, 30)
    block = last_block()
    reads = [c for c in calls if c[2] == 'get_x']
    order = [(dev, arg) for _, dev, meth, arg in calls if meth in ('move_to', 'set_temp_point') and dev in ('flipmount', 'itc')]
    check('1D_THz at a temperature point, plan outside the travel: rejected after the ramp but before the Pass, the soak '
          'and the Stage2 peak search (Block, setpoint, end Block; no search read, no data file); "Scan error" ends the block',
          order == [('flipmount', 2), ('itc', 300.0), ('flipmount', 2)] and not reads and 'Beam soak' not in block
          and not h5_files() and 'Scan error' in block and 'do not fit the stage travel' in block,
          (order, len(reads), [p.name for p in h5_files()], block[-500:]))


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
scenario('plan before pass, temperature', plan_before_pass_temperature)
scenario('plan error after block', plan_error_after_block)


def stop_during_pass():
    setup('passstop')
    m.flipmount = FlipMount(pos=2, slow={1: 0.6})  # the mount takes 0.6 s to open
    ui.runButton.click()
    moving = pump(lambda: 1 in fm_moves(), 5)
    ANSWER[0] = QMessageBox.Yes
    ui.stopButton.click()
    pump(idle, 10)
    block = last_block()
    check('Stop pressed while the mount opens: no data file, no stage move, the beam blocked again, "Scan stopped by user"',
          moving and not h5_files() and not stage_moves() and m.flipmount.pos == 2 and fm_moves() == [1, 2]
          and 'Scan stopped by user' in block, (moving, [p.name for p in h5_files()], len(stage_moves()), fm_moves(), block[-500:]))


def slow_stop_line(text, real=None):
    if 'Queue stopped' in text:
        time.sleep(1.0)  # a slow disk: the queue's stop line takes 1 s to write
    real(text)


def stop_during_pass_queued():
    for name, stop in (('passstopq', lambda: ui.stopButton.click()), ('passexitq', lambda: m.exitApp())):
        setup(name)
        m.flipmount = FlipMount(pos=2, slow={1: 0.4})  # the mount takes 0.4 s to open
        queue([export_plain(f'{name}.json')])
        real_append = m.append_scan_log
        m.append_scan_log = lambda text, real=real_append: slow_stop_line(text, real)  # also the worker's lines (runScan connects it)
        m.closeInstruments = lambda only_active=True: None
        real_quit = QApplication.quit
        QApplication.quit = staticmethod(lambda: None)
        try:
            ui.runButton.click()
            moving = pump(lambda: 1 in fm_moves(), 5)
            ANSWER[0] = QMessageBox.Yes
            stop()
            pump(idle, 10)
        finally:
            QApplication.quit = real_quit
            m.__dict__.pop('append_scan_log', None)
            m.__dict__.pop('closeInstruments', None)
            if name == 'passexitq':  # Exit ran with the quit replaced: the window goes on (also on versions without _exit_state)
                m._exit_state = ''
                ui.setEnabled(True)
        how = 'Stop' if name == 'passstopq' else 'Exit'
        check(f'queued scan, {how} while the mount opens and its queue stop line slow to write (1 s): no data file, '
              'no stage move, the beam blocked again',
              moving and not h5_files() and not stage_moves() and m.flipmount.pos == 2,
              (moving, [p.name for p in h5_files()], len(stage_moves()), fm_moves()))


scenario('stop during pass', stop_during_pass)
scenario('stop during pass, queued', stop_during_pass_queued)


def stop_line_without_scan():
    setup('nolog')
    m._scan_log_path = None  # as in a session that has not run a scan yet
    queue([export_plain('nl.json')])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    files = sorted((TMP / 'nolog').glob('ScanLog_*.txt'))
    text = files[0].read_text(encoding='utf-8') if files else ''
    check("a queue stopped before any scan of the session: its stop line is in the day's ScanLog file",
          len(files) == 1 and 'Queue stopped at scan 1/1' in text and 'Queue stopped at scan 1/1' in ui.scanLogText.toPlainText(),
          ([p.name for p in files], text[-300:]))
    SCEN[0] = 'nolog_other'
    m.setup_data_folder()  # another save folder before the next queue
    queue([export_plain('nl2.json')])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    other = sorted((TMP / 'nolog_other').glob('ScanLog_*.txt'))
    text2 = other[0].read_text(encoding='utf-8') if other else ''
    check("again after the save folder changed: the stop line goes to the new folder's ScanLog file, not the first one",
          len(other) == 1 and 'Queue stopped at scan 1/1' in text2 and files and files[0].read_text(encoding='utf-8').count('Queue stopped') == 1,
          ([p.name for p in other], text2[-200:]))


scenario('stop line without scan', stop_line_without_scan)


def stale_timer_cancelled():
    setup('timer')
    a1, a2, b1, b2 = (export_plain(f't_{n}.json') for n in ('a1', 'a2', 'b1', 'b2'))
    ends, real_end = [], m.on_scan_thread_finished  # connected per scan in runScan, so this wrapper is used
    m.on_scan_thread_finished = lambda: (ends.append(time.monotonic()), real_end())[1]
    queue([a1, a2])
    ui.runButton.click()
    between = pump(lambda: m._scan_queue_number == 1 and not m._scanning and len(m._scan_queue) == 1, 30)
    ANSWER[0] = QMessageBox.Yes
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
          f"before the old timer was due): its second scan starts {gap:.2f} s after its first one ended (>= 1.0 s: Qt may fire 5 % early)",
          between and valid and len(starts) == 2 and gap >= 1.0, (between, valid, len(starts), round(gap, 3)))


def retry_after_delete():
    setup('retry')
    a, b = export_plain('rt_a.json'), export_plain('rt_b.json')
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
    check("Run retried while a dialog is open, the queue deleted and another queued: the new one still waits for Run",
          not started and m.queue_waiting() and not h5_files(), (started, m.queue_waiting(), [p.name for p in h5_files()]))
    ui.deleteQueue.click()
    setup('retry2')
    cali = CFG / 'cali_rt.csv'
    cali.write_text('Point_Idx,Stage1,Stage2,Stage3,Power,Stable\n0,0,0,0,1.0,1\n1,0,22.5,0,1.0,1\n', encoding='utf-8')
    queue([export_plain('rt_c.json', pol_cali_mode=True, cali_file_path=str(cali))])
    QApplication.activeModalWidget = staticmethod(lambda: ui)
    try:
        ui.runButton.click()  # retried: a dialog is open
    finally:
        QApplication.activeModalWidget = real_modal
    cali.unlink()  # the calibration file goes
    ui.runButton.click()  # a second Run finds it gone: warning, the queue keeps waiting
    started = pump(lambda: m._scanning or not m.queue_waiting(), 1.0)
    check("Run retried while a dialog is open, then a second Run finds a calibration file gone: the queue keeps waiting "
          "(the first Run's pending start does not apply it)",
          not started and m.queue_waiting() and any('Calibration file not found' in w and 'still waits' in w for w in warnings),
          (started, m.queue_waiting(), warnings))
    ui.deleteQueue.click()


scenario('stale timer cancelled', stale_timer_cancelled)
scenario('retry after delete', retry_after_delete)


# ---- 8. MO: the Stage2 plan follows the peak search ----
def stage2_follows_peak():
    setup('peakplan')
    ui.scanMode.setCurrentText('1D_THz')
    temperature_setup()
    m.runScan()
    pump(idle, 40)
    reads = [i for i, c in enumerate(calls) if c[2] == 'get_x']
    after = [arg for (_, dev, meth, arg) in calls[reads[-1] + 1:] if dev == 'stage2'] if reads else []
    snaps = [arg for (_, dev, meth, arg) in calls if meth == 'snap']
    files = h5_files()
    ipos2 = None
    if files:
        with h5py.File(files[0], 'r') as f:
            ipos2 = float(f['iPos2'][()])
    expected = [round(PEAK_MM + k * 0.001, 3) for k in range(3)]  # 3 points of 1 um from the peak
    check(f'1D_THz at a temperature point: the plan made before the Pass is moved to the peak found after it: Stage2 '
          f'moves {after} and the 3 points are read at {snaps} (expected {expected}); the iPos2 box and the data file say '
          f'{PEAK_MM}; only axis X', len(reads) == 201 and after == expected and snaps == expected and ipos2 == PEAK_MM
          and abs(ui.iPos2.value() - PEAK_MM) < 1e-9 and len(files) == 1 and m.stage2.axes == {'X'},
          (len(reads), after, snaps, ipos2, ui.iPos2.value(), [p.name for p in files], m.stage2.axes))


scenario('Stage2 follows the peak', stage2_follows_peak)


# ---- 7. the window's X goes through Exit (last: the program quits at its end) ----
def close_asks_exit():
    setup('close', stage_delay=0.05, points=200)  # 10 s: still running after the questions, also on a loaded PC
    closed, quit_signal = [], []
    m.closeInstruments = lambda only_active=True: closed.append(only_active)
    app.aboutToQuit.connect(lambda: quit_signal.append(ui.isVisible()))
    ui.runButton.click()
    running = pump(lambda: m._scanning and any(c[1] == 'stage2' for c in calls), 5)
    ANSWER[0] = QMessageBox.No
    ui.close()
    ui.close()  # two clicks before the question comes
    pump(lambda: questions, 2)
    pump(lambda: False, 0.3)
    check('X (twice) during a scan: the window stays, one Exit question; No: the scan goes on',
          running and ui.isVisible() and len(questions) == 1 and 'Exit the program' in questions[0]
          and m.scan_Thread.isRunning() and getattr(m, '_exit_state', None) == '',
          (running, ui.isVisible(), questions, getattr(m, '_exit_state', None)))
    if not ui.isVisible():  # an earlier version closed the window: nothing more to check here
        return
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
    ui.runButton.click()  # a scan again for the exit below
    pump(lambda: m._scanning and m.scan_Thread.isRunning(), 5)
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
    check('X, Yes, in a real event loop: the scan stops and the beam is blocked, the instruments close, a second X while '
          'Exit waits is ignored (one question), aboutToQuit comes and the event loop ends',
          code == 0 and closed == [False] and not m.scan_Thread.isRunning() and m.flipmount.pos == 2 and again
          and len(questions) == 1 and quit_signal, (code, closed, m.scan_Thread.isRunning(), m.flipmount.pos, again, questions, quit_signal))
    # app.quit() sends a close event only to windows on screen (Qt 6.11; none to this one, shown off screen): send it
    ui.close()
    check('the close that app.quit() sends to the window passes: the window closes, no other question',
          not ui.isVisible() and len(questions) == 1, (ui.isVisible(), questions))


scenario('close asks exit', close_asks_exit)

m.stop_console_mirror()
m._exit_state = 'quitting'  # the window may still be open (an earlier version, or a failed check): no Exit question
shutil.rmtree(TMP, ignore_errors=True)
shutil.rmtree(os.environ['SYS_COM_MAIL_DIR'], ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
os._exit(0 if all(results) else 1)
