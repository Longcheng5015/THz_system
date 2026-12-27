"""THz Emission PIStage v3.0: the beam-safety fixes, with the real scan worker and fake instruments that record every call.

1. Static: version strings; every self.ui name exists.
2. A queue that stops before its first scan blocks the beam with the AutoBlock and Pass channel of its files, not of
   the window (the window on CH1 would "block" with the files' Pass position; the window with AutoBlock off would not
   block at all); the window then shows the files' Pass channel and the beam blocked, and the warning says so.
3. The window's X goes through Exit: during a scan the window stays and one Exit question comes for two clicks (No:
   the scan goes on); Exit button, Yes, X while Exit waits: no second question (the exit cancelled at the wait: the
   window stays, the scan still stops); X, Yes, in a real event loop with the real app.quit(): the scan stops and blocks the beam, the
   instruments close, a second X while Exit waits for the scan is ignored, aboutToQuit comes and the event loop ends;
   then the close that app.quit() sends to a window on screen passes.
4. A scan plan outside the travel is rejected before the Pass: no move to Pass, no soak, no data file.
5. A rejected plan is reported after the end Block: the failed Block is in the ScanLog before "Scan error", and the
   mail result says the beam was NOT blocked.
6. Stop pressed while the mount opens: no data file, no stage move, the beam blocked again; also in a queue whose
   stop line takes 1 s to write, and for Exit.
7. A queue stopped before any scan of the session writes its stop line to the day's ScanLog file, also again after
   the save folder changed (the new folder's file).
8. The 1.1 s timer of a queue stopped between scans does not start a new queue's next scan early (its first scan
   ended while the old timer was still due); Run's start retried while a dialog is open does not start a queue that
   replaced the deleted one, nor the queue after a second Run found a calibration file gone.

    python OPTP_System/tests/test_thz_v30.py [path to the GUI .py, default THz Emission PIStage v3.0]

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
       else ROOT / 'THz_emission_system/THz_emission_system_PIStage_v3.0.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_v30_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_v30_'))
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
QMessageBox.information = staticmethod(lambda *args, **kwargs: None)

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
    def __init__(self, delay=0.0, limits=(0.0, 1000.0)):
        self.pos, self.delay, self.limits = 10.0, delay, limits

    def move_to(self, target):
        log('stage1', 'move_to', target)
        time.sleep(self.delay)
        self.pos = target
        return target

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.limits


class Lockin:
    def __init__(self, name='lockin1'):
        self.name, self.sens, self.tc, self.phase = name, 23, 8, 0.0

    def snap(self, *params):
        log(self.name, 'snap')
        return [1.0, -1.0][:len(params)]

    def get_sensitivity_index(self):
        return self.sens

    def get_time_constant_index(self):
        return self.tc

    def get_phase(self):
        return self.phase


class FlipMount:
    """Positions 1 and 2. slow: seconds a move to that position takes; stuck: positions it never reaches."""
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


m.ask_queue_order = lambda entries: list(range(len(entries)))
CFG = TMP / 'configs'
CFG.mkdir()


def setup(name, soak=0, stage_delay=0.0, points=3):
    SCEN[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    for box in ('activeStage2', 'activeRot1', 'activeRot2', 'activeRot3', 'activeLockin2', 'activeiTC', 'ScanT',
                'activePowerMeter', 'pmRecord', 'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2',
                'fmRefBlock'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)  # CH1 passes: Pass = position 1, Block = position 2
    ui.wait1.setValue(0)
    ui.wait2.setValue(0)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.iPos1.setValue(5.0)
    ui.stage1Step1.setValue(1)
    ui.stage1Step1NO.setValue(points)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.beamSoak.setValue(soak)
    m.cali_table = None
    m.stage1, m.stage2, m.rotary1, m.rotary2, m.rotary3 = Stage1(stage_delay), None, None, None, None
    m.lockin1, m.lockin2 = Lockin(), None
    m.refresh_lockin_settings('lockin1')
    m.flipmount = FlipMount()
    m.powermeter = m.mercuryiTC = None
    m.is_custom_save_path = False
    m.setup_data_folder()
    m.update_lockin_controls()
    calls.clear(); warnings.clear(); questions.clear(); mails.clear()


def export(name, **changes):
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


def queue(paths):
    QFileDialog.getOpenFileNames = staticmethod(lambda *args, **kwargs: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    for _ in range(20):
        app.processEvents()
        time.sleep(0.01)


def fail_apply(payload, config_dir):
    raise RuntimeError('Calibration file not found (removed after Run)')


def scenario(title, body):
    try:
        body()
    except Exception as e:
        import traceback
        check(f'{title}: runs', False, f'{type(e).__name__}: {e} {traceback.format_exc()[-600:]}')
    finally:
        pump(idle, 30)
        m.__dict__.pop('apply_scan_config', None)
        m.__dict__.pop('runScan', None)
        m.__dict__.pop('on_scan_thread_finished', None)
        m.__dict__.pop('append_scan_log', None)
        m.__dict__.pop('closeInstruments', None)
        QFileDialog.getOpenFileNames = REAL_OPEN


REAL_OPEN = QFileDialog.getOpenFileNames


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


scenario('static', static_checks)


# ---- 2. a queue that never ran blocks with its files' AutoBlock and Pass channel ----
def never_ran_block():
    setup('neverran')
    path = export('nr.json', fmPassCh=ui.fmPassCh.itemText(1))  # the files pass on CH2: Block = position 1
    queue([path])
    ui.fmPassCh.setCurrentIndex(0)  # the window on CH1, whose Block (position 2) is the files' Pass
    m.flipmount.pos = 2  # the beam passes, as after the alignment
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

    setup('neverran2')
    path = export('nr2.json')  # AutoBlock on in the files
    queue([path])
    ui.AutoBlock.setChecked(False)  # but off in the window
    m.flipmount.pos = 1  # passing
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    check('first queued scan cannot start, AutoBlock off in the window but on in the files: the beam is blocked',
          fm_moves() == [2] and m.flipmount.pos == 2, (fm_moves(), m.flipmount.pos))


scenario('queue never ran', never_ran_block)


# ---- 4. the plan is checked before the Pass ----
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


scenario('plan before pass', plan_before_pass)
scenario('plan error after block', plan_error_after_block)


# ---- 6. Stop while the mount opens ----
def stop_during_pass():
    setup('passstop')
    m.flipmount = FlipMount(pos=2, slow={1: 0.6})  # the mount takes 0.6 s to open
    ui.runButton.click()
    moving = pump(lambda: 1 in fm_moves(), 5)
    ANSWER[0] = QMessageBox.Yes
    ui.stopButton.click()
    pump(idle, 10)
    block = last_block()
    stage_moves = [c for c in calls if c[1] == 'stage1']
    check('Stop pressed while the mount opens: no data file, no stage move, the beam blocked again, "Scan stopped by user"',
          moving and not h5_files() and not stage_moves and m.flipmount.pos == 2 and fm_moves() == [1, 2]
          and 'Scan stopped by user' in block,
          (moving, [p.name for p in h5_files()], len(stage_moves), fm_moves(), block[-500:]))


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
              moving and not h5_files() and not [c for c in calls if c[1] == 'stage1'] and m.flipmount.pos == 2,
              (moving, [p.name for p in h5_files()], len([c for c in calls if c[1] == 'stage1']), fm_moves()))


scenario('stop during pass', stop_during_pass)
scenario('stop during pass, queued', stop_during_pass_queued)


# ---- 7. a queue stopped before any scan of the session: the day's ScanLog file ----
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
    SCEN[0] = 'nolog_other'
    m.setup_data_folder()  # another save folder before the next queue
    queue([export('nl2.json')])
    m.apply_scan_config = fail_apply
    ui.runButton.click()
    pump(idle, 5)
    other = sorted((TMP / 'nolog_other').glob('ScanLog_*.txt'))
    text2 = other[0].read_text(encoding='utf-8') if other else ''
    check("again after the save folder changed: the stop line goes to the new folder's ScanLog file, not the first one",
          len(other) == 1 and 'Queue stopped at scan 1/1' in text2 and files[0].read_text(encoding='utf-8').count('Queue stopped') == 1,
          ([p.name for p in other], text2[-200:]))


scenario('stop line without scan', stop_line_without_scan)


# ---- 8. the timer of a stopped queue is cancelled ----
def stale_timer_cancelled():
    setup('timer')
    a1, a2, b1, b2 = (export(f't_{n}.json') for n in ('a1', 'a2', 'b1', 'b2'))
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
    a, b = export('rt_a.json'), export('rt_b.json')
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


scenario('stale timer cancelled', stale_timer_cancelled)
scenario('retry after delete', retry_after_delete)


# ---- 3. the window's X goes through Exit (last: the program quits at its end) ----
def close_asks_exit():
    setup('close', stage_delay=0.05, points=60)
    closed, quit_signal = [], []
    m.closeInstruments = lambda only_active=True: closed.append(only_active)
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
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
os._exit(0 if all(results) else 1)
