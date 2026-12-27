"""OPTP v5.1: THz Emission PIStage v2.9 (queue waits for Run, Del. Queue, lock-in settings in recipes, Settings box) and
v3.0 (beam-safety fixes for unattended queues) adapted to OPTP, with the real scan worker and fake instruments that
record every call.

1. Static: version strings; every self.ui name exists; Del. Queue in the Scan Queue box; the Peak search / PM config /
   Notify tabs inside a 'Settings' group box; no 'Soak after pass' box (OPTP keeps its Beam settle); the Imp. / Exp.
   Conf. tooltips name the lock-in settings. Layout (native platform, real fonts): the window opens at v5.0's size
   and has its minimum size; the left half (tab area) is not wider than in v5.0 at the opening size, the minimum size
   and 1920 x 1032 (v5.0's widths measured on the lab PC); every label, button and check box text in the Settings
   tabs and Del. Queue fit, and no spin box or combo box there is narrower than its minimum size hint.
2. Queue Conf. no longer starts at once: the queue waits for Run (title 'waiting for Run', nothing moves); a second
   Queue Conf. is refused while one waits; Del. Queue deletes it; Run starts it and it runs to its end; Del. Queue
   clears the list of an ended queue and is disabled during a queued scan; Stop with a queue waiting only deletes it.
   Run on a waiting Drift comp. queue asks no Drift comp. question (each file was checked at Queue Conf.), and its
   peak search reads with the beam passing.
3. Recipes: the lock-in settings (sensitivity, time constant, phase) of each connected lock-in are exported outside
   'parameters'; OPTP v5.0's own validator accepts such a file; a recipe without the block changes no lock-in. On
   import they are sent to each active connected lock-in and read back (the wait box keeps the recipe's value); an
   inactive lock-in is skipped, a disconnected one gets a warning, an invalid block is refused, a readback that
   differs is an error; a queue applies each file's settings at the start of its scan.
4. As the PIStage v2.9 review fixes: a queue stopped between scans and replaced at once does not start without Run;
   Run validates the waiting files and checks their instruments again; a lock-in readback failure at the first queued
   scan blocks the beam before its one warning (no readback dialog); a disconnected lock-in is named also when another
   fails; a failed command still reads the lock-in back; the phase is compared at 0.01 deg (wrapped at +-180 deg) and
   needs 2 decimals; the Pass channel note comes also when the lock-in settings fail.
5. Beam safety (PIStage v3.0): a queue whose first scan cannot start blocks with its files' AutoBlock and Pass channel;
   Stop pressed while the mount opens ends the scan before the data file and any stage move (also with Drift comp.
   on: no move to the start positions, no peak search; also during a Ref. Block's Block; also queued with a slow stop
   line, and for Exit, which sets the stop flag before its first Live Process line); a queue stopped before any scan
   of the session writes its stop line to the day's ScanLog file (also after the folder changed); the timer of a
   stopped queue does not start a later queue's scan early; Run's start, retried while a dialog is open, waits for
   the dialog and then starts the queue once, and does not survive Del. Queue nor a second Run that found a
   calibration file gone.
   Already so in v5.0 (checked here, passing on both): a plan outside the travel is refused by runScan before the
   worker starts (no beam move, no file); the drift-compensated plan, which needs the peak search with the beam
   passing, is checked after it and its error is reported after the end Block (the stage refuses moves outside its
   travel); in a temperature scan ('Soak -> Pass') a Stop during the Pass ends the scan before the beam settle wait.
6. The window's X goes through Exit, and the instruments close only after the scan worker has ended and the mount
   is at Block (last scenario: the program quits at its end).

    python OPTP_System/tests/test_optp_v51.py [path to the GUI .py, default OPTP v5.1]

Set SYS_COM_MAIL_DIR to an empty folder for the run (the program lists the sender accounts at start-up).
No hardware, no mail. Native platform with the window off screen. QSettings and data go to a temporary folder.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

import numpy as np

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'OPTP_System/OPTP_system_iTC_v5.1.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'optp_v51_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QFileDialog, QGroupBox, QLabel,
                               QMessageBox, QPushButton, QWidget)

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='optp_v51_'))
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
OPEN = (ui.width(), ui.height())
results = []
calls = []  # (time.monotonic(), device, method, argument)
mails = []
m.send_scan_notification = lambda result, block, scan=True: mails.append(result)
PEAK = [10.004]  # the Stage1 position of the THz peak that the drift compensation searches


def report(msg):
    REAL.write(msg + '\n')
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition else f'  [{detail}]'))


def log(device, method, arg=None):
    calls.append((time.monotonic(), device, method, arg))


class Stage1:
    """Like thorlabs_LinearStage_BBD202: move_to() returns nothing, position() reads back. enforce: a move outside the
    travel raises, as the real stage refuses it."""
    def __init__(self, delay=0.0, limits=(0.0, 220.0), enforce=False):
        self.pos, self.delay, self.limits, self.enforce = 10.0, delay, limits, enforce

    def move_to(self, target):
        log('stage1', 'move_to', target)
        if self.enforce and not self.limits[0] <= target <= self.limits[1]:
            raise RuntimeError(f'{target} mm outside the travel {self.limits}')
        time.sleep(self.delay)
        self.pos = target

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.limits


class Lockin:
    """SR830-like: settings by index, phase in degrees (shown within +-180); ignore_sets: commands are taken but not
    applied; fail: the name of a method that raises; phase_error: added to a phase that is set. get_x(): the peak
    search's read, a THz peak at PEAK mm on Stage1."""
    def __init__(self, name='lockin1', sens=23, tc=8, phase=0.0, ignore_sets=False, fail=None, phase_error=0.0):
        self.name, self.sens, self.tc, self.phase, self.ignore = name, sens, tc, phase, ignore_sets
        self.fail, self.phase_error = fail, phase_error

    def snap(self, *params):
        log(self.name, 'snap')
        return [1.0, -1.0][:len(params)]

    def get_x(self):
        log(self.name, 'get_x', getattr(m.flipmount, 'pos', None))  # with the flip mount position at the read
        return float(np.exp(-((m.stage1.pos - PEAK[0]) / 0.005) ** 2))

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
    """Like thorlabs_MFF02: positions 1 and 2. slow: seconds a move to that position takes; stuck: positions it never
    reaches."""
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


m.ask_queue_order = lambda entries, note='': list(range(len(entries)))
CFG = TMP / 'configs'
CFG.mkdir()


def setup(name, stage_delay=0.0, points=3):
    SCEN[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    for box in ('activeStage2', 'activeRot1', 'activeRot2', 'activeRot3', 'activeLockin2', 'activeiTC', 'ScanT',
                'activePowerMeter', 'pmRecord', 'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2',
                'fmRefBlock', 'driftComp', 'passOrder'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)  # CH1 passes: Pass = position 1, Block = position 2
    ui.TDS_Ppos.setValue(ui.TDS_Ppos.minimum())  # 'Not set'
    for box, value in (('R1_step', 3), ('R1_pts', 5), ('R2_step', 1), ('R2_pts', 5), ('beamSettle', 0),
                       ('WaitSamStable', 0), ('wait1', 0), ('wait2', 0)):
        getattr(ui, box).setValue(value)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.iPos1.setValue(10.0)
    ui.stage1Step1.setValue(1)  # um
    ui.stage1Step1NO.setValue(points)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.stage2Step1.setValue(1); ui.stage2Step1NO.setValue(1)  # the planner counts an unticked Stage2's points too
    ui.stage2Step2NO.setValue(0); ui.stage2Step3NO.setValue(0)
    for n in (1, 2, 3):
        getattr(ui, f'rotary{n}StepNO').setValue(1)
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    m.cali_table = None
    m.stage1, m.stage2, m.rotary1, m.rotary2, m.rotary3 = Stage1(stage_delay), None, None, None, None
    m.lockin1, m.lockin2 = Lockin(), None
    m.refresh_lockin_settings('lockin1')  # the boxes show this fake's settings, not the previous scenario's
    m.flipmount = FlipMount()
    m.powermeter = m.mercuryiTC = None
    m.itc_stab_thread = None
    m.is_custom_save_path = False
    m.setup_data_folder()
    m.update_lockin_controls()
    calls.clear(); warnings.clear(); questions.clear(); mails.clear(); infos.clear()


def export(name, **changes):
    """Exp. Conf. (the real path), then changes: 'lockin_settings' replaces that block, None removes it; other keys
    change parameters."""
    path = Path(m.export_scan_config(str(CFG / name)))
    if changes:
        payload = json.loads(path.read_text(encoding='utf-8'))
        for key, value in changes.items():
            if key == 'lockin_settings':
                payload.pop('lockin_settings', None)
                if value is not None:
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


def stage_moves():
    return [c for c in calls if c[1] == 'stage1']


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
        for name in ('apply_scan_config', 'runScan', 'on_scan_thread_finished', 'append_scan_log', 'closeInstruments',
                     'stop_workers_for_exit'):
            m.__dict__.pop(name, None)
        for name, real in REAL_DIALOGS.items():
            setattr(QFileDialog, name, real)
        ANSWER[0] = QMessageBox.Yes


SENS = ns['SR830'].get_sensitivity_labels()
TCS = ns['SR830'].get_time_constant_labels()
# measured on OPTP v5.0 on the lab PC (PySide6 6.11, windows11 style, real fonts): the tab area (left half) at the
# opening size, the minimum size and 1920 x 1032; the opening and the minimum window size
V50_LEFT = {'opening': 897, 'minimum': 866, '1920x1032': 948}
V50_OPEN, V50_MIN = (1684, 1009), (1585, 1009)


# ---- 1. static ----
def static_checks():
    version = SRC.stem.split('_')[-1]
    check(f'window title names {version}', version in ui.windowTitle(), ui.windowTitle())
    payload = m.collect_scan_config()
    check(f"export application_version is {version[1:]}", payload['application_version'] == version[1:], payload['application_version'])
    names = set(re.findall(r'self\.ui\.(\w+)', source)) - {'findChildren', 'findChild', 'grab', 'setEnabled', 'close', 'show',
                                                           'width', 'height', 'resize', 'setAttribute', 'statusBar', 'style',
                                                           'installEventFilter', 'windowTitle'}
    missing = sorted(n for n in names if not hasattr(ui, n))
    check(f'every self.ui name used by the program exists ({len(names)})', not missing, missing)
    box = ui.deleteQueue
    check('Del. Queue sits in the Scan Queue box, text fits, clickable look, tooltip',
          ui.queueGroup.isAncestorOf(box) and box.text() == 'Del. Queue' and box.sizeHint().width() <= box.width()
          and box.property('mytype') == 'clickable_button' and 'waits for Run' in box.toolTip(),
          (box.parent().objectName(), box.sizeHint().width(), box.width()))
    group = ui.configGroup
    tabs = [ui.configTabs.tabText(i) for i in range(ui.configTabs.count())]
    check(f"the Peak search / PM config / Notify tabs sit in a group box titled 'Settings' {tabs}",
          isinstance(group, QGroupBox) and group.title() == 'Settings' and group.isAncestorOf(ui.configTabs)
          and tabs == ['Peak search', 'PM config', 'Notify'] and ui.configTabs.currentIndex() == 0,
          (type(group).__name__, group.title(), tabs, ui.configTabs.currentIndex()))
    check("no 'Soak after pass' box: OPTP keeps its Beam settle (minutes) in the recipe fields",
          not hasattr(ui, 'beamSoak') and 'beamSettle' in m.SCAN_CONFIG_FIELDS and 'beamSoak' not in m.SCAN_CONFIG_FIELDS)
    check('the Imp. / Exp. Conf. tooltips name the lock-in settings',
          'Lock-in settings' in ui.importScanConfig.toolTip() and 'lock-in settings' in ui.exportScanConfig.toolTip(),
          (ui.importScanConfig.toolTip()[-200:], ui.exportScanConfig.toolTip()[-200:]))
    minimum = ui.minimumSizeHint()
    check(f'window sizes as v5.0: opening {OPEN} (v5.0 {V50_OPEN}), minimum {minimum.width()} x {minimum.height()} (v5.0 {V50_MIN})',
          OPEN == V50_OPEN and (minimum.width(), minimum.height()) == V50_MIN)
    for label, size in (('opening', OPEN), ('minimum', (minimum.width(), minimum.height())), ('1920x1032', (1920, 1032))):
        ui.resize(*size)
        for _ in range(8):
            app.processEvents()
        left = ui.tabWidget.width()
        ui.tabWidget.setCurrentIndex(1)
        bad = []
        for i in range(ui.configTabs.count()):
            ui.configTabs.setCurrentIndex(i)
            for _ in range(5):
                app.processEvents()
            for w in ui.configTabs.widget(i).findChildren(QWidget):
                if not w.isVisible():
                    continue
                if isinstance(w, (QLabel, QPushButton, QCheckBox)) and w.text():
                    need = (w.fontMetrics().horizontalAdvance(w.text()) + 12 if isinstance(w, QPushButton) else w.sizeHint().width())
                    if need > w.width():
                        bad.append((w.objectName(), need, w.width()))
                elif isinstance(w, (QAbstractSpinBox, QComboBox)) and w.minimumSizeHint().width() > w.width():
                    bad.append((w.objectName(), w.minimumSizeHint().width(), w.width()))
        b = ui.deleteQueue
        fits = b.fontMetrics().horizontalAdvance(b.text()) + 12 <= b.width()
        ui.configTabs.setCurrentIndex(0)
        ui.tabWidget.setCurrentIndex(0)
        check(f'{label} {ui.width()} x {ui.height()}: the left half {left} px (v5.0 {V50_LEFT[label]}); every text in the '
              f'Settings tabs and Del. Queue fits', left <= V50_LEFT[label] and not bad and fits, (left, bad, fits))
    ui.resize(*OPEN)
    for _ in range(8):
        app.processEvents()


scenario('static', static_checks)


# ---- 2. Queue Conf. waits for Run; Del. Queue ----
def queue_waits():
    setup('queue')
    a, b = export('q_a.json'), export('q_b.json')
    queue([a, b])
    rows = [ui.queueList.item(i).text() for i in range(ui.queueList.count())]
    check('after Queue Conf. nothing runs: no scan, no move, the box says "waiting for Run"',
          not m._scanning and not fm_moves() and not stage_moves() and m.queue_waiting() and len(rows) == 3
          and 'waiting for Run' in rows[0], (m._scanning, calls[:3], rows))
    check('the status bar says to press Run', 'press Run' in ui.statusbar.currentMessage(), ui.statusbar.currentMessage())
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
    text = scanlog()
    check('the queue runs to its end: 2 data files, "Queue scan 1/2" ... "Queue finished"',
          done and len(h5_files()) == 2 and 'Queue scan 1/2' in text and 'Queue finished' in text and not warnings,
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
    m.stopscan()
    check('Stop with a queue waiting only deletes it: no ScanLog line, no mail, nothing moves',
          not m._scan_queue_total and scanlog() == before and not mails and not fm_moves(), (m._scan_queue_total, mails, calls[:2]))


def drift_queue_no_question():
    setup('driftq')
    ui.driftComp.setChecked(True)
    ui.TDS_Ppos.setValue(10.0)  # the peak lies at 10.004 mm
    queue([export('dq.json', iPos1=9.99)])
    waiting = m.queue_waiting() and not calls
    ui.runButton.click()
    done = pump(idle, 30)
    text = scanlog()
    beam = {arg for _, dev, meth, arg in calls if meth == 'get_x'}  # the flip mount position at every peak-search read
    check('Run on a waiting Drift comp. queue: no Drift comp. question, the peak search runs with the beam passing, the queue ends',
          waiting and done and not questions and 'Peak search: Ppos 10.000 -> 10.004 mm' in text and beam == {1}
          and len(h5_files()) == 1 and 'Queue finished' in text,
          (waiting, done, questions, beam, [l for l in text.splitlines() if 'Peak' in l or 'Queue' in l]))


scenario('queue waits', queue_waits)
scenario('delete disabled', delete_disabled_during_scan)
scenario('stop while waiting', stop_while_waiting)
scenario('drift queue', drift_queue_no_question)


# ---- 3. Recipes and lock-in settings ----
def recipes_old_and_new():
    setup('recipes')
    m.lockin1 = Lockin(sens=20, tc=10, phase=12.34)
    m.refresh_lockin_settings('lockin1')
    p = json.loads(export('lk.json').read_text(encoding='utf-8'))
    check("export: the connected lock-in's sensitivity, time constant and phase, outside parameters; none for a disconnected one",
          p.get('lockin_settings') == {'lockin1': {'sensitivity': SENS[20], 'time_constant': TCS[10], 'phase_deg': 12.34}},
          p.get('lockin_settings'))
    # OPTP v5.0's own validator
    old = SRC.with_name('OPTP_system_iTC_v5.0.py')
    src0 = old.read_text(encoding='utf-8')
    ns0 = {'__file__': str(old), '__name__': 'v50_defs'}
    exec(compile(src0[:src0.index('\napp = QApplication()')], str(old), 'exec'), ns0)
    ui0 = ns0['uiLoader'].load(str(old.with_name('OPTP_iTC_main_v5.0.ui')))
    fake = types.SimpleNamespace(ui=ui0, SCAN_CONFIG_FIELDS=ns0['moSys'].SCAN_CONFIG_FIELDS)
    ns0['moSys']._init_scanMode_combobox(fake)
    try:
        ns0['moSys'].validate_scan_config(fake, p, str(CFG)); ok0 = True
    except Exception as e:
        ok0 = f'{e}'
    ui0.deleteLater()
    check('OPTP v5.0 loads a v5.1 recipe with a lock-in block (the block is ignored there)', ok0 is True, ok0)
    # a recipe as v5.0 saves it: no block, no lock-in command
    v50 = {**p, 'application_version': '5.0', 'parameters': {**p['parameters'], 'stage1Step1NO': 7}}
    v50.pop('lockin_settings')
    calls.clear(); warnings.clear()
    m.apply_scan_config(v50, str(CFG))
    check('a recipe as v5.0 saves it (no lock-in block) loads and sends nothing to the lock-in',
          ui.stage1Step1NO.value() == 7 and not [c for c in calls if c[1] == 'lockin1'] and not warnings, (calls[:3], warnings))


def lockin_settings():
    setup('lockin')
    m.lockin1 = Lockin(sens=20, tc=10, phase=12.34)
    m.refresh_lockin_settings('lockin1')
    p = json.loads(export('lk.json').read_text(encoding='utf-8'))
    ui.wait1.setValue(300)  # the recipe's 600 ms must arrive, and the new time constant must not recompute it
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
    ok = m.import_scan_config()
    check('a lock-in the recipe marks inactive is not changed (the import succeeds)',
          ok is True and not [c for c in calls if c[1] == 'lockin1'], (ok, calls[:3]))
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
    ui.runButton.click()
    pump(idle, 30)
    seq = [(meth, arg) for _, dev, meth, arg in calls if dev == 'lockin1' and meth in ('set_time_constant', 'snap')]
    first_b = seq.index(('set_time_constant', 9)) if ('set_time_constant', 9) in seq else -1
    check("a queue applies each file's lock-in settings at the start of its scan (TC 8 before scan 1, TC 9 before scan 2)",
          seq and seq[0] == ('set_time_constant', 8) and first_b > 1 and all(s == ('snap', None) for s in seq[1:first_b])
          and seq[first_b + 1:] and all(s == ('snap', None) for s in seq[first_b + 1:]), seq)


scenario('recipes', recipes_old_and_new)
scenario('lock-in settings', lockin_settings)
scenario('queue applies lock-in settings', queue_applies_lockin)


# ---- 4. as the PIStage v2.9 review fixes ----
def stale_timer():
    setup('stale')
    a, b = export('st_a.json'), export('st_b.json')
    queue([a, b])
    ui.runButton.click()
    between = pump(lambda: m._scan_queue_number == 1 and not m._scanning and len(m._scan_queue) == 1, 30)
    m.stopscan()  # Stop between the scans: the 1.1 s timer of scan 2 is still pending
    queue([a])  # another queue at once
    pump(lambda: m._scanning, 2.5)
    check('a queue stopped between scans and replaced at once: the new one still waits for Run (the old timer does not start it)',
          between and m.queue_waiting() and not m._scanning and len(h5_files()) == 1,
          (between, m.queue_waiting(), m._scanning, len(h5_files())))
    ui.deleteQueue.click()


def run_rechecks():
    setup('recheck')
    a = export('rc_a.json')
    m.stage2 = Stage1()
    b = export('rc_b.json', activeStage2=True)  # only the second file needs Stage2
    queue([a, b])
    m.stage2 = None  # disconnected while the queue waits
    ui.runButton.click()
    app.processEvents()
    check('Run checks the instruments of every file of the waiting queue again (Stage2, needed by file 2 only): a warning, '
          'it keeps waiting, nothing starts', any('rc_b.json' in w and 'Stage2' in w and 'still waits' in w for w in warnings)
          and m.queue_waiting() and not m._scanning and not fm_moves(), (warnings, m.queue_waiting(), calls[:2]))
    ui.deleteQueue.click()
    cali = CFG / 'cali_rc.csv'
    cali.write_text('Point_Idx,Stage1,Stage2,Stage3,Power,Stable\n0,0,0,0,1.0,1\n1,0,22.5,0,1.0,1\n', encoding='utf-8')
    queue([export('rc_c.json', pol_cali_mode=True, cali_file_path=str(cali))])  # queued with its calibration file present
    cali.unlink()  # then removed while the queue waits
    warnings.clear(); calls.clear()
    ui.runButton.click()
    app.processEvents()
    check('Run validates the waiting files again (a calibration file gone): a warning, it keeps waiting, nothing moves',
          any('Calibration file not found' in w and 'still waits' in w for w in warnings) and m.queue_waiting() and not fm_moves(),
          (warnings, m.queue_waiting(), calls[:2]))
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
    events = [(dev, arg) for _, dev, meth, arg in calls if dev in ('dialog', 'flipmount') and meth != 'position']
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


# ---- 5. beam safety ----
def never_ran_block():
    setup('neverran')
    path = export('nr.json', fmPassCh=ui.fmPassCh.itemText(1))  # the files pass on CH2: Block = position 1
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
          and any('Pass channel was set to' in w and 'beam was blocked' in w for w in warnings) and 'Pass channel was set to' in stop[-1],
          (ui.fmPassCh.currentIndex(), m._status_beam, first_fm, warnings, stop[-1:]))
    m.__dict__.pop('apply_scan_config', None)

    setup('neverran2')
    queue([export('nr2.json')])  # AutoBlock on in the files
    ui.AutoBlock.setChecked(False)  # but off in the window
    m.flipmount.pos = 1  # passing
    calls.clear()
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    check('first queued scan cannot start, AutoBlock off in the window but on in the files: the beam is blocked',
          fm_moves() == [2] and m.flipmount.pos == 2, (fm_moves(), m.flipmount.pos))


def stop_during_pass():
    setup('passstop')
    m.flipmount = FlipMount(pos=2, slow={1: 0.6})  # the mount takes 0.6 s to open
    ui.runButton.click()
    moving = pump(lambda: 1 in fm_moves(), 5)
    ui.stopButton.click()  # the program's Stop, its question answered Yes
    pump(idle, 10)
    block = last_block()
    check('Stop pressed while the mount opens: no data file, no stage move, the beam blocked again, "Scan stopped by user"',
          moving and not h5_files() and not stage_moves() and m.flipmount.pos == 2 and fm_moves() == [1, 2]
          and 'Scan stopped by user' in block, (moving, [p.name for p in h5_files()], len(stage_moves()), fm_moves(), block[-500:]))


def stop_during_pass_drift():
    setup('passstopdc')
    ui.driftComp.setChecked(True)
    ui.TDS_Ppos.setValue(10.0)
    m.flipmount = FlipMount(pos=2, slow={1: 0.6})
    ui.runButton.click()  # the Drift comp. question answered Yes
    moving = pump(lambda: 1 in fm_moves(), 5)
    ui.stopButton.click()
    pump(idle, 10)
    searches = [c for c in calls if c[2] == 'get_x']
    check('Drift comp. on, Stop pressed while the mount opens: no move to the start positions, no peak search, no data file',
          moving and not stage_moves() and not searches and not h5_files() and m.flipmount.pos == 2,
          (moving, len(stage_moves()), len(searches), [p.name for p in h5_files()], fm_moves()))


def stop_during_reference_block():
    setup('refstop')
    ui.fmRefBlock.setChecked(True)  # the Block replaces the Pass (no temperature scan: before the measurement)
    m.flipmount = FlipMount(pos=2, slow={2: 0.6})  # the Ref. Block's move takes 0.6 s
    try:
        ui.runButton.click()  # the Ref. Block question answered Yes
        moving = pump(lambda: 2 in fm_moves(), 5)
        ui.stopButton.click()
        pump(idle, 10)
    finally:
        ui.fmRefBlock.setChecked(False)
    check('Ref. Block: Stop pressed during its Block: no data file, no stage move, "Scan stopped by user"',
          moving and not h5_files() and not stage_moves() and m.flipmount.pos == 2 and 'Scan stopped by user' in last_block(),
          (moving, [p.name for p in h5_files()], len(stage_moves()), fm_moves()))


class StabilizedAtOnce:
    """Stand-in for the iTC stabilization thread: the temperature is reached at once."""
    stab_success = True

    def wait(self, *args):
        return True

    def isRunning(self):
        return False

    def request_stop(self):
        pass


def stop_during_pass_temperature():
    """Already so in v5.0: in a temperature scan the beam settle wait checks Stop before it waits."""
    setup('passstopT')
    ui.beamSettle.setValue(1)  # a 1 min beam settle wait would follow the Pass ('Soak -> Pass')
    m.flipmount = FlipMount(pos=2, slow={1: 0.6})
    m.mercuryiTC = object()
    m.tp_manager.temp_sequence = [300.0]
    m.tp_manager.update_list_widget()
    m.iTC_goto_targetT = lambda target_T, update_ui=True: (setattr(m, 'itc_stab_thread', StabilizedAtOnce()), True)[1]
    m.setup_pid_mode = lambda checked: True
    for box in ('activeiTC', 'ScanT'):
        getattr(ui, box).setChecked(True)
    try:
        ui.runButton.click()
        moving = pump(lambda: 1 in fm_moves(), 5)
        ui.stopButton.click()
        pump(idle, 10)
    finally:
        for name in ('iTC_goto_targetT', 'setup_pid_mode'):
            m.__dict__.pop(name, None)
        m.mercuryiTC, m.itc_stab_thread = None, None
        m.tp_manager.temp_sequence = []
        m.tp_manager.update_list_widget()
        for box in ('activeiTC', 'ScanT'):
            getattr(ui, box).setChecked(False)
        ui.beamSettle.setValue(0)
    block = last_block()
    check("(as v5.0) temperature point, 'Soak -> Pass', Stop pressed while the mount opens: no beam settle wait, no data "
          "file, no stage move", moving and 'Beam settle: waiting' not in block and not h5_files() and not stage_moves()
          and fm_moves() == [2, 1, 2] and 'Scan stopped by user' in block,
          (moving, [p.name for p in h5_files()], len(stage_moves()), fm_moves(), block[-400:]))


def slow_stop_line(text, real=None):
    if 'Queue stopped' in text:
        time.sleep(1.0)  # a slow disk: the queue's stop line takes 1 s to write
    real(text)


def stop_during_pass_queued():
    for name, stop in (('passstopq', lambda: ui.stopButton.click()), ('passexitq', lambda: m.exitApp())):
        setup(name)
        m.flipmount = FlipMount(pos=2, slow={1: 0.4})  # the mount takes 0.4 s to open
        queue([export(f'{name}.json')])
        real_append = m.append_scan_log
        m.append_scan_log = lambda text, real=real_append: slow_stop_line(text, real)  # also the worker's lines (runScan connects it)
        closed = []
        m.closeInstruments = lambda only_active=True: closed.append(only_active)
        real_quit = QApplication.quit
        QApplication.quit = staticmethod(lambda: None)
        exit_print = []  # the scan's stop flag when Exit prints its first Live Process line (a write to the file)
        ns['print'] = lambda *args, **kwargs: (exit_print.append(bool(getattr(m.scan_Thread, 'stop_flag', False)))
                                               if args and str(args[0]).startswith('Closing all instruments') else None)
        try:
            ui.runButton.click()
            moving = pump(lambda: 1 in fm_moves(), 5)
            stop()
            pump(idle, 10)
        finally:
            ns['print'] = lambda *args, **kwargs: None
            QApplication.quit = real_quit
            m.__dict__.pop('append_scan_log', None)
            m.__dict__.pop('closeInstruments', None)
            if name == 'passexitq':  # Exit ran with the quit replaced: the window goes on (also on versions without _exit_state)
                m._exit_state = ''
                ui.setEnabled(True)
        how = 'Stop' if name == 'passstopq' else 'Exit'
        check(f'queued scan, {how} while the mount opens and its queue stop line slow to write (1 s): no data file, '
              'no stage move, the beam blocked again' + ('; the stop flag was set before Exit\'s first Live Process line'
                                                         if how == 'Exit' else ''),
              moving and not h5_files() and not stage_moves() and m.flipmount.pos == 2
              and (how == 'Stop' or exit_print == [True]),
              (moving, [p.name for p in h5_files()], len(stage_moves()), fm_moves(), exit_print))


def stop_line_without_scan():
    setup('nolog')
    m._scan_log_path = None  # as in a session that has not run a scan yet
    queue([export('nl.json')])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    files = sorted((TMP / 'nolog').glob('ScanLog_*.txt'))
    text = files[0].read_text(encoding='utf-8') if files else ''
    check("a queue stopped before any scan of the session: its stop line is in the day's ScanLog file",
          len(files) == 1 and 'Queue stopped at scan 1/1' in text and 'Queue stopped at scan 1/1' in ui.scanLogText.toPlainText(),
          ([p.name for p in files], text[-300:]))
    m.__dict__.pop('apply_scan_config', None)
    SCEN[0] = 'nolog_other'
    m.setup_data_folder()  # another save folder before the next queue
    queue([export('nl2.json')])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    other = sorted((TMP / 'nolog_other').glob('ScanLog_*.txt'))
    text2 = other[0].read_text(encoding='utf-8') if other else ''
    check("again after the save folder changed: the stop line goes to the new folder's ScanLog file, not the first one",
          len(other) == 1 and 'Queue stopped at scan 1/1' in text2 and files and files[0].read_text(encoding='utf-8').count('Queue stopped') == 1,
          ([p.name for p in other], text2[-200:]))


def stale_timer_cancelled():
    setup('timer')
    a1, a2, b1, b2 = (export(f't_{n}.json') for n in ('a1', 'a2', 'b1', 'b2'))
    ends, real_end = [], m.on_scan_thread_finished  # connected per scan in runScan, so this wrapper is used
    m.on_scan_thread_finished = lambda: (ends.append(time.monotonic()), real_end())[1]
    queue([a1, a2])
    ui.runButton.click()
    between = pump(lambda: m._scan_queue_number == 1 and not m._scanning and len(m._scan_queue) == 1, 30)
    m.stopscan()  # Stop between the scans: the 1.1 s timer of scan 2 is pending
    starts, real_run = [], m.runScan
    m.runScan = lambda: (starts.append(time.monotonic()), real_run())[1]
    queue([b1, b2])  # a new queue at once, started with Run (on v5.0 it starts at once)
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
    a, b = export('rt_a.json'), export('rt_b.json')
    queue([a])
    real_modal = QApplication.activeModalWidget
    QApplication.activeModalWidget = staticmethod(lambda: ui)  # a dialog is open when Run starts the queue: retried
    try:
        ui.runButton.click()
        retry_due = bool(getattr(getattr(m, '_queue_timer', None), 'isActive', lambda: False)())
        ui.deleteQueue.click()  # the queue is deleted
        queue([b])  # and another one queued at once
    finally:
        QApplication.activeModalWidget = real_modal
    started = pump(lambda: m._scanning, 1.0)
    check("Run retried while a dialog is open (the retry is due), the queue deleted and another queued: the new one still "
          "waits for Run", retry_due and not started and m.queue_waiting() and not h5_files(),
          (retry_due, started, m.queue_waiting(), [p.name for p in h5_files()]))
    ui.deleteQueue.click()
    setup('retry1')
    queue([export('rt_d.json')])
    starts, real_run = [], m.runScan
    m.runScan = lambda: (starts.append(time.monotonic()), real_run())[1]
    QApplication.activeModalWidget = staticmethod(lambda: ui)
    try:
        ui.runButton.click()  # retried while the dialog is open
        pump(lambda: False, 0.5)
        held = not starts
    finally:
        QApplication.activeModalWidget = real_modal
    done = pump(lambda: starts and idle(), 10)  # the dialog has gone: the retry starts the queue
    m.__dict__.pop('runScan', None)
    check('Run while a dialog is open: the queue waits while the dialog is open, then starts once and runs to its end',
          held and done and len(starts) == 1 and len(h5_files()) == 1 and 'Queue finished' in scanlog(),
          (held, done, len(starts), [p.name for p in h5_files()]))
    setup('retry2')
    cali = CFG / 'cali_rt.csv'
    cali.write_text('Point_Idx,Stage1,Stage2,Stage3,Power,Stable\n0,0,0,0,1.0,1\n1,0,22.5,0,1.0,1\n', encoding='utf-8')
    queue([export('rt_c.json', pol_cali_mode=True, cali_file_path=str(cali))])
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


def plan_refused_before_worker():
    """Already so in v5.0: OPTP checks the plan in runScan, before the worker starts."""
    setup('plan')
    m.stage1 = Stage1(limits=(500.0, 600.0))  # the planned positions (from 10 mm) are outside the travel
    ui.runButton.click()
    pump(idle, 5)
    check('(as v5.0) a plan outside the travel is refused by runScan before the worker starts: no beam move, no data file, '
          'the "Invalid scan plan" warning', not fm_moves() and not h5_files() and (m.scan_Thread is None or not m.scan_Thread.isRunning())
          and any('invalid scan plan' in w and 'do not fit the stage travel' in w for w in warnings),
          (fm_moves(), [p.name for p in h5_files()], warnings))


def drift_plan_after_block():
    """Already so in v5.0: the drift-compensated plan needs the peak search, which needs the beam; its travel error is
    raised in the worker and reported after the end Block."""
    setup('driftplan')
    ui.driftComp.setChecked(True)
    ui.TDS_Ppos.setValue(10.0)  # the peak lies at 10.004 mm: iPos1 10.009 becomes 10.013
    ui.iPos1.setValue(10.009)
    ui.stage1Step1NO.setValue(5)  # 10.009 .. 10.013 fits the travel up to 10.016; 10.013 .. 10.017 does not
    # the stage refuses moves outside its travel; the peak search (9.985 .. 10.015 mm) fits it
    m.stage1 = Stage1(limits=(0.0, 10.016), enforce=True)
    m.flipmount = FlipMount(pos=2, slow={2: 0.4}, stuck={2})  # the end Block takes 0.4 s and fails
    ui.runButton.click()
    pump(idle, 15)
    block = last_block()
    i_pass, i_peak = block.find('Beam PASS'), block.find('Peak search: Ppos 10.000 -> 10.004 mm')
    i_fail, i_err = block.find('Beam BLOCK FAILED'), block.find('Scan error')
    check('(as v5.0) the drift-compensated plan outside the travel: checked after the Pass and the peak search, reported '
          'after the end Block (its failure before "Scan error", "beam NOT blocked" in the mail), no data file',
          0 <= i_pass < i_peak < i_fail < i_err and 'do not fit the stage travel' in block and len(mails) == 1
          and 'beam NOT blocked' in mails[0] and not h5_files(), (i_pass, i_peak, i_fail, i_err, mails, block[-700:]))


scenario('queue never ran', never_ran_block)
scenario('stop during pass', stop_during_pass)
scenario('stop during pass, drift comp.', stop_during_pass_drift)
scenario('stop during the Ref. Block', stop_during_reference_block)
scenario('stop during pass, temperature', stop_during_pass_temperature)
scenario('stop during pass, queued', stop_during_pass_queued)
scenario('stop line without scan', stop_line_without_scan)
scenario('stale timer cancelled', stale_timer_cancelled)
scenario('retry after delete', retry_after_delete)
scenario('plan refused before the worker', plan_refused_before_worker)
scenario('drift plan after the end Block', drift_plan_after_block)


# ---- 6. the window's X goes through Exit (last: the program quits at its end) ----
def close_asks_exit():
    setup('close', stage_delay=0.05, points=200)  # 10 s, so the scan still runs under load; Stop ends it early
    closed, quit_signal = [], []
    # when the instruments close: only_active, whether the scan worker still runs, the flip mount position
    m.closeInstruments = lambda only_active=True: closed.append((only_active, m.scan_Thread.isRunning(), m.flipmount.pos))
    app.aboutToQuit.connect(lambda: quit_signal.append(ui.isVisible()))
    ui.runButton.click()
    running = pump(lambda: m._scanning and bool(stage_moves()), 5)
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
    check('X, Yes, in a real event loop: the scan stops and the beam is blocked, then the instruments close (all of them; '
          'the worker has ended and the mount is at Block by then), a second X while Exit waits is ignored (one question), '
          'aboutToQuit comes and the event loop ends',
          code == 0 and closed == [(False, False, 2)] and not m.scan_Thread.isRunning() and m.flipmount.pos == 2 and again
          and len(questions) == 1 and quit_signal, (code, closed, m.scan_Thread.isRunning(), m.flipmount.pos, again, questions, quit_signal))
    # app.quit() sends a close event only to windows on screen (Qt 6.11; none to this one, shown off screen): send it
    ui.close()
    check('the close that app.quit() sends to the window passes: the window closes, no other question',
          not ui.isVisible() and len(questions) == 1, (ui.isVisible(), questions))


scenario('close asks exit', close_asks_exit)

m._exit_state = 'quitting'  # nothing below may ask the Exit question
try:
    m.stop_console_mirror()
except Exception:
    pass
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
os._exit(0 if all(results) else 1)
