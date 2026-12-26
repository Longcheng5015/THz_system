"""THz Emission PIStage v2.9, with the real scan worker and fake instruments that record every call.

1. Static: version strings; every self.ui name exists; Del. Queue in the Scan Queue box; 'Soak after pass (s)' in
   PM config (0 .. 3600 s, default 0); the PM config / Notify tabs inside a 'Settings' group box; the phase boxes
   have arrows of 1 deg (as OPTP v5.0); texts fit (native platform, real fonts).
2. Queue Conf. no longer starts at once: the queue waits for Run (title 'waiting for Run', nothing moves); a second
   Queue Conf. is refused while one waits; Del. Queue deletes it; Run starts it and it runs to its end; Del. Queue
   clears the list of an ended queue; Del. Queue is disabled during a queued scan; Stop with a queue waiting only
   deletes it (no ScanLog line, no mail).
3. Soak after pass: Pass -> 'Beam soak: waiting N s' -> 'Beam soak complete' -> data file and first read, at least
   N s after the Pass; 0 s waits nothing; a Ref. Block scan does not soak; Stop during the soak ends the scan at
   once (no data file, beam blocked); the ScanLog header names the soak; the wait runs in steps of 5 s.
4. Recipes: the soak is written only when not 0; a recipe without it (as v2.8 saves them) loads with 0 s; PIStage
   v2.8's own validator accepts a v2.9 export with soak 0 and a lock-in block. Lock-in settings (sensitivity, time
   constant, phase) of each connected lock-in are exported outside 'parameters'; on import they are sent to each
   active connected lock-in and read back (wait boxes keep the recipe's values); an inactive lock-in is skipped, a
   disconnected one gets a warning, an invalid block is refused, a readback that differs is an error; a queue
   applies each file's settings at the start of its scan.
5. Phase arrows: a step sends the phase at once and reads it back; typing sends nothing until Enter.
6. Review fixes (Codex round 1): a queue stopped between scans and replaced within 1.1 s does not start the new
   one without Run; Run validates the waiting files and checks their instruments again; a lock-in readback failure
   in the first queued scan blocks the beam before its warning (no readback dialog); a disconnected lock-in is named also when another
   fails; a failed lock-in command still reads the lock-in back; the phase is compared at 0.01 deg (wrapped at
   +-180 deg as the SR830 does) and a recipe phase needs 2 decimals; the Pass channel note comes also when the
   lock-in settings fail.

    python OPTP_System/tests/test_thz_v29.py [path to the GUI .py, default THz Emission PIStage v2.9]

No hardware, no mail. Native platform with the window off screen. QSettings and data go to a temporary folder.
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
if importlib.util.find_spec('pipython') is None:  # PIStage imports the PI driver: import-only stand-in
    pi = types.ModuleType('pipython')
    pi.GCSDevice, pi.GCSError = object, type('GCSError', (Exception,), {})
    pi.pitools = types.ModuleType('pipython.pitools')
    pi.pitools.waitonreferencing = lambda *args, **kwargs: None
    sys.modules['pipython'], sys.modules['pipython.pitools'] = pi, pi.pitools

ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
       else ROOT / 'THz_emission_system/THz_emission_system_PIStage_v2.9.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_v29_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QFileDialog, QGroupBox, QMessageBox

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_v29_'))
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
warnings, questions, ANSWER = [], [], [QMessageBox.Yes]
QMessageBox.warning = staticmethod(lambda *args, **kwargs: warnings.append(args[2]))
QMessageBox.question = staticmethod(lambda *args, **kwargs: (questions.append(args[2]), ANSWER[0])[1])
infos = []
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
    def __init__(self, delay=0.0):
        self.pos, self.delay = 10.0, delay

    def move_to(self, target):
        log('stage1', 'move_to', target)
        time.sleep(self.delay)
        self.pos = target
        return target

    def position(self):
        return self.pos

    def travel_limits(self):
        return 0.0, 1000.0


class Axis:
    def __init__(self, name, low, high):
        self.name, self.low, self.high, self.pos = name, low, high, low

    def resolve_target(self, target):
        return target % 360 if self.high - self.low == 360 else target

    def move_to(self, target):
        log(self.name, 'move_to', target)
        self.pos = self.resolve_target(target)

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.low, self.high


class Lockin:
    """SR830-like: settings by index, phase in degrees (shown within +-180); ignore_sets: commands are taken but not
    applied; fail: the name of a method that raises; phase_error: added to a phase that is set."""
    def __init__(self, name='lockin1', sens=23, tc=8, phase=0.0, ignore_sets=False, fail=None, phase_error=0.0):
        self.name, self.sens, self.tc, self.phase, self.ignore = name, sens, tc, phase, ignore_sets
        self.fail, self.phase_error = fail, phase_error

    def snap(self, *params):
        log(self.name, 'snap')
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
    """Positions 1 and 2 (CH1 passes)."""
    def __init__(self):
        self.pos = 2

    def move_to(self, target):
        log('flipmount', 'move_to', target)
        self.pos = target

    def position(self):
        return self.pos


def fake_order(entries):
    return list(range(len(entries)))


m.ask_queue_order = fake_order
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
    ui.fmPassCh.setCurrentIndex(0)
    ui.fmRefBlock.setChecked(ref_block)
    ui.wait1.setValue(0)
    ui.wait2.setValue(0)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.stage1Step1.setValue(1)
    ui.stage1Step1NO.setValue(points)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.beamSoak.setValue(soak)
    m.cali_table = None
    m.stage1, m.stage2, m.rotary1, m.rotary2, m.rotary3 = Stage1(stage_delay), None, None, None, None
    m.lockin1, m.lockin2 = Lockin(), None
    m.refresh_lockin_settings('lockin1')  # the boxes show this fake's settings, not the previous scenario's
    m.flipmount = FlipMount()
    m.powermeter = m.mercuryiTC = None
    m.is_custom_save_path = False
    m.update_lockin_controls()
    calls.clear(); warnings.clear(); questions.clear(); mails.clear(); infos.clear()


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


def h5_files():
    return sorted((TMP / SCEN[0]).glob('*.h5'))


def queue(paths):
    QFileDialog.getOpenFileNames = staticmethod(lambda *args, **kwargs: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)


def scenario(title, body):
    try:
        body()
    except Exception as e:
        import traceback
        check(f'{title}: runs', False, f'{type(e).__name__}: {e} {traceback.format_exc()[-600:]}')
    finally:
        pump(idle, 30)
        restore_dialogs()


DIALOGS = {name: getattr(QFileDialog, name) for name in ('getOpenFileName', 'getOpenFileNames')}


def restore_dialogs():
    for name, real in DIALOGS.items():
        setattr(QFileDialog, name, real)


SENS = ns['SR830'].get_sensitivity_labels()
TCS = ns['SR830'].get_time_constant_labels()


# ---- 1. static ----
def static_checks():
    version = SRC.stem.split('_')[-1]
    check(f'window title names {version}', version in ui.windowTitle(), ui.windowTitle())
    payload = m.collect_scan_config()
    check(f"export application_version is {version[1:]}", payload['application_version'] == version[1:], payload['application_version'])
    names = set(re.findall(r'self\.ui\.(\w+)', source)) - {'findChildren', 'findChild', 'grab', 'setEnabled', 'close', 'show',
                                                           'width', 'height', 'resize', 'setAttribute', 'statusBar', 'style'}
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
    check("the PM config / Notify tabs sit in a group box titled 'Settings' (like ScanLog and Scan Queue)",
          isinstance(group, QGroupBox) and group.title() == 'Settings' and group.isAncestorOf(ui.configTabs)
          and ui.configTabs.currentIndex() == 0, (type(group).__name__, group.title(), ui.configTabs.currentIndex()))
    for n in (1, 2):
        box = getattr(ui, f'phase{n}')
        check(f'phase{n}: arrows of 1 deg as OPTP v5.0, 2 decimals, typing applies only on Enter',
              box.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.UpDownArrows and box.singleStep() == 1.0
              and box.decimals() == 2 and not box.keyboardTracking(),
              (box.buttonSymbols(), box.singleStep(), box.keyboardTracking()))
    # The arrows must not widen the left half (both Lock-in boxes sit side by side there): v2.8's Scan page size hint
    # was 826 px (lab PC, windows11 style); the phase box takes its width from its minimum, the buttons give some.
    page = ui.tabWidget.widget(0).sizeHint().width()
    check(f'the left half is not wider than in v2.8 (Scan page size hint {page} <= 826 px)', page <= 826, page)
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
            buttons = [(b.width(), b.fontMetrics().horizontalAdvance(b.text()) + 12) for b in (getattr(ui, f'autoZero{n}'), getattr(ui, f'realtimeDisp{n}'))]
            check(f'Lock-in {n} row at window width {ui.width()}: reading box {reading.width()} >= {need_r} px, phase edit '
                  f'{phase.lineEdit().width()} >= {need_p} px, Auto Zero / Realtime fit their text {buttons}',
                  reading.width() >= need_r and phase.lineEdit().width() >= need_p and all(w >= need for w, need in buttons),
                  (reading.width(), phase.lineEdit().width(), buttons))
        getattr(ui, 'phase1').clear(); getattr(ui, 'phase2').clear()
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
    check('after Queue Conf. nothing runs: no scan, no move, the box says "waiting for Run"',
          not m._scanning and not calls and m.queue_waiting() and len(rows) == 3 and 'waiting for Run' in rows[0], (m._scanning, calls[:3], rows))
    check('the status bar says to press Run', 'press Run' in ui.statusbar.currentMessage(), ui.statusbar.currentMessage())
    queue([a, b])
    check('a second Queue Conf. is refused while one waits (Run or Del. Queue)', any('already waiting' in w for w in warnings), warnings)
    warnings.clear()
    ui.deleteQueue.click()
    check('Del. Queue deletes the waiting queue (empty box, no queue)', not m._scan_queue_total and ui.queueList.count() == 0 and not m.queue_waiting(),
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
    check('ScanLog: Pass -> soak waiting 2 s -> soak complete -> data file', all(x >= 0 for x in order) and order == sorted(order), order)
    t_pass = next(t for t, dev, meth, arg in calls if dev == 'flipmount' and arg == 1)
    t_read = next(t for t, dev, meth, arg in calls if meth == 'snap')
    check(f'first lock-in read {t_read - t_pass:.2f} s after the Pass (>= 2 s)', t_read - t_pass >= 1.95, t_read - t_pass)
    check('ScanLog header names the soak', 'soak 2 s after pass' in text, text[-800:])


def soak_zero_and_ref():
    setup('soak0', soak=0)
    queue([export('s0.json')])
    ui.runButton.click()
    pump(idle, 30)
    check('soak 0 s: no soak line', 'Beam soak' not in scanlog()[scanlog().rfind('Queue scan'):])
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
        m._sleep_unless_stopped, m.scan_log_event = real_sleep, real_event


scenario('soak order', soak_order)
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
    v28 = {**p0, 'application_version': '2.8', 'parameters': {**p0['parameters'], 'stage1Step1NO': 400}}
    v28.pop('lockin_settings', None)  # as v2.8 saves a recipe: no soak field, no lock-in block
    ui.beamSoak.setValue(15)
    m.apply_scan_config(v28, str(CFG))
    check('a recipe as v2.8 saves it (no soak field) loads with soak 0 s', ui.beamSoak.value() == 0 and ui.stage1Step1NO.value() == 400,
          (ui.beamSoak.value(), ui.stage1Step1NO.value()))
    # PIStage v2.8's own validator
    old = SRC.with_name('THz_emission_system_PIStage_v2.8.py')
    src8 = old.read_text(encoding='utf-8')
    ns8 = {'__file__': str(old), '__name__': 'v28_defs'}
    exec(compile(src8[:src8.index('\napp = QApplication()')], str(old), 'exec'), ns8)
    loader = ns8['uiLoader']
    ui8 = loader.load(str(old.with_suffix('.ui')))
    fake = types.SimpleNamespace(ui=ui8, SCAN_CONFIG_FIELDS=ns8['moSys'].SCAN_CONFIG_FIELDS)
    ns8['moSys']._init_scanMode_combobox(fake)
    p0['lockin_settings'] = {'lockin1': {'sensitivity': SENS[20], 'time_constant': TCS[10], 'phase_deg': 12.5}}
    try:
        ns8['moSys'].validate_scan_config(fake, p0, str(CFG)); ok8 = True
    except Exception as e:
        ok8 = f'{e}'
    try:
        ns8['moSys'].validate_scan_config(fake, p30, str(CFG)); refused30 = False
    except Exception:
        refused30 = True
    check('PIStage v2.8 loads a v2.9 recipe with soak 0 s and a lock-in block (the block is ignored there)', ok8 is True, ok8)
    check('PIStage v2.8 refuses a recipe with soak 30 s (unknown field), as expected', refused30)
    ui8.deleteLater()


def lockin_settings():
    setup('lockin')
    m.lockin1 = Lockin(sens=20, tc=10, phase=12.34)
    m.refresh_lockin_settings('lockin1')
    m.update_lockin_controls()
    p = json.loads(export('lk.json').read_text(encoding='utf-8'))
    check('export: the connected lock-in\'s sensitivity, time constant and phase, outside parameters; none for a disconnected one',
          p.get('lockin_settings') == {'lockin1': {'sensitivity': SENS[20], 'time_constant': TCS[10], 'phase_deg': 12.34}},
          p.get('lockin_settings'))
    # import different settings into a lock-in that reads back what it got
    ui.wait1.setValue(600)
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
    # inactive lock-in: skipped
    p['parameters']['activeLockin1'] = False
    p['parameters']['activeStage1'] = True
    path.write_text(json.dumps(p), encoding='utf-8'); calls.clear()
    m.import_scan_config()
    check('a lock-in the recipe marks inactive is not changed', not [c for c in calls if c[1] == 'lockin1'], calls[:3])
    # disconnected lock-in: warning
    p['parameters']['activeLockin1'] = True
    path.write_text(json.dumps(p), encoding='utf-8')
    saved, m.lockin1 = m.lockin1, None
    warnings.clear()
    m.import_scan_config()
    check('a disconnected active lock-in: warning that its settings were not applied', any('not applied' in w for w in warnings), warnings)
    m.lockin1 = saved
    # invalid block: refused, nothing sent
    bad = dict(p); bad['lockin_settings'] = {'lockin1': {'sensitivity': '7 V'}}
    path.write_text(json.dumps(bad), encoding='utf-8'); calls.clear(); warnings.clear()
    refused = m.import_scan_config() is False
    check('an invalid lock-in block is refused and nothing is sent', refused and not [c for c in calls if c[1] == 'lockin1'] and warnings, (refused, warnings))
    # readback differs
    m.lockin1 = Lockin(sens=20, tc=10, phase=0.0, ignore_sets=True)
    path.write_text(json.dumps(p), encoding='utf-8'); warnings.clear()
    failed = m.import_scan_config() is False
    check('a lock-in that does not take the settings: the import reports it', failed and any('did not take' in w for w in warnings), (failed, warnings))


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
    check('a queue applies each file\'s lock-in settings at the start of its scan (TC 8 before scan 1, TC 9 before scan 2)',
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


# ---- 6. Review fixes (Codex round 1) ----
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
    check('a queue stopped between scans and replaced at once: the new one still waits for Run (the old timer does not start it)',
          between and m.queue_waiting() and not m._scanning and len(h5_files()) == 1, (between, m.queue_waiting(), m._scanning, len(h5_files())))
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
          and m.queue_waiting() and not m._scanning and not calls, (warnings, m.queue_waiting(), calls[:2]))
    ui.deleteQueue.click()
    cali = CFG / 'cali_rc.csv'
    cali.write_text('Point_Idx,Stage1,Stage2,Stage3,Power,Stable\n0,0,0,0,1.0,1\n1,0,22.5,0,1.0,1\n', encoding='utf-8')
    queue([export('rc_c.json', pol_cali_mode=True, cali_file_path=str(cali))])  # queued with its calibration file present
    cali.unlink()  # then removed while the queue waits
    warnings.clear()
    ui.runButton.click()
    app.processEvents()
    check('Run validates the waiting files again (a calibration file gone): a warning, it keeps waiting, nothing moves',
          any('Calibration file not found' in w and 'still waits' in w for w in warnings) and m.queue_waiting() and not calls,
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
    events = [(dev, arg) for _, dev, meth, arg in calls if dev in ('dialog', 'flipmount')]
    first_dialog = next((i for i, (dev, _) in enumerate(events) if dev == 'dialog'), -1)
    check('a lock-in readback failure at the first queued scan: no readback dialog, the beam is blocked before the one warning that names it',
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
          failed and len(warnings) == 1 and 'Lock-in 2 did not take' in warnings[0] and 'Lock-in 1 not connected' in warnings[0], (failed, warnings))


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
    results_ = []
    for label, phase, lockin in (('0.01 deg off', 12.34, Lockin(phase_error=0.01)), ('3 decimals', 12.345, Lockin()),
                                 ('200 deg, read back as -160', 200.0, Lockin())):
        m.lockin1 = lockin
        path.write_text(json.dumps({**base, 'lockin_settings': {'lockin1': {'phase_deg': phase}}}), encoding='utf-8')
        calls.clear(); warnings.clear()
        ok = m.import_scan_config()
        results_.append((label, ok, [arg for _, dev, meth, arg in calls if meth == 'set_phase'], lockin.phase, warnings[:1]))
    (_, ok1, _, _, w1), (_, ok2, sent2, _, w2), (_, ok3, _, ph3, w3) = results_
    check('phase: a readback 0.01 deg off is an error; a recipe phase with 3 decimals is refused (nothing sent); '
          '200 deg is taken (the lock-in shows -160)',
          ok1 is False and 'phase' in w1[0] and ok2 is False and not sent2 and ok3 is True and abs(ph3 + 160) < 1e-9 and not w3, results_)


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

m.stop_console_mirror()
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
