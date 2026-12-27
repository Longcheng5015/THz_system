"""MO v3.6: the THz Emission PIStage v2.4 - v2.7 changes in the MO system (Queue Conf. and negative rotary steps; Ref.
Block, the order window, the Scan Queue box and the Block/Pass button; the status bar strip and read-only save boxes;
set-once settings moved to Inst. Config. and dimmed inactive instruments), with the real scan worker and fake
instruments that record every move. Stage2 (Newport PM500, um) is the swept THz delay line, as in MO's THz_Scan.

1. The rotary step boxes take -99.99 .. 99.99 with 3 decimals; every value fits the box (native platform, real fonts);
   a configuration with a negative step validates. The Queue Conf. button fits its text.
2. Queue Conf. runs the chosen configuration files one after another, shown in file-name order (set2 before set10).
   Each file's iPos2, iRot1, iRot2 and Rotary2 step reach its own .h5 file and the stages; AutoBlock passes before and
   blocks after every scan; all files go to the save folder set at start-up (MO's runScan never changes it); ScanLog
   lines name each queued scan and the end of the queue. Two short scans with the same extra info keep two files, and
   the next one starts more than 1 s after the previous scan ended (file names count seconds).
   Between two queued scans only Stop, Exit and the like can be used, a dialog open then holds the next scan back, and
   Stop there ends the queue "after" the finished scan. A Run without a queue and with Ref. Block off moves the flip
   mount and writes the datasets as v3.4 (plus beam_blocked with AutoBlock on) and keeps the folder.
3. The queue stops, with a ScanLog line naming the scan and the beam blocked, on: a NaN point in a finished scan (failed
   move or failed lock-in read), Stop, a scan error (planned position outside the travel), an exception in the scan, a
   failed Pass, a scan that cannot start (a mail says so), and Exit. An invalid file, files that differ in AutoBlock or
   in the Pass channel, a file whose instruments are not connected, or Cancel in the order window start nothing.
4. Beam history: every confirmed Pass and Block of a scan is a ScanLog line with the date (manual moves are not). A
   Block that fails at the end of a scan is logged, stops the queue, and the result says "beam NOT blocked".
5. Ref. Block blocks instead of passing at both of MO's Pass points: before the data file, and after each temperature
   point's soak (a temperature scan with a fake Mercury iTC). beam_blocked = 1 / 0 in the data files; a Ref. Block
   that fails aborts and stops the queue; it needs AutoBlock (queue and Run); a Run with it on is confirmed first; an
   export with it off leaves the field out; configurations of v3.4 still load. The order window (the real dialog, OK
   and Cancel); the Scan Queue box marks; the Block/Pass button pressed (orange) while the beam passes, "unknown"
   after a failed move and read; no beam LED; the Flip Mount row fits its texts.
6. The status bar: queue position, each scanning axis's point out of its total, the beam state, the time; "last scan"
   afterwards. The totals follow MO's planner: segments and step 0; the rotaries together as one "Pol k/N" with N as
   build_pol_states makes it in MO (1D_POL / POL_2D pair the angles, a calibration table makes Rot2 the master,
   Independent multiplies every ticked rotary with more than one state), checked against the pol numbers of real scans.
   Save Name and the save path are read-only readouts as high as the line edit, the "..." button square.
7. The Pass channel and Record's settle / average are in Inst. Config. > PM config (still recipe fields, still disabled
   during a scan); a recipe that changes the Pass channel says so; the minimum window width drops. An instrument box
   whose 'active' box is unticked has a grey title and labels (also after Imp. Conf.); nothing moves.
8. Review fixes (in place): a failed flip mount move shows the beam state as unknown (also when the scan thread sends
   it); a data file name that exists already gets _2; the Queue Conf. tooltip names one scan per file, one data file
   per temperature point and the order window; the strip counts the points of a multi-segment Stage2 scan 1..N while
   Curr.NO keeps MO's numbers per segment.
9. Review follow-ups (v3.6): a Block that fails before a temperature change, or for Record (with and without a
   temperature point), aborts the scan (no ramp, no Pass; the queue stops; the end Block is still sent); Stop ends the
   1D_THz Stage2 peak search at once (the beam passes during it); Ref. Block runs no Stage2 peak search (logged); in
   Independent an unticked rotary that keeps several states adds no points (data file, reads, strip); during a scan
   the Lock-in reading boxes show the scan's readings (nan for a failed read; outside a scan the slot leaves them).
   Stop also ends the search's settle wait at once and discards a search stopped at its last read; a Stop pressed
   during the Block before a temperature change ends the scan before the ramp.
10. Browse ("..."): the chosen folder is where the program saves from then on (before the fix it was only shown):
   the data files and the ScanLog of a queue, the Live Process file, the screenshot and the Exp. Conf. suggestion;
   nothing goes to the folder used before and no date folder is made. A cancelled Browse keeps the chosen folder.

    python OPTP_System/tests/test_mo_queue.py [path to the GUI .py, default MO v3.6]

From v3.7 a queue waits for Run: the test presses Run after Queue Conf. when the program has queue_waiting
(the v3.7 features themselves are in test_mo_v37.py).

No hardware, no mail. Native platform with the window off screen (the text-fit checks need the real fonts).
QSettings and data go to a temporary folder that is removed at the end.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'MO_System/MO_system_iTC_v3.6.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'mo_queue_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

import h5py
import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox, QPushButton

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='mo_queue_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)
SCENARIO = ['init']
folder_calls = []


def data_folder(self):
    """A new folder on every call (as a new date folder would be): a call during a scan would show up as a new folder."""
    folder = TMP / f'{SCENARIO[0]}_day{len(folder_calls) + 1}'
    folder.mkdir(exist_ok=True)
    folder_calls.append(folder)
    self.dataSave_path = str(folder)
    self.ui.dataSavePath.setText(str(folder))
    return str(folder)


def no_mail(*args, **kwargs):
    raise RuntimeError('no mail in this test')


ns['moSys'].setup_data_folder = data_folder
ns['list_mail_accounts'] = lambda *args, **kwargs: []
ns['verify_mail_account'] = ns['send_mail'] = no_mail
ns['print'] = lambda *args, **kwargs: None  # the module's prints stay out of the report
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
OPEN = (ui.width(), ui.height())  # the opening size
START_MIN = ui.minimumSizeHint().width()  # at start-up: v3.4's minimum width follows the Block/Pass button's text
START_STATUS = m._scan_status.text() if hasattr(m, '_scan_status') else None  # the strip right after start-up
START_DIM = {g: getattr(ui, g).property('inactive') for g in ('lockin1Group', 'stage1Group', 'rotary2Group', 'FlipMount')}
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


calls = []  # (device, target) of every move, in order
reads = []  # flip mount position at every lock-in read


class Stage1:
    """Like thorlabs_LinearStage (MO's Stage1): move_to() returns nothing, position() reads back."""
    def __init__(self):
        self.pos = 50.0

    def move_to(self, target):
        calls.append(('stage1', target))
        self.pos = target

    def position(self):
        return self.pos

    def travel_limits(self):
        return 0.0, 220.0


class PM500:
    """Like newport_PM500 (MO's Stage2, the THz delay line): positions in um; go_and_wait_abs() returns once the move
    is done, read_pos() reads back; no travel_limits()."""
    def __init__(self, delay=0.0):
        self.pos_um, self.delay = 0.0, delay

    def go_and_wait_abs(self, axis, pos_um, timeout=10.0):
        calls.append(('stage2', round(pos_um / 1000, 6)))
        time.sleep(self.delay)
        self.pos_um = pos_um

    def read_pos(self, axis):
        return self.pos_um


class Axis:
    """Like thorlabs_RotaryStage: move_to() returns nothing, position() reads back; a 360 deg axis wraps,
    any other refuses targets outside its travel. fail_on: 1-based move_to calls that raise."""
    def __init__(self, name, low, high, fail_on=()):
        self.name, self.low, self.high, self.pos = name, low, high, low
        self.fail_on, self.attempts = set(fail_on), 0

    def resolve_target(self, target):
        if self.high - self.low == 360:
            return target % 360
        if not self.low <= target <= self.high:
            raise ValueError(f'{target} outside {self.low} .. {self.high}')
        return target

    def move_to(self, target):
        self.attempts += 1
        calls.append((self.name, target))
        if self.attempts in self.fail_on:
            raise RuntimeError('simulated move failure')
        self.pos = self.resolve_target(target)

    def position(self):
        return self.pos

    def travel_limits(self):
        return self.low, self.high


class Lockin:
    """fail_on: 1-based SNAP? reads that raise (a GPIB timeout). Settings as SR830 (by index; phase in degrees):
    v3.7 sends the lock-in settings saved in a configuration and reads them back."""
    def __init__(self, fail_on=()):
        self.fail_on, self.snaps = set(fail_on), 0
        self.sens, self.tc, self.phase = 23, 8, 0.0

    def set_sensitivity(self, index):
        self.sens = index

    def set_time_constant(self, index):
        self.tc = index

    def set_phase(self, value):
        self.phase = round(value, 2)

    def get_sensitivity_index(self):
        return self.sens

    def get_time_constant_index(self):
        return self.tc

    def get_phase(self):
        return self.phase

    def snap(self, *params):
        self.snaps += 1
        reads.append(FAKE_FM[0].pos if FAKE_FM[0] is not None else None)
        if self.snaps in self.fail_on:
            raise RuntimeError('simulated GPIB timeout')
        return [1.0, -1.0][:len(params)]


class FlipMount:
    """Like thorlabs_MFF02: positions 1 and 2 (CH1 passes). pass_fail_on / block_fail_on: 1-based moves to pass /
    to block that do not arrive."""
    def __init__(self, pass_fail_on=(), block_fail_on=(), block_raise_on=()):
        self.pos, self.pass_fail_on, self.block_fail_on, self.passes, self.blocks = 2, set(pass_fail_on), set(block_fail_on), 0, 0
        self.block_raise_on = set(block_raise_on)  # 1-based moves to block that raise

    def move_to(self, target):
        calls.append(('flipmount', target))
        if target == 1:
            self.passes += 1
            if self.passes in self.pass_fail_on:
                return
        else:
            self.blocks += 1
            if self.blocks in self.block_raise_on:
                raise RuntimeError('simulated flip mount error')
            if self.blocks in self.block_fail_on:
                return
        self.pos = target

    def position(self):
        return self.pos


class MercuryiTC:
    """Like Oxford_mercuryiTC_Thread.MercuryiTC as a temperature scan uses it; the sensor reads the setpoint at once."""
    def __init__(self):
        self.io_lock, self.target, self.setpoints = threading.RLock(), None, []

    def set_temp_point(self, uid, target):
        self.setpoints.append(target)
        self.target = target
        return target

    def read_temperature(self, uid):
        return self.target if self.target is not None else 295.0

    def enable_auto_pid_table(self, uid, on):
        return True

    def enable_pid_control(self, uid, on):
        return True


POINTS = 5  # Stage2 points per angle
CFG = TMP / 'configs'
CFG.mkdir()


mails = []  # results of every Notify call (the real mail is not sent)
FAKE_FM = [None]  # the flip mount fake of the current scenario
m.send_scan_notification = lambda result, block, scan=True: mails.append((result, scan))
real_move = m.move_active_stages
orders, ORDER = [], [None]  # the files the order window showed; ORDER: None = accept, 'cancel', or a list of indices


def fake_order(entries):
    orders.append([os.path.basename(path) for path, _ in entries])
    return None if ORDER[0] == 'cancel' else (list(range(len(entries))) if ORDER[0] is None else list(ORDER[0]))


m.ask_queue_order = fake_order


def press_run_if_waiting():
    """v3.7: a Queue Conf. queue waits for Run. Connected after the program's own slot, so it runs once the queue
    is set up; on earlier versions (no queue_waiting) it does nothing."""
    if getattr(m, 'queue_waiting', lambda: False)():
        ui.runButton.click()


ui.queueScanConfig.clicked.connect(press_run_if_waiting)


def setup(name, rot2_fail_on=(), pass_fail_on=(), stage_delay=0.0, read_fail_on=(), crash_at_irot2=None, block_fail_on=(),
          block_raise_on=()):
    SCENARIO[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeStage2', 'activeRot1', 'activeRot2', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    # independent rotaries: the filter has 1 state and the plate 2 (coupled mode needs equal numbers)
    for box in ('activeRot3', 'activeLockin2', 'activeiTC', 'ScanT', 'activePowerMeter', 'pmRecord',
                'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)
    if hasattr(ui, 'fmRefBlock'):  # v3.5; a scenario may leave it on
        ui.fmRefBlock.setChecked(False)
    ui.wait1.setValue(0)
    ui.wait2.setValue(0)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.iPos1.setValue(50.0)
    ui.stage1Step1.setValue(0)  # Stage1 (pump delay) holds iPos1: one point
    ui.stage1Step1NO.setValue(1)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.stage2Step1.setValue(1)  # Stage2 (THz delay) sweeps POINTS points of 1 um
    ui.stage2Step1NO.setValue(POINTS)
    ui.stage2Step2NO.setValue(0)
    ui.stage2Step3NO.setValue(0)
    ui.rotary1StepNO.setValue(1)
    ui.rotary2StepNO.setValue(2)
    ui.rotary3StepNO.setValue(1)
    ui.rotary1Step.setValue(0.5)  # a scenario may leave a step of 0
    ui.rotary2Step.setValue(22.5)
    ui.rotary3Step.setValue(0.3)
    ui.ext_info.setText('')
    m.cali_table = None
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    m.stage1, m.stage2 = Stage1(), PM500(stage_delay)
    m.rotary1 = Axis('rotary1', 0.0, 50.0)  # the filter slide (MTS50)
    m.rotary2 = Axis('rotary2', 0.0, 360.0, rot2_fail_on)  # the half-wave plate (PRM1)
    m.rotary3 = None
    m.lockin1, m.lockin2 = Lockin(read_fail_on), None
    m.flipmount = FAKE_FM[0] = FlipMount(pass_fail_on, block_fail_on, block_raise_on)  # kept: checks read the fake itself
    m.powermeter = m.mercuryiTC = None
    data_folder(m)  # this scenario's start-up folder: MO's runScan keeps it

    def move(targets):  # crash_at_irot2: a driver exception that the scan does not catch (positioning move)
        if crash_at_irot2 is not None and targets[3] == crash_at_irot2:
            raise RuntimeError('simulated driver crash')
        return real_move(targets)
    m.move_active_stages = move
    calls.clear(); warnings.clear(); questions.clear(); folder_calls.clear(); mails.clear(); reads.clear(); orders.clear()


def config(name, ipos2, irot1, irot2, step2, ext, **changes):
    """Export the UI as a configuration (the real Exp. Conf. path), then apply changes to its parameters."""
    ui.iPos2.setValue(ipos2); ui.iRot1.setValue(irot1); ui.iRot2.setValue(irot2); ui.rotary2Step.setValue(step2)
    ui.ext_info.setText(ext)
    path = Path(m.export_scan_config(str(CFG / name)))
    if changes:
        payload = json.loads(path.read_text(encoding='utf-8'))
        payload['parameters'].update(changes)
        path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return path


def wait_idle(timeout=60.0):
    """Process events until no queue and no scan runs (the next queued scan starts from a zero timer)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        thread = m.scan_Thread
        if not getattr(m, '_scan_queue_total', 0) and not m._scanning and (thread is None or not thread.isRunning()):
            for _ in range(5):
                app.processEvents()
            return True
        time.sleep(0.005)
    return False


def run_queue(paths):
    """Queue the files with the Queue Conf. button (the file dialog returns them in the given order)."""
    QFileDialog.getOpenFileNames = staticmethod(lambda *args, **kwargs: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    return wait_idle()


def files():
    return sorted(TMP.glob(f'{SCENARIO[0]}_day*/*.h5'), key=lambda p: p.stat().st_mtime)


def scanlog():
    return "\n".join(p.read_text(encoding='utf-8') for p in TMP.glob(f'{SCENARIO[0]}_day*/ScanLog_*.txt'))


def moves(device):
    out = []
    for dev, target in calls:
        if dev == device and (not out or out[-1] != target):  # consecutive repeats count once
            out.append(target)
    return out


def status_text():
    label = getattr(m, '_scan_status', None)
    return label.text() if label is not None else ''


def queue_rows():
    box = getattr(ui, 'queueList', None)
    return [box.item(i).text() for i in range(box.count())] if box is not None else []


def data_flags():
    out = []
    for path in files():
        with h5py.File(path, 'r') as f:
            out.append(int(f['beam_blocked'][()]) if 'beam_blocked' in f else None)
    return out


def scenario(title, body):
    try:
        body()
    except Exception as e:
        check(f'{title}: runs', False, f'{type(e).__name__}: {e}')


def next_second():
    """Wait for the next full second: file names count seconds, and MO writes every Run into the same folder."""
    now = int(time.time())
    while int(time.time()) == now:
        time.sleep(0.01)


def three_sets():  # start angles within MO's iRot2 box (0 .. 99.99 deg)
    return [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'), config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB'),
            config('q_set3.json', 10.0, 5.0, 90.0, -22.5, 'setC')]


# ---- 1. step boxes, button ----
def static_checks():
    check('window title names the file version', SRC.stem.split('_')[-1] in ui.windowTitle(), ui.windowTitle())
    for n in (1, 2, 3):
        b = getattr(ui, f'rotary{n}Step')
        kept = []
        for value in (-22.5, 5.625):
            b.setValue(value)
            kept.append(b.value())
        check(f'rotary{n}Step keeps -22.5 and 5.625 {kept} (range {b.minimum()} .. {b.maximum()}, {b.decimals()} decimals)',
              kept == [-22.5, 5.625] and b.minimum() == -99.99 and b.maximum() == 99.99 and b.decimals() == 3)
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(5):
        app.processEvents()
    fits = {}
    for n in (1, 2, 3):
        b = getattr(ui, f'rotary{n}Step')
        for value in (-22.5, -99.99, 5.625, -5.625, 99.99):  # as the box shows them after setValue
            b.setValue(value)
            le = b.lineEdit()
            text = le.text()
            le.setCursorPosition(len(text))
            mid = le.height() // 2
            fits[f'{n}:{text}'] = (b.value() == value and le.cursorPositionAt(QPoint(3, mid)) == 0
                                   and le.cursorPositionAt(QPoint(le.width() - 3, mid)) == len(text))
        b.setValue(0.3)
    widths = [getattr(ui, f'rotary{n}Step').width() for n in (1, 2, 3)]
    check(f'every step value -99.99 .. 99.99 is kept and fits the step boxes ({widths} px)', all(fits.values()),
          {k: v for k, v in fits.items() if not v} or fits)
    setup('static')
    payload = m.collect_scan_config()
    payload['parameters']['rotary2Step'] = -22.5
    try:
        m.validate_scan_config(payload, str(CFG))
        ok, detail = True, ''
    except Exception as e:
        ok, detail = False, str(e)
    check('a configuration with Rotary2 step -22.5 validates', ok, detail)
    b = ui.queueScanConfig
    check(f'Queue Conf. button: text fits ({b.sizeHint().width()} <= {b.width()} px), tooltip set',
          b.text() == 'Queue Conf.' and b.sizeHint().width() <= b.width() and 'Queue Conf.' in b.toolTip())


scenario('static', static_checks)


# ---- 2. a complete queue; a plain Run ----
def complete_queue():
    setup('complete')
    a = config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA')
    b = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB')
    c = config('q_set10.json', 10.0, 5.0, 90.0, -22.5, 'setC')
    idle = run_queue([c, a, b])  # the dialog's order is not the run order
    check('the files are shown in file-name order before the start (set2 before set10)',
          orders and orders[-1] == ['q_set1.json', 'q_set2.json', 'q_set10.json'], orders[-1:])
    check('the queue ends by itself', idle and not warnings, warnings)
    h5 = files()
    check('three data files', len(h5) == 3, [p.name for p in h5])
    expected = [('setA', 10.0, 5.0, 45.0, 22.5), ('setB', 12.0, 30.0, 56.25, 22.5), ('setC', 10.0, 5.0, 90.0, -22.5)]
    seen = []
    for path in h5:
        with h5py.File(path, 'r') as f:
            seen.append((next((e for e in ('setA', 'setB', 'setC') if e in path.name), path.name),
                         float(f['iPos2'][()]), float(f['iRot1'][()]), float(f['iRot2'][()]),
                         float(f['rotary2_array'][()][0][0]), int(np.isnan(f['lockin1_X'][()]).sum())))
    check('each file carries its own iPos2, iRot1, iRot2 and Rotary2 step, without NaN',
          [s[:5] for s in seen] == expected and all(s[5] == 0 for s in seen), seen)
    check('half-wave plate moves 45, 67.5 | 56.25, 78.75 | 90, 67.5 (negative step)',
          moves('rotary2') == [45.0, 67.5, 56.25, 78.75, 90.0, 67.5], moves('rotary2'))
    check('filter moves 5 | 30 | 5', moves('rotary1') == [5.0, 30.0, 5.0], moves('rotary1'))
    sweep = [round(10.0 + 0.001 * k, 3) for k in range(POINTS)]
    check('Stage2 (PM500, um) sweeps each file from its own iPos2 at both plate angles',
          moves('stage2') == sweep * 2 + [round(12.0 + 0.001 * k, 3) for k in range(POINTS)] * 2 + sweep * 2, moves('stage2'))
    check('AutoBlock passes before and blocks after every scan', moves('flipmount') == [1, 2, 1, 2, 1, 2],
          moves('flipmount'))
    check('all files in the save folder set at start-up; no folder change during the queue',
          not folder_calls and len({p.parent for p in h5}) == 1, (folder_calls, sorted({str(p.parent) for p in h5})))
    log = scanlog()
    check('ScanLog names each queued scan and the end of the queue',
          all(f'Queue scan {k}/3 ({n})' in log for k, n in ((1, 'q_set1.json'), (2, 'q_set2.json'), (3, 'q_set10.json')))
          and 'Queue finished: all 3 queued scans have run' in log)
    check('controls enabled after the queue', ui.runButton.isEnabled() and ui.queueScanConfig.isEnabled())
    text = status_text()
    check('status bar after the queue: beam blocked and the last scan time, no queue', 'Beam BLOCKED' in text
          and re.search(r'last scan 00:\d\d', text) and 'Queue' not in text and 'Stage2' not in text, text)
    rows = queue_rows()
    check('Scan Queue box: the title and the three scans in their order, each ✓', len(rows) == 4
          and rows[0].startswith('Scan Queue: 3 scans') and [r[:5] for r in rows[1:]] == ['✓  1.', '✓  2.', '✓  3.']
          and rows[3].endswith('q_set10.json'), rows)
    today = datetime.now().strftime('%Y-%m-%d')
    passes = log.count(f'Beam PASS (flip mount position 1), {today}')
    blocks = log.count(f'Beam BLOCK (flip mount position 2), {today}')
    check(f'ScanLog has every Pass and Block with the date ({passes} Pass, {blocks} Block lines)', passes == 3 and blocks == 3)
    before = scanlog().count('Beam ')
    m.set_flipmount_blocked(True)  # a manual move (no scan thread)
    for _ in range(5):
        app.processEvents()
    check('a manual flip mount move writes no ScanLog line', scanlog().count('Beam ') == before)
    setup('subset')
    idle = run_queue([b, c])  # go on from a chosen set
    log = scanlog()
    check('queueing a subset runs only those files, numbered from 1',
          idle and len(files()) == 2 and 'Queue scan 1/2 (q_set2.json)' in log and 'Queue scan 2/2 (q_set10.json)' in log,
          [p.name for p in files()])


scenario('complete', complete_queue)

V34_DATASETS = sorted(['rep_array', 'iPos1', 'stage1_array', 'iPos2', 'stage2_array', 'iRot1', 'rotary1_array', 'iRot2',
                       'rotary2_array', 'iRot3', 'rotary3_array', 'lockin1_X', 'lockin1_Y', 'lockin2_X', 'lockin2_Y'])


def plain_run():
    setup('plain')
    ui.runButton.click()
    wait_idle()
    with h5py.File(files()[0], 'r') as f:
        names, flag, shape = sorted(f.keys()), (int(f['beam_blocked'][()]) if 'beam_blocked' in f else None), f['lockin1_X'].shape
    fm = [t for d, t in calls if d == 'flipmount']
    check(f'a Run without a queue, Ref. Block off: Pass before, Block after, folder kept, no question; the datasets of v3.4 '
          f'(lock-in shape {shape}) plus beam_blocked = 0',
          fm == [1, 2] and not folder_calls and not questions and names == sorted(V34_DATASETS + ['beam_blocked'])
          and flag == 0 and shape == (1, 1, POINTS, 1, 2, 1), (fm, folder_calls, questions, names, flag))
    ui.AutoBlock.setChecked(False)
    calls.clear()
    next_second()
    ui.runButton.click()
    wait_idle()
    with h5py.File(files()[-1], 'r') as f:
        names = sorted(f.keys())
    check('a Run without AutoBlock: no flip mount move, no beam_blocked dataset (as v3.4)',
          len(files()) == 2 and not [c for c in calls if c[0] == 'flipmount'] and names == V34_DATASETS, names)


scenario('plain', plain_run)


# ---- 3. what stops the queue ----
def stop_case(name, label, expect_files, expect_log, setup_kwargs=None, configs=None, during=None):
    setup(name, **(setup_kwargs or {}))
    paths = configs() if configs else three_sets()
    if during:
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in paths], 'JSON (*.json)'))
        ui.queueScanConfig.click()
        during()
        idle = wait_idle()
    else:
        idle = run_queue(paths)
    log = scanlog()
    check(f'{label}: queue stops ({len(files())} file(s)), ScanLog: "{expect_log}"',
          idle and len(files()) == expect_files and expect_log in log,
          f'files {[p.name for p in files()]}; log lines: '
          + ' | '.join(l for l in log.splitlines() if 'Queue' in l))
    check(f'{label}: beam blocked at the end', FAKE_FM[0].pos == 2, moves('flipmount'))
    return log


scenario('nan', lambda: stop_case(
    'nan', 'NaN point (failed move) in scan 2', 2, 'Queue stopped at scan 2/3 (q_set2.json): 1 NaN point(s) in',
    setup_kwargs={'rot2_fail_on': (4,)}))  # Rotary2 moves: 45 (start), 67.5 | 56.25 (start), 78.75 fails


def press_stop():
    deadline = time.monotonic() + 10
    while not (m._scanning and len(calls) > 3) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    deadline = time.monotonic() + 3  # the Pass reaches the GUI through a queued signal, after the moves recorded above
    while 'Beam PASS' not in status_text() and m._scanning and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    check('Queue Conf. is disabled during a scan', not ui.queueScanConfig.isEnabled())
    box = getattr(ui, 'queueList', None)
    item = box.item(1) if box is not None and box.count() > 1 else None
    check('Scan Queue box: the running scan is green and bold',
          item is not None and item.background().color().getRgb()[:3] == (144, 238, 144) and item.font().bold(),
          item.text() if item is not None else 'no box')
    text = status_text()  # read at once: scan 1 must still be running when Stop is pressed below
    check('status bar during queued scan 1: queue position, Stage2 point of 5, Rot2 state of 2, beam passing, time',
          'Queue 1/3 q_set1.json' in text and re.search(r'Stage2 [0-5]/5', text) and re.search(r'Rot2 [0-2]/2', text)
          and 'Beam PASS' in text and re.search(r'\b00:0\d\b', text) and 'Stage1' not in text
          and getattr(m, '_status_timer', None) is not None and m._status_timer.isActive(), text)
    m.stopscan()


scenario('stop', lambda: stop_case(
    'stop', 'Stop during scan 1', 1, 'Queue stopped at scan 1/3 (q_set1.json): stopped by user; 2 queued scan(s) not run',
    setup_kwargs={'stage_delay': 0.03}, during=press_stop))
scenario('stopmarks', lambda: check('Scan Queue box after Stop: scan 1 ✗, scans 2 and 3 not run',
                                    [r[:2] for r in queue_rows()[1:]] == ['✗ ', '  ', '  '], queue_rows()))
scenario('error', lambda: stop_case(  # v3.7 checks the plan before the data file: no file for the rejected scan 2
    'error', 'scan error in scan 2 (filter target 60 outside 0 .. 50)', 1 if 'plan_error' in source else 2,
    'Queue stopped at scan 2/3 (q_set2.json): scan error:',
    configs=lambda: [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
                     config('q_set2.json', 12.0, 60.0, 56.25, 22.5, 'setB'),
                     config('q_set3.json', 10.0, 5.0, 90.0, -22.5, 'setC')]))
scenario('pass', lambda: stop_case(
    'pass', 'failed Pass in scan 2', 1,
    'Queue stopped at scan 2/3 (q_set2.json): scan aborted (AutoBlock could not let the beam pass)',
    setup_kwargs={'pass_fail_on': (2,)}))
scenario('nan_read', lambda: stop_case(
    'nan_read', 'NaN point (failed lock-in read) in scan 2', 2, 'Queue stopped at scan 2/3 (q_set2.json): 1 NaN point(s) in',
    setup_kwargs={'read_fail_on': (2 * POINTS + 3,)}))
scenario('crash', lambda: stop_case(
    'crash', 'exception in scan 2 (driver crash)', 2,
    'Queue stopped at scan 2/3 (q_set2.json): scan error: simulated driver crash',
    setup_kwargs={'crash_at_irot2': 56.25}))


def disconnect_after_scan_1():
    deadline = time.monotonic() + 20
    while not (len(files()) == 1 and not m._scanning) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    m.rotary2 = None  # the plate's controller is gone before scan 2 starts (1.1 s after scan 1)


def cannot_start():
    stop_case('start', 'scan 2 cannot start (Rotary2 disconnected after scan 1)', 1,
              'Queue stopped at scan 2/3 (q_set2.json): the scan could not start: instruments not ready: Rotary2; '
              '2 queued scan(s) not run', during=disconnect_after_scan_1)
    check('scan that cannot start: a warning names the scan, and a mail says the queue stopped',
          any('2/3 (q_set2.json) could not start' in w for w in warnings)
          and any(r.startswith('Queue stopped at scan 2/3') and not scan for r, scan in mails), (warnings, mails))
    check('status bar after a queue stopped between scans: no stale queue position',
          getattr(m, '_scan_status', None) is not None and 'Queue' not in status_text(), status_text())


scenario('start', cannot_start)


def same_extra_info():
    setup('samename')
    paths = [config('q_same1.json', 10.0, 5.0, 45.0, 22.5, 'same'), config('q_same2.json', 12.0, 30.0, 56.25, 22.5, 'same')]
    starts, ends = [], []
    real_run, real_end = m.runScan, m.on_scan_thread_finished

    def run_scan():  # each queued scan starts here (start_next_queued_scan)
        starts.append(time.monotonic())
        real_run()

    def thread_finished():  # runScan connects the scan thread's finished signal to it
        ends.append(time.monotonic())
        real_end()

    m.runScan, m.on_scan_thread_finished = run_scan, thread_finished
    try:
        while datetime.now().microsecond > 50_000:  # start just after a full second: without a gap both names would match
            time.sleep(0.001)
        idle = run_queue(paths)
    finally:
        del m.runScan, m.on_scan_thread_finished
    with_values = []
    for path in files():
        with h5py.File(path, 'r') as f:
            with_values.append(float(f['iPos2'][()]))
    names = [p.name for p in files()]
    check('two short queued scans with the same extra info keep two files', idle and sorted(with_values) == [10.0, 12.0],
          names)
    gap = starts[1] - ends[0] if len(starts) > 1 and ends else None
    stamps = [name.split('_')[0] for name in names]
    # the gap itself, not the _2 a name that exists already gets: the names differ in their seconds
    check(f'the next queued scan starts more than 1 s after the previous scan thread ended ({gap and round(gap, 2)} s), so the two file '
          f'names differ in their seconds {stamps}',
          gap is not None and gap >= 1.0 and len(set(stamps)) == 2 and not any(n.endswith('_2.h5') for n in names),
          (gap, names))


scenario('samename', same_extra_info)


def end_block_fails():
    setup('endblock', block_fail_on=(1,))  # the Block at the end of scan 1 does not arrive
    idle = run_queue(three_sets())
    log = scanlog()
    check('a failed Block at the end of scan 1: ScanLog line, the queue stops, the result says "beam NOT blocked"',
          idle and len(files()) == 1 and 'Beam BLOCK FAILED: flip mount did not reach position 2' in log
          and 'Queue stopped at scan 1/3 (q_set1.json): the beam could not be blocked at the end of the scan' in log
          and any(r == 'Scan finished - beam NOT blocked' for r, _ in mails),
          ([p.name for p in files()], [l for l in log.splitlines() if 'Beam' in l or 'Queue' in l], mails))


scenario('endblock', end_block_fails)


def wait_for_gap():
    """Wait until scan 1 has ended and scan 2 is due (the 1.1 s between two queued scans)."""
    deadline = time.monotonic() + 20
    while not (len(files()) == 1 and not m._scanning and m._scan_queue_total) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.002)
    return len(files()) == 1 and not m._scanning and bool(m._scan_queue_total)


def between_scans():
    setup('gap')
    paths = three_sets()
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    in_gap = wait_for_gap()
    blocked = {n: getattr(ui, n).isEnabled() for n in ('runButton', 'queueScanConfig', 'importScanConfig', 'connectInstr',
                                                         'closeInstr', 'stopButton', 'exitApp')}
    check('between two queued scans: Run, Queue Conf., Imp. Conf., Conn./Close Instr. disabled; Stop and Exit enabled',
          in_gap and blocked == {'runButton': False, 'queueScanConfig': False, 'importScanConfig': False,
                                 'connectInstr': False, 'closeInstr': False, 'stopButton': True, 'exitApp': True}, blocked)
    warnings.clear()
    m.queue_scan_configs([str(p) for p in paths])
    check('a second queue is refused while one runs', any('another queue' in w for w in warnings), warnings)
    dialog = QDialog(ui)
    dialog.setAttribute(Qt.WA_DontShowOnScreen, True)
    dialog.setWindowModality(Qt.ApplicationModal)
    dialog.show()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    held = len(files()) == 1 and not m._scanning
    dialog.close()
    idle = wait_idle()
    check('a dialog open between two queued scans holds the next one back; after it closes the queue goes on',
          held and idle and len(files()) == 3, (held, [p.name for p in files()]))

    setup('gapstop')
    paths = three_sets()
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    in_gap = wait_for_gap()
    m.stopscan()
    idle = wait_idle()
    log = scanlog()
    check('Stop between two queued scans: "Queue stopped after scan 1/3", no second scan, controls back, a mail',
          in_gap and idle and len(files()) == 1
          and 'Queue stopped after scan 1/3 (q_set1.json): stopped by user; 2 queued scan(s) not run' in log
          and ui.runButton.isEnabled() and any(r.startswith('Queue stopped after scan 1/3') for r, _ in mails),
          (in_gap, [p.name for p in files()], [l for l in log.splitlines() if 'Queue' in l]))
    check('Stop between two queued scans: beam blocked', FAKE_FM[0].pos == 2, moves('flipmount'))
    check('Scan Queue box after Stop between scans: scan 1 ✓, scans 2 and 3 not run',
          [r[:2] for r in queue_rows()[1:]] == ['✓ ', '  ', '  '], queue_rows())


scenario('gap', between_scans)


def refused():
    setup('refused')
    good = config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA')
    broken = CFG / 'q_broken.json'
    broken.write_text('{"format": "MO.scan_config"', encoding='utf-8')
    run_queue([good, broken])
    check('an invalid file starts nothing, and the warning names it',
          not files() and not getattr(m, '_scan_queue_total', 1) and any('q_broken.json' in w for w in warnings), warnings)
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB', AutoBlock=False)
    run_queue([good, other])
    check('files that differ in AutoBlock start nothing', not files() and any('AutoBlock' in w for w in warnings), warnings)
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB', fmPassCh=ui.fmPassCh.itemText(1))
    run_queue([good, other])
    check('files that differ in the Pass channel start nothing', not files() and any('Pass channel' in w for w in warnings),
          warnings)
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB', activeRot3=True)
    run_queue([good, other])
    check('a file whose instrument is not connected (Rotary3) starts nothing, before the first scan',
          not files() and any('q_set2.json: instruments not ready: Rotary3' in w for w in warnings), warnings)
    ORDER[0] = 'cancel'
    run_queue([good])
    ORDER[0] = None
    check('Cancel in the order window starts nothing', not files() and not m._scanning)


scenario('refused', refused)


def exit_during_queue():
    setup('exit', stage_delay=0.03)
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'), config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB')]
    m.closeInstruments = lambda only_active=True: None
    QApplication.quit = staticmethod(lambda: None)
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    deadline = time.monotonic() + 10
    while not (m._scanning and len(calls) > 3) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    m.exitApp()
    idle = wait_idle()
    check('Exit during scan 1: the queue stops, scan 2 does not start, beam blocked',
          idle and len(files()) == 1 and 'Queue stopped at scan 1/2 (q_set1.json): program exit' in scanlog()
          and FAKE_FM[0].pos == 2, [p.name for p in files()])
    ui.setEnabled(True)


scenario('exit', exit_during_queue)


# ---- 5. Ref. Block at both Pass points, order window, Block/Pass button, Flip Mount row ----
def reference_scans():
    setup('reference')
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
             config('q_set2_bg.json', 12.0, 30.0, 56.25, 22.5, 'setB', fmRefBlock=True),
             config('q_set3.json', 10.0, 5.0, 90.0, -22.5, 'setC')]
    idle = run_queue(paths)
    fm = [t for d, t in calls if d == 'flipmount']
    n = 2 * POINTS
    check('Ref. Block in scan 2 of 3: Block instead of Pass (flip mount 1,2 | 2,2 | 1,2)', idle and fm == [1, 2, 2, 2, 1, 2], fm)
    check('Ref. Block: every lock-in read of scan 2 with the beam blocked, of scans 1 and 3 passing',
          reads == [1] * n + [2] * n + [1] * n, reads)
    rows = queue_rows()
    check('Ref. Block: beam_blocked 0 / 1 / 0 in the data files; marked in the ScanLog header and the Scan Queue box',
          data_flags() == [0, 1, 0] and 'Ref. Block: the whole scan with the beam blocked' in scanlog()
          and len(rows) == 4 and rows[2].endswith('[beam blocked]'), (data_flags(), rows))


scenario('reference', reference_scans)


def temperature_scans():
    """MO's second Pass point: after each temperature point's stabilization and soak."""
    setup('temperature')
    m.mercuryiTC, m.uid_TEMP, m.uid_HTR = MercuryiTC(), 'MB1.T1', 'MB0.H1'
    ui.activeiTC.setChecked(True); ui.ScanT.setChecked(True)
    ui.T_stab_cnt.setValue(1); ui.WaitSamStable.setValue(0); ui.Tolerance.setValue(0.3)
    m.tp_manager.temp_sequence = [300.0, 310.0]
    paths = [config('q_t1.json', 10.0, 5.0, 45.0, 22.5, 'tA'), config('q_t2_bg.json', 12.0, 30.0, 56.25, 22.5, 'tB', fmRefBlock=True)]
    idle = run_queue(paths)
    fm = [t for d, t in calls if d == 'flipmount']
    n = 2 * POINTS
    check('temperature queue: scan 1 blocks for each T and passes after the soak (2,1,2,1,2); the Ref. Block scan blocks '
          'at both T points instead (2,2,2,2,2)',
          idle and not warnings and fm == [2, 1, 2, 1, 2] + [2, 2, 2, 2, 2] and m.mercuryiTC.setpoints == [300.0, 310.0] * 2,
          (fm, m.mercuryiTC.setpoints, warnings))
    check('temperature queue: four data files, beam_blocked 0, 0, 1, 1; every read of the Ref. Block scan blocked',
          len(files()) == 4 and data_flags() == [0, 0, 1, 1] and reads == [1] * (2 * n) + [2] * (2 * n), (data_flags(), reads))
    m.mercuryiTC = None


scenario('temperature', temperature_scans)


def reference_block_fails():
    setup('refabort', block_raise_on=(2,))  # Block 1 ends scan 1; Block 2 is scan 2's Ref. Block and raises
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
             config('q_set2_bg.json', 12.0, 30.0, 56.25, 22.5, 'setB', fmRefBlock=True),
             config('q_set3.json', 10.0, 5.0, 90.0, -22.5, 'setC')]
    idle = run_queue(paths)
    log = scanlog()
    check('a Ref. Block that fails: scan 2 aborts before its data file, the queue stops, beam blocked',
          idle and len(files()) == 1
          and 'Queue stopped at scan 2/3 (q_set2_bg.json): scan aborted (Ref. Block could not block the beam)' in log
          and FAKE_FM[0].pos == 2, ([p.name for p in files()], [l for l in log.splitlines() if 'Queue' in l or 'Beam' in l]))


scenario('refabort', reference_block_fails)


def reference_needs_autoblock():
    setup('refneeds')
    path = config('q_bg.json', 10.0, 5.0, 45.0, 22.5, 'setA', AutoBlock=False, fmRefBlock=True)
    run_queue([path])
    check('Ref. Block without AutoBlock: the queue starts nothing, and the warning says why',
          not files() and any('q_bg.json: Ref. Block needs AutoBlock' in w for w in warnings), warnings)
    warnings.clear()
    m.import_scan_config(str(path))  # Imp. Conf. accepts it; Run refuses
    ui.runButton.click()
    wait_idle()
    check('Ref. Block without AutoBlock: Run starts nothing, and the warning says why',
          not files() and any('Ref. Block needs AutoBlock' in w for w in warnings), warnings)


scenario('refneeds', reference_needs_autoblock)


def run_button():
    setup('runbutton')
    path = config('q_bg.json', 10.0, 5.0, 45.0, 22.5, 'bg', fmRefBlock=True)
    m.import_scan_config(str(path))
    ANSWER[0] = QMessageBox.No
    ui.runButton.click()
    wait_idle()
    refused = not files() and questions and 'Ref. Block is on' in questions[-1]
    ANSWER[0] = QMessageBox.Yes
    ui.runButton.click()
    wait_idle()
    n = 2 * POINTS
    check('Run with Ref. Block on asks first: No starts nothing; Yes measures every read with the beam blocked',
          refused and len(files()) == 1 and reads == [2] * n and data_flags() == [1], (refused, reads, data_flags()))
    asked = len(questions)
    ui.fmRefBlock.setChecked(False)
    next_second()
    ui.runButton.click()
    wait_idle()
    check('Run with Ref. Block off asks nothing and passes the beam', len(questions) == asked and len(files()) == 2
          and reads[n:] == [1] * n, (questions[asked:], reads[n:]))
    ui.fmRefBlock.setChecked(True)
    m.lockin1 = None  # Lock-in 1 is ticked but not connected
    warnings.clear()
    ui.runButton.click()
    wait_idle()
    check('Run with Ref. Block on and an instrument missing: no question, the refusal names the instrument',
          len(questions) == asked and len(files()) == 2 and any('Lock-in 1' in w for w in warnings), (questions[asked:], warnings))


scenario('runbutton', run_button)


def export_field():
    setup('export')
    off = json.loads(config('q_off.json', 10.0, 5.0, 45.0, 22.5, 'off').read_text(encoding='utf-8'))
    ui.fmRefBlock.setChecked(True)
    on = json.loads(Path(m.export_scan_config(str(CFG / 'q_on.json'))).read_text(encoding='utf-8'))
    ui.fmRefBlock.setChecked(False)
    check('export: Ref. Block off leaves the field out (v3.4 loads the file); on writes fmRefBlock = true',
          'fmRefBlock' not in off['parameters'] and on['parameters'].get('fmRefBlock') is True,
          (sorted(set(on['parameters']) - set(off['parameters']))))


scenario('export', export_field)


def old_configuration():
    setup('oldconfig')
    path = config('q_old.json', 10.0, 5.0, 45.0, 22.5, 'setA')
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload['parameters'].pop('fmRefBlock', None)
    payload['application_version'] = '3.4'
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    imported = m.import_scan_config(str(path))
    idle = run_queue([path])
    check('a configuration saved by v3.4 (no Ref. Block) imports and queues as a normal scan',
          imported and idle and len(files()) == 1 and data_flags() == [0] and not warnings, (imported, warnings))


scenario('oldconfig', old_configuration)


def order_window():
    setup('order')
    entries = [('C:/x/q_a.json', False), ('C:/x/q_b_bg.json', True), ('C:/x/q_c.json', False)]
    dialog, listing = m._queue_order_dialog(entries)
    dialog.setAttribute(Qt.WA_DontShowOnScreen, True)
    up = next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Up')
    listing.setCurrentRow(2)
    up.click()
    up.click()
    order = [listing.item(r).data(Qt.UserRole) for r in range(listing.count())]
    texts = [listing.item(r).text() for r in range(listing.count())]
    dialog.deleteLater()
    check('order window: Up twice moves the last file to the top; Ref. Block files are marked',
          order == [2, 0, 1] and texts[2] == 'q_b_bg.json   [beam blocked]', (order, texts))
    real_builder = m._queue_order_dialog

    def hidden_builder(entries):  # the real window, kept off the screen
        dialog, listing = real_builder(entries)
        dialog.setAttribute(Qt.WA_DontShowOnScreen, True)
        return dialog, listing

    def press(button_text, move_last_up=False):
        dialog = QApplication.activeModalWidget()
        if move_last_up:
            lists = [w for w in dialog.children() if w.metaObject().className() == 'QListWidget']
            lists[0].setCurrentRow(2)
            next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Up').click()
        next(b for b in dialog.findChildren(QPushButton) if b.text().replace('&', '') == button_text).click()

    m._queue_order_dialog = hidden_builder
    QTimer.singleShot(200, lambda: press('OK', move_last_up=True))
    chosen = type(m).ask_queue_order(m, entries)
    QTimer.singleShot(200, lambda: press('Cancel'))
    cancelled = type(m).ask_queue_order(m, entries)
    del m._queue_order_dialog
    check('the real order window: Up then OK returns the new order; Cancel returns nothing',
          chosen == [0, 2, 1] and cancelled is None, (chosen, cancelled))
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'), config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB'),
             config('q_set3.json', 14.0, 5.0, 90.0, -22.5, 'setC')]
    ORDER[0] = [2, 0, 1]
    idle = run_queue(paths)
    ORDER[0] = None
    starts = []
    for path in files():
        with h5py.File(path, 'r') as f:
            starts.append(float(f['iPos2'][()]))
    check('the queue runs in the order chosen in the window (set3, set1, set2)', idle and starts == [14.0, 10.0, 12.0],
          starts)


scenario('order', order_window)


def manual_button():
    setup('manual')
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(5):
        app.processEvents()
    button = ui.fmManual

    def look():
        app.processEvents()
        c = button.grab().toImage().pixelColor(6, button.height() // 2)
        return c.red(), c.green(), c.blue()

    m.show_flipmount_state(None)
    unknown = (button.isChecked(), button.text(), look())
    button.click()
    passing = (FAKE_FM[0].pos, button.isChecked(), button.text(), look())
    button.click()
    blocked = (FAKE_FM[0].pos, button.isChecked(), button.text(), look())
    check('Block/Pass button: press = Pass (pressed, orange), press again = Blocked (released); unknown released',
          passing[:3] == (1, True, 'Pass') and blocked[:3] == (2, False, 'Blocked') and unknown[:2] == (False, 'Block / Pass')
          and passing[3][0] - passing[3][2] > 40 and abs(blocked[3][0] - blocked[3][2]) < 20, (unknown, passing, blocked))
    check('the beam state LED is gone', not hasattr(ui, 'FM_Indicate'))

    class DeadMount(FlipMount):  # unplugged: every move and every position read raises
        def move_to(self, target):
            raise RuntimeError('simulated USB error')

        def position(self):
            raise RuntimeError('simulated USB error')

    m.show_flipmount_state(True)
    m.flipmount = FAKE_FM[0] = DeadMount()
    button.click()  # press to pass: the move and the read fail
    after_pass = (button.isChecked(), button.text())
    m.show_flipmount_state(False)
    button.click()  # press to block: the move and the read fail
    after_block = (button.isChecked(), button.text())
    check('a failed manual move and read: the button shows unknown, not a guessed state',
          after_pass == (False, 'Block / Pass') and after_block == (False, 'Block / Pass'), (after_pass, after_block))

    class StuckMount(FlipMount):  # the move times out and the flipper reads 0 (between its positions)
        def move_to(self, target):
            raise RuntimeError('simulated move timeout')

        def position(self):
            return 0

    m.show_flipmount_state(False)
    m.flipmount = FAKE_FM[0] = StuckMount()
    button.click()  # press to block (the button was pressed = passing)
    check('a mount that reads 0 (between positions) after a failed move: the button shows unknown',
          (button.isChecked(), button.text()) == (False, 'Block / Pass'), (button.isChecked(), button.text()))


scenario('manual', manual_button)


def flip_mount_row():
    fits, sizes = {}, {'open': OPEN, 'min': (ui.minimumSizeHint().width(), ui.minimumSizeHint().height()), 'max': (1920, 1032)}
    ui.tabWidget.setCurrentIndex(0)
    for label, size in sizes.items():
        ui.resize(*size)
        for _ in range(6):
            app.processEvents()
        for name, texts in (('AutoBlock', ['AutoBlock']), ('fmRefBlock', ['Ref. Block']),
                            ('fmManual', ['Block / Pass', 'Blocked', 'Pass'])):
            w = getattr(ui, name)
            need = max(w.fontMetrics().horizontalAdvance(t) for t in texts) + 12
            fits[f'{label}:{name}'] = (need, w.width())
    ui.resize(*OPEN)
    for _ in range(6):
        app.processEvents()
    bad = {k: v for k, v in fits.items() if v[0] > v[1]}
    check(f'Flip Mount row: the texts fit at the opening, minimum and 1920 x 1032 sizes '
          f'(minimum window {sizes["min"][0]} x {sizes["min"][1]}, opening {OPEN[0]} x {OPEN[1]})',
          not bad and sizes['min'][0] < 1557 and OPEN == (1661, 994), bad or fits)


scenario('fliprow', flip_mount_row)


# ---- 6. status bar strip, read-only save boxes ----
def status_and_save_boxes():
    label = getattr(m, '_scan_status', None)
    before = ui.minimumSizeHint().width()
    if label is not None:
        old = label.text()
        label.setText('Queue 16/16 ' + 'a_very_long_configuration_file_name_' * 6 + '.json  |  Stage2 9999/9999')
        for _ in range(5):
            app.processEvents()
        after = ui.minimumSizeHint().width()
        label.setText(old)
    else:
        after = None
    check(f'the status bar text never widens the window (minimum width {before} -> {after})', label is not None and after == before)
    check(f'the strip is filled at start-up ({START_STATUS!r})', START_STATUS is not None and 'Beam ?' in START_STATUS)
    setup('statuspoints')
    if label is not None:
        totals = m.scan_status_totals()
        m._scanning, m._status_totals, m._status_points = True, totals, {}
        m.update_curr_stepNOs({'stage1_NO': 1, 'stage2_NO': 3, 'rotary1_NO': 1, 'rotary2_NO': 2, 'rotary3_NO': None})
        text = status_text()
        m._scanning = False
        m.refresh_scan_status()
    else:
        totals, text = None, ''
    check(f'status bar: totals from the step boxes {totals}, the point numbers of each scan point ({text.strip()})',
          totals == {'stage1': 1, 'stage2': POINTS, 'rotary1': 1, 'rotary2': 2} and f'Stage2 3/{POINTS}' in text
          and 'Rot2 2/2' in text and 'Rot1' not in text and 'Stage1' not in text)
    boxes = {n: (getattr(ui, n).isReadOnly(), getattr(ui, n).property('mytype')) for n in ('dataFileName', 'dataSavePath')}
    check('Save Name and the save path are read-only grey readouts', all(v == (True, 'readout') for v in boxes.values()), boxes)
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(6):
        app.processEvents()
    b, path_box = ui.browseButton, ui.dataSavePath
    sizes = (b.width(), b.height(), path_box.height(), ui.dataFileName.height(), ui.ext_info.height())
    check(f'"..." square to the path box with room for its three dots; both save boxes as high as the line edit beside them {sizes}',
          b.width() == b.height() == path_box.height() == ui.dataFileName.height() == ui.ext_info.height()
          and b.fontMetrics().horizontalAdvance('...') + 8 <= b.width())
    if label is not None:
        ui.stage2Step1.setValue(1); ui.stage2Step1NO.setValue(3)
        ui.stage2Step2.setValue(0); ui.stage2Step2NO.setValue(5)
        ui.stage2Step3.setValue(2); ui.stage2Step3NO.setValue(2)
        ui.rotary2Step.setValue(0); ui.rotary2StepNO.setValue(3)
        totals = m.scan_status_totals()
        ui.stage2Step2.setValue(3); ui.stage2Step3.setValue(5)
    else:
        totals = {}
    check(f'strip totals follow the planner: segments 1x3, 0x5, 2x2 give 5 points; a rotary with step 0 is one state {totals}',
          totals.get('stage2') == 5 and totals.get('rotary2') == 1)
    setup('statusreset')
    if label is not None:
        m._status_points = {'stage2': 5, 'rotary2': 2}  # left over from an earlier scan
        m.runScan()
        text = status_text()  # before the new scan's first point
        wait_idle()
        stopped = not m._status_timer.isActive()
    else:
        text, stopped = '', False
    check(f'a new scan starts the strip at point 0, and its timer stops when the scan ends ({text.strip()})',
          f'Stage2 0/{POINTS}' in text and 'Rot2 0/2' in text and stopped)


scenario('status', status_and_save_boxes)


def pol_status():
    """The rotaries together as one Pol k/N, N as MO's planner makes it, against the pol numbers of real scans."""
    def run(name, mode, expect_pol, change):
        setup(name, stage_delay=0.005)
        ui.scanMode.setCurrentText(mode)
        ui.iRot1.setValue(0.0); ui.rotary1Step.setValue(30.0); ui.rotary1StepNO.setValue(2)  # the filter out / in
        ui.iRot2.setValue(0.0)
        change()
        totals = m.scan_status_totals() if hasattr(m, 'scan_status_totals') else {}
        numbers, parts, texts = [], set(), set()
        real_update = m.update_curr_stepNOs

        def after_point(point):  # the strip as it stands after every scan point (the real slot, then its text)
            real_update(point)
            numbers.append(point.get('pol_NO'))
            text = status_text()
            texts.update(re.findall(r'Pol \d+/\d+', text))
            parts.update(re.findall(r'(Rot\d) \d', text))

        m.update_curr_stepNOs = after_point  # runScan connects the scan thread's signal to it
        m.runScan()
        wait_idle()
        del m.update_curr_stepNOs
        real = max((n for n in numbers if n is not None), default=None)
        shown = {f'Pol {k}/{expect_pol}' for k in range(1, expect_pol + 1)}
        check(f'{name}: the scan steps through {real} pol states; the strip total {totals.get("pol")}, '
              f'shown {sorted(texts, key=lambda t: int(t.split()[1].split("/")[0]))[:3]}..., no per-rotary numbers {sorted(parts)}',
              real == expect_pol and totals.get('pol') == expect_pol and texts == shown and not parts and not warnings,
              (numbers[:12], totals, warnings))

    run('pol_independent', 'THz_Scan', 4, lambda: None)  # 2 x 2, Cartesian product
    run('pol_1D_POL', '1D_POL', 2, lambda: None)  # MO pairs the angles in 1D_POL even with Independent
    cali = ns['ScanDataCore'].build_cali_table(np.array([5.0, 10.0, 15.0]), np.array([0.0, 22.5, 45.0]),
                                               np.array([0.0, 0.0, 0.0]), np.array([1.0, 1.0, 1.0]))

    def with_table():
        ui.rotary2StepNO.setValue(3)  # Rot2 is the master: 3 states; Rot1 follows the table, whatever its own boxes say
        ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(5)  # (5 states of its own, not used with a table)
        ui.pol_cali_mode.setChecked(True)
        m.cali_table = cali
    run('pol_calibration', 'THz_Scan', 3, with_table)

    def unticked_rot3():  # Independent: an unticked rotary's 3 states add nothing (it does not move; before v3.6: x 3)
        ui.rotary3Step.setValue(10.0); ui.rotary3StepNO.setValue(3)
    run('pol_unticked_rot3', 'THz_Scan', 4, unticked_rot3)
    setup('pol_coupled')
    ui.iRot1.setValue(0.0); ui.rotary1Step.setValue(30.0); ui.rotary1StepNO.setValue(2)
    ui.Rot_stages_couple.setChecked(True)
    totals = m.scan_status_totals() if hasattr(m, 'scan_status_totals') else {}
    check(f'coupled rotaries with 2 states each: Pol 2 states in total {totals}', totals.get('pol') == 2)


scenario('pol', pol_status)


# ---- 7. set-once settings on Inst. Config., dimmed inactive instruments ----
def moved_settings():
    homes = {'fmPassCh': 'configTab2', 'pmSettle': 'configTab2', 'pmAvgNO': 'configTab2',
             'waitiTC': 'groupBox', 'HeaterLim': 'groupBox', 'T_stab_cnt': 'groupBox'}  # groupBox: Mercury iTC
    where = {n: next((page for page in set(homes.values()) if getattr(ui, page, None) is not None
                      and getattr(ui, page).isAncestorOf(getattr(ui, n))), 'Scan tab / iTC box') for n in homes}
    tabs = [ui.configTabs.tabText(i) for i in range(ui.configTabs.count())]
    check(f'set-once settings on Inst. Config. > PM config, the iTC settings in the Mercury iTC box ({tabs})',
          where == homes and tabs == ['PM config', 'Notify'], where)
    m.set_ControlsEnabledDuringScan(True)
    during = {n: getattr(ui, n).isEnabled() for n in homes}
    m.set_ControlsEnabledDuringScan(False)
    after = all(getattr(ui, n).isEnabled() for n in homes)
    fields = [n for n in homes if n in m.SCAN_CONFIG_FIELDS]
    check('moved settings: disabled during a scan, enabled after it; the recipe fields among them stay recipe fields',
          not any(during.values()) and after and fields == ['fmPassCh', 'pmSettle', 'pmAvgNO', 'waitiTC', 'T_stab_cnt'],
          (during, fields))
    check(f'the minimum window width at start-up drops (v3.4 1557 px, now {START_MIN} px)', START_MIN < 1557)
    check('the AutoBlock tooltip says where the Pass channel is now', 'PM config' in ui.AutoBlock.toolTip())
    ui.tabWidget.setCurrentIndex(1)
    ui.configTabs.setCurrentWidget(ui.configTab2)
    for _ in range(6):
        app.processEvents()
    ui.pmAvgNO.setValue(1000)
    le = ui.pmAvgNO.lineEdit()
    le.setCursorPosition(len(le.text()))
    mid = le.height() // 2
    shown = le.cursorPositionAt(QPoint(3, mid)) == 0 and le.cursorPositionAt(QPoint(le.width() - 3, mid)) == len(le.text())
    widths = (ui.pmSettle.width(), ui.pmAvgNO.width(), ui.pmWavelength.width())
    ui.pmAvgNO.setValue(10)
    ui.tabWidget.setCurrentIndex(0)
    check(f'PM config: Record settle and average as wide as the other boxes {widths}, 1000 shown in full',
          widths[0] == widths[1] == widths[2] and shown)
    setup('passchannel')
    other = ui.fmPassCh.itemText(1 - ui.fmPassCh.currentIndex())
    path = config('q_ch.json', 10.0, 5.0, 45.0, 22.5, 'ch', fmPassCh=other)
    infos.clear()
    m.import_scan_config(str(path))
    check(f'a recipe that changes the Pass channel says so: {infos[-1:]}',
          len(infos) == 1 and f'-> {other}' in infos[0] and ui.fmPassCh.currentText() == other)
    infos.clear()
    m.import_scan_config(str(path))  # the same channel again: nothing to say
    check('importing a recipe with the same Pass channel says nothing', not infos, infos)
    ui.fmPassCh.setCurrentIndex(0)


scenario('moved', moved_settings)


def dimming():
    setup('dim')  # Stage1, Stage2, Rot1, Rot2, Lock-in 1, flip mount active; Rot3, Lock-in 2, iTC, power meter not

    def dim(group):
        g = getattr(ui, group)
        return g.property('inactive'), all(l.property('inactive') == g.property('inactive') for l in g.findChildren(QLabel))

    def darkest(label):
        for _ in range(3):
            app.processEvents()
        img = label.grab().toImage()
        return min(min(img.pixelColor(x, y).red(), img.pixelColor(x, y).green(), img.pixelColor(x, y).blue())
                   for x in range(img.width()) for y in range(img.height()))

    check(f'right after start-up every instrument box is dimmed (no active box ticked yet) {START_DIM}',
          all(v is True for v in START_DIM.values()))
    states = {g: dim(g) for g in ('stage1Group', 'stage2Group', 'rotary3Group', 'lockin2Group', 'FlipMount', 'groupBox')}
    check('inactive instrument boxes are dimmed (title and labels), active ones not',
          states == {'stage1Group': (False, True), 'stage2Group': (False, True), 'rotary3Group': (True, True),
                     'lockin2Group': (True, True), 'FlipMount': (False, True), 'groupBox': (True, True)}, states)
    ui.activeStage1.setChecked(False)
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(6):
        app.processEvents()
    pos = lambda g: (getattr(ui, g).mapTo(ui, QPoint()), getattr(ui, g).size())
    groups = ('stage1Group', 'stage2Group', 'rotary1Group', 'rotary3Group', 'lockin1Group', 'lockin2Group', 'FlipMount', 'groupBox_4')
    before = {g: pos(g) for g in groups}
    find = lambda g: next(l for l in getattr(ui, g).findChildren(QLabel) if 'iPos' in l.text())
    grey, black = darkest(find('stage1Group')), darkest(find('stage2Group'))
    ui.activeStage1.setChecked(True)
    for _ in range(6):
        app.processEvents()
    after = {g: pos(g) for g in groups}
    lit = dim('stage1Group')
    check(f'ticking active undims at once and nothing moves; label text {grey} (dimmed) vs {black} (active) darkest grey level',
          lit == (False, True) and before == after and grey >= 120 and black <= 90, (lit, [g for g in groups if before[g] != after[g]]))
    expected = (('activeLockin1', 'lockin1Group'), ('activeLockin2', 'lockin2Group'), ('activeStage1', 'stage1Group'),
                ('activeStage2', 'stage2Group'), ('activeRot1', 'rotary1Group'), ('activeRot2', 'rotary2Group'),
                ('activeRot3', 'rotary3Group'), ('activeFlipMount', 'FlipMount'), ('activePowerMeter', 'groupBox_4'),
                ('activeiTC', 'groupBox'), ('ScanT', 'groupBox_2'))
    wrong = []
    for box, group in expected:
        b = getattr(ui, box)
        start = b.isChecked()
        others = {g: getattr(ui, g).property('inactive') for _, g in expected if g != group}
        b.setChecked(not start)
        if getattr(ui, group).property('inactive') != start or {g: getattr(ui, g).property('inactive') for g in others} != others:
            wrong.append(box)
        b.setChecked(start)
    check('each of the 11 active boxes dims exactly its own instrument box (Temperature Scan follows ScanT)', not wrong, wrong)
    path = config('q_dim.json', 10.0, 5.0, 45.0, 22.5, 'dim', activeStage1=False, activeRot3=True)
    m.import_scan_config(str(path))
    check('after Imp. Conf. (boxes set with their signals blocked) the dimming follows the file',
          dim('stage1Group') == (True, True) and dim('rotary3Group') == (False, True), (dim('stage1Group'), dim('rotary3Group')))


scenario('dimming', dimming)


# ---- 8. review fixes (in place) ----
def review_fixes():
    setup('fixes')

    class ReadFails:  # the move is made, but the position cannot be read back
        def move_to(self, position):
            calls.append(('flipmount', position))

        def position(self):
            raise OSError('simulated read error')

    m.show_flipmount_state(True)  # last confirmed: blocked
    m.flipmount = ReadFails()
    ok = m.set_flipmount_blocked(False)
    check('a failed flip mount move (read error, no scan) shows the beam state as unknown, not the last confirmed BLOCKED',
          not ok and 'Beam ?' in status_text() and ui.fmManual.text() == 'Block / Pass' and not ui.fmManual.isChecked(),
          (ok, status_text(), ui.fmManual.text()))

    setup('fixes_scan', block_fail_on=(1,))  # the Block at the end of the scan does not arrive
    sent = []
    real_slot = m.on_fm_block_led

    def beam_slot(blocked):  # the beam state as the scan thread sends it (then the real slot)
        sent.append(blocked)
        real_slot(blocked)

    m.on_fm_block_led = beam_slot  # runScan connects the scan thread's signal to it
    ui.runButton.click()
    wait_idle()
    del m.on_fm_block_led
    check(f'a failed Block at the end of a scan: the scan thread sends unknown (beam states {sent}); the button and the '
          f'strip show it instead of the last confirmed PASS ({status_text().strip()})',
          sent == [False, None] and 'Beam ?' in status_text() and ui.fmManual.text() == 'Block / Pass'
          and not ui.fmManual.isChecked(), (sent, status_text(), ui.fmManual.text()))

    setup('collide')
    folder = Path(m.dataSave_path)  # this scenario's start-up folder, which runScan keeps
    with h5py.File(folder / 'fixed_name.h5', 'w') as f:
        f.create_dataset('marker', data=7)
    m.setup_dataFile_Name = lambda add_str=None: 'fixed_name'
    try:
        idle = run_queue([config('q_collide.json', 10.0, 5.0, 45.0, 22.5, 'coll')])
    finally:
        del m.setup_dataFile_Name
    with h5py.File(folder / 'fixed_name.h5', 'r') as f:
        kept = 'marker' in f and int(f['marker'][()]) == 7
    check('a data file whose name exists already goes to name_2.h5; the old file is kept',
          idle and kept and (folder / 'fixed_name_2.h5').exists() and 'Data file: fixed_name_2.h5' in scanlog(),
          sorted(p.name for p in folder.glob('*.h5')))

    tip = ui.queueScanConfig.toolTip()
    check('the Queue Conf. tooltip names one scan per file, one data file per temperature point and the order window',
          'one scan each' in tip and 'one data file per point' in tip and 'order window' in tip, tip[:240])

    setup('numbering', stage_delay=0.005)
    ui.rotary2StepNO.setValue(1)  # one plate state: one sweep
    ui.stage2Step1.setValue(1); ui.stage2Step1NO.setValue(3)  # two segments: 1 um x 3, then 2 um x 2
    ui.stage2Step2.setValue(2); ui.stage2Step2NO.setValue(2)
    strip, boxes = [], []
    real_update = m.update_curr_stepNOs

    def after_point(point):  # the strip and the Curr.NO box after every scan point (the real slot first)
        real_update(point)
        found = re.findall(r'Stage2 (\d+)/(\d+)', status_text())
        strip.append('/'.join(found[0]) if found else None)
        boxes.append(ui.stage2CurrStepNO.value())

    m.update_curr_stepNOs = after_point  # runScan connects the scan thread's signal to it
    m.runScan()
    wait_idle()
    del m.update_curr_stepNOs
    check(f'a two-segment Stage2 scan (1 um x 3, then 2 um x 2): the strip counts the points 1..5 of 5 {strip}; Curr.NO '
          f'keeps the numbers per segment {boxes}',
          strip == [f'{k}/5' for k in range(1, 6)] and boxes == [1, 2, 3, 1, 2], (strip, boxes))


scenario('review fixes', review_fixes)

# ---- 9. review follow-ups (v3.6) ----
class PowerMeter:
    """Like thorlabs_PM100D as Record uses it."""
    def measure_power(self):
        return 0.001

    def get_wavelength_nm(self):
        return 800.0


def known_start():
    ui.iPos2.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(45.0)  # a scenario before may leave others


def temperature_setup(itc=None):
    m.mercuryiTC, m.uid_TEMP, m.uid_HTR = itc or MercuryiTC(), 'MB1.T1', 'MB0.H1'
    ui.activeiTC.setChecked(True); ui.ScanT.setChecked(True)
    ui.T_stab_cnt.setValue(1); ui.WaitSamStable.setValue(0); ui.Tolerance.setValue(0.3)
    m.tp_manager.temp_sequence = [300.0]
    m.tp_manager.update_list_widget()


def temperature_cleanup():
    m.mercuryiTC = None
    ui.activeiTC.setChecked(False); ui.ScanT.setChecked(False)
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()


def ramp_block_fails():
    """A Block that fails before a temperature change: no ramp with the sample exposed."""
    setup('rampblock', block_fail_on=(1,))
    known_start()
    FAKE_FM[0].pos = 1  # the beam passes, as after an alignment
    temperature_setup()
    itc = m.mercuryiTC
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        temperature_cleanup()
    fm = [t for d, t in calls if d == 'flipmount']
    log = scanlog()
    check('a Block that fails before a temperature change aborts the scan: no ramp, no data file, the end Block is sent',
          idle and not itc.setpoints and not files() and fm == [2, 2] and FAKE_FM[0].pos == 2
          and 'Scan aborted: AutoBlock could not block the beam before the change to 300.0 K' in log,
          (itc.setpoints, [p.name for p in files()], fm, [l for l in log.splitlines() if 'abort' in l.lower()]))


scenario('ramp block', ramp_block_fails)


def record_setup():
    m.powermeter = PowerMeter()
    for box in ('activePowerMeter', 'pmRecord'):
        getattr(ui, box).setChecked(True)
    ui.pmSettle.setValue(ui.pmSettle.minimum())
    ui.pmAvgNO.setValue(1)


def record_cleanup():
    for box in ('activePowerMeter', 'pmRecord'):
        getattr(ui, box).setChecked(False)
    m.powermeter = None


def record_block_fails():
    """A Block that fails for Record (no temperature scan): no Pass, the queue stops."""
    setup('recordblock', block_fail_on=(1,))
    FAKE_FM[0].pos = 1
    record_setup()
    try:
        paths = [config('q_rec1.json', 10.0, 5.0, 45.0, 22.5, 'recA'), config('q_rec2.json', 10.0, 5.0, 90.0, 22.5, 'recB')]
        idle = run_queue(paths)
    finally:
        record_cleanup()
    fm = [t for d, t in calls if d == 'flipmount']
    log = scanlog()
    check('a Block that fails for Record aborts the scan before Pass, the queue stops, the end Block is sent',
          idle and not files() and fm == [2, 2] and FAKE_FM[0].pos == 2
          and 'Pump power NOT recorded: the beam could not be blocked' in log
          and 'Queue stopped at scan 1/2 (q_rec1.json): scan aborted (Record could not block the beam)' in log,
          ([p.name for p in files()], fm, [l for l in log.splitlines() if 'Queue' in l or 'Pump' in l or 'abort' in l.lower()]))


scenario('record block', record_block_fails)


def record_block_fails_temperature():
    """Record after a temperature point's soak finds the beam passing (the mount flipped during the ramp) and cannot
    block it: no Pass, no data file."""
    class FlippingiTC(MercuryiTC):
        def set_temp_point(self, uid, target):
            FAKE_FM[0].pos = 1  # the mount flips to Pass while the temperature changes
            return super().set_temp_point(uid, target)

    setup('recordtemp', block_fail_on=(2,))  # Block 1: before the ramp; Block 2: Record's, which does not arrive
    known_start()
    record_setup()
    temperature_setup(FlippingiTC())
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        temperature_cleanup()
        record_cleanup()
    fm = [t for d, t in calls if d == 'flipmount']
    check('after a temperature point: a Block that fails for Record aborts before the Pass; the end Block is sent',
          idle and fm == [2, 2, 2] and not files() and FAKE_FM[0].pos == 2
          and 'Scan aborted: Record could not block the beam' in scanlog(), (fm, [p.name for p in files()]))


scenario('record temp', record_block_fails_temperature)


class PeakLockin(Lockin):
    """Adds the Stage2 peak search's single read; stop_at: the read at which Stop is pressed (what stopscan sets)."""
    def __init__(self, stop_at=None):
        super().__init__()
        self.stop_at, self.peak_reads = stop_at, []

    def get_x(self):
        self.peak_reads.append(FAKE_FM[0].pos)
        if len(self.peak_reads) == self.stop_at:
            m.stop_flag = True
        return float(len(self.peak_reads) == 50)  # a peak at the 50th position


def peak_run(name, stop_at=None, ref_block=False):
    """A 1D_THz scan at one temperature point (MO's Stage2 peak search runs after the Pass)."""
    setup(name)
    known_start()
    ui.scanMode.setCurrentText('1D_THz')
    ui.fmRefBlock.setChecked(ref_block)
    temperature_setup()
    m.lockin1 = PeakLockin(stop_at)
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        temperature_cleanup()
        ui.fmRefBlock.setChecked(False)
        ui.scanMode.setCurrentText('THz_Scan')
    return idle, m.lockin1.peak_reads, [t for d, t in calls if d == 'flipmount'], scanlog()


def stop_during_peak_search():
    idle, peak, fm, log = peak_run('peakstop', stop_at=5)
    check(f'Stop during the Stage2 peak search ends it at once ({len(peak)} of 201 reads, the beam passing) and the end '
          f'Block follows; no data file',
          idle and len(peak) == 5 and set(peak) == {1} and fm == [2, 1, 2] and FAKE_FM[0].pos == 2 and not files()
          and 'Scan stopped by user' in log, (len(peak), fm, [p.name for p in files()]))


scenario('peak stop', stop_during_peak_search)


def reference_no_peak_search():
    idle0, peak0, _, log0 = peak_run('peakref0')
    idle1, peak1, fm1, log1 = peak_run('peakref1', ref_block=True)
    check(f'Ref. Block in 1D_THz: no Stage2 peak search ({len(peak1)} reads; {len(peak0)} without Ref. Block), logged; '
          f'every flip mount move a Block {fm1}',
          idle0 and idle1 and len(peak0) == 201 and 'Stage2 peak tracking: peak at' in log0 and not peak1
          and set(fm1) == {2} and 'Stage2 peak tracking: off (Ref. Block: the beam is blocked)' in log1)


scenario('peak ref', reference_no_peak_search)


def unticked_rotary_scan():
    """Independent rotaries: an unticked Rotary3 that keeps 2 states in its boxes adds no points."""
    setup('unticked')
    known_start()
    ui.rotary3StepNO.setValue(2)
    try:
        m.runScan()
        idle = wait_idle()
        status = dict(getattr(m, '_status_totals', {}))
    finally:
        ui.rotary3StepNO.setValue(1)
    shape = None
    if idle and len(files()) == 1:
        with h5py.File(files()[0], 'r') as f:
            shape = f['lockin1_X'].shape
    check(f'Independent: an unticked Rotary3 with 2 states adds no points (data {shape}, {len(reads)} reads, strip {status})',
          shape is not None and shape[4] == 2 and len(reads) == 2 * POINTS and 'pol' not in status
          and status.get('rotary2') == 2)


scenario('unticked rotary', unticked_rotary_scan)


def reading_boxes():
    """During a scan the Lock-in reading boxes show the scan's readings, not a value from before it."""
    setup('readings')
    known_start()
    ui.realDisChart1Num.setText('stale1')
    ui.realDisChart2Num.setText('stale2')
    m.runScan()
    idle = wait_idle()
    shown = (ui.realDisChart1Num.text(), ui.realDisChart2Num.text())
    check(f'the reading boxes during a scan: Lock-in 1 shows its scan reading, the unused Lock-in 2 keeps its box {shown}',
          idle and shown == ('1.0000e+00', 'stale2'))


scenario('reading boxes', reading_boxes)


class StopOnBlock(FlipMount):
    """Stop is pressed while the mount moves to Block for the first time."""
    def move_to(self, target):
        if target == 2 and self.blocks == 0:
            m.stop_flag = True  # what Stop sets, pressed while the mount moves
        super().move_to(target)


def stop_during_ramp_block():
    """Stop pressed while the mount moves to Block before a temperature change: no ramp follows."""
    setup('rampstop')
    known_start()
    m.flipmount = FAKE_FM[0] = StopOnBlock()
    temperature_setup()
    itc = m.mercuryiTC
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        temperature_cleanup()
    check('Stop pressed during the Block before a temperature change: no ramp, no data file, the scan stops blocked',
          idle and not itc.setpoints and not files() and 'Scan stopped by user' in scanlog() and FAKE_FM[0].pos == 2,
          (itc.setpoints, [p.name for p in files()]))


scenario('ramp stop', stop_during_ramp_block)


def stop_at_last_peak_read():
    idle, peak, fm, log = peak_run('peaklast', stop_at=201)
    check('Stop during the last read of the Stage2 peak search: its result is not used (no peak logged, no data file)',
          idle and len(peak) == 201 and fm == [2, 1, 2] and not files() and 'Stage2 peak tracking: peak at' not in log
          and 'Scan stopped by user' in log, (len(peak), fm, [p.name for p in files()]))


scenario('peak last', stop_at_last_peak_read)


def stop_during_peak_settle():
    """Stop pressed while Stage2 moves in the search, with a 3 s settle wait (Lock-in 1 Wait): the wait ends at once."""
    marks = {}

    class StopPM500(PM500):
        def go_and_wait_abs(self, axis, pos_um, timeout=10.0):
            super().go_and_wait_abs(axis, pos_um, timeout)
            if FAKE_FM[0].pos == 1 and 'stop' not in marks:  # the beam passes: the search's moves
                marks['moves'] = marks.get('moves', 0) + 1
                if marks['moves'] == 3:
                    marks['stop'] = time.monotonic()
                    m.stop_flag = True

    class TimedMount(FlipMount):
        def move_to(self, target):
            if target == 2 and 'stop' in marks and 'block' not in marks:
                marks['block'] = time.monotonic()
            super().move_to(target)

    setup('peaksettle')
    known_start()
    ui.scanMode.setCurrentText('1D_THz')
    ui.wait1.setValue(3000)
    temperature_setup()
    m.stage2 = StopPM500()
    m.flipmount = FAKE_FM[0] = TimedMount()
    m.lockin1 = PeakLockin()
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        temperature_cleanup()
        ui.wait1.setValue(0)
        ui.scanMode.setCurrentText('THz_Scan')
    gap = marks['block'] - marks['stop'] if 'block' in marks and 'stop' in marks else None
    check(f'Stop during a search move with a 3 s settle wait: the end Block follows in {gap if gap is None else round(gap, 2)} s '
          f'(< 1.5 s), {len(m.lockin1.peak_reads)} reads, no data file',
          idle and gap is not None and gap < 1.5 and len(m.lockin1.peak_reads) == 2 and not files())


scenario('peak settle', stop_during_peak_settle)


def reading_boxes_both():
    """Both lock-ins used, Lock-in 1's last read fails: nan and Lock-in 2's reading; outside a scan the slot leaves them."""
    setup('readings2', read_fail_on=(2 * POINTS,))
    known_start()
    ui.activeLockin2.setChecked(True)
    m.lockin2 = Lockin()
    try:
        m.runScan()
        idle = wait_idle()
        shown = (ui.realDisChart1Num.text(), ui.realDisChart2Num.text())
        m.update_lockin_charts({'l1x': 5.0, 'l2x': 6.0})  # not from a scan: the boxes stay Realtime's
        after = (ui.realDisChart1Num.text(), ui.realDisChart2Num.text())
    finally:
        ui.activeLockin2.setChecked(False)
        m.lockin2 = None
    check(f'the reading boxes: a failed last read shows nan, Lock-in 2 its reading {shown}; outside a scan the slot '
          f'leaves them {after}', idle and shown == ('nan', '1.0000e+00') and after == shown)


scenario('reading boxes 2', reading_boxes_both)


# ---- 10. the save folder chosen with "..." (Browse) ----
def browse_save_folder():
    setup('browse')
    before = Path(m.dataSave_path)  # the folder in use before Browse (this scenario's start-up folder)
    chosen = TMP / 'browse_chosen'  # not a "_day" folder: files() and scanlog() do not look there
    chosen.mkdir()
    today = datetime.now().strftime('%Y-%m-%d')
    real_dir, real_save = vars(QFileDialog)['getExistingDirectory'], vars(QFileDialog)['getSaveFileName']
    suggested = []
    try:
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: chosen.as_posix())  # with /, as Qt returns it
        ui.browseButton.click()
        check('Browse: the save path box shows the chosen folder, and the program saves there',
              ui.dataSavePath.text() == chosen.as_posix() and m.dataSave_path == chosen.as_posix(),
              (ui.dataSavePath.text(), m.dataSave_path))
        probe = f'browse probe {time.time()}\n'
        m.mirror_console_text(probe)  # what the console mirror streams call for every print (the terminal echo left out)
        live, old_live = chosen / f'LiveProcess_{today}.txt', before / f'LiveProcess_{today}.txt'
        in_chosen = live.exists() and probe in live.read_text(encoding='utf-8')
        in_before = old_live.exists() and probe in old_live.read_text(encoding='utf-8')
        check('after Browse the Live Process file is written in the chosen folder', in_chosen and not in_before,
              (in_chosen, in_before))
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (suggested.append(a[2]), ('', ''))[1])  # Cancel
        ui.exportScanConfig.click()
        check('after Browse Exp. Conf. suggests a file in the chosen folder',
              len(suggested) == 1 and Path(suggested[0]).parent == chosen, suggested)
        paths = [config('q_br1.json', 10.0, 5.0, 45.0, 22.5, 'brA'), config('q_br2.json', 12.0, 30.0, 56.25, 22.5, 'brB')]
        idle = run_queue(paths)
        h5 = sorted(p.name for p in chosen.glob('*.h5'))
        logs = [p.name for p in chosen.glob('ScanLog_*.txt')]
        log = (chosen / f'ScanLog_{today}.txt').read_text(encoding='utf-8') if logs else ''
        left = sorted(p.name for p in before.iterdir() if p.suffix == '.h5' or p.name.startswith('ScanLog_'))
        check('a queue of 2 scans after Browse: both data files and the ScanLog in the chosen folder; nothing in the '
              'folder used before; no new date folder',
              idle and not warnings and len(h5) == 2 and logs == [f'ScanLog_{today}.txt']
              and 'Queue scan 1/2 (q_br1.json)' in log and 'Queue scan 2/2 (q_br2.json)' in log
              and f'Save folder : {chosen.as_posix()}' in log and not left and not folder_calls,
              (h5, logs, left, folder_calls, warnings))
        ui.saveScreenshot.click()
        pngs, old_pngs = sorted(p.name for p in chosen.glob('*.png')), sorted(p.name for p in before.glob('*.png'))
        check('the screenshot after the queue goes beside its last data file, in the chosen folder',
              pngs == [Path(m.fullFilePath).stem + '.png'] and not old_pngs and not warnings, (pngs, old_pngs, warnings))
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: '')  # Cancel
        ui.browseButton.click()
        kept = (ui.dataSavePath.text(), m.dataSave_path)
        next_second()
        ui.runButton.click()
        idle = wait_idle()
        h5_after = sorted(p.name for p in chosen.glob('*.h5'))
        old_h5 = sorted(p.name for p in before.glob('*.h5'))
        check("a cancelled Browse keeps the chosen folder: the box, the save path and the next Run's data file",
              kept == (chosen.as_posix(), chosen.as_posix()) and idle and len(h5_after) == 3 and not old_h5,
              (kept, h5_after, old_h5))
    finally:
        QFileDialog.getExistingDirectory, QFileDialog.getSaveFileName = real_dir, real_save


scenario('browse', browse_save_folder)


passed = sum(results)
report(f"RESULT {Path(__file__).name} on {SRC.name}: {passed}/{len(results)} passed")
try:
    m.stop_console_mirror()
except Exception:
    pass
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
REAL.flush()
os._exit(0 if passed == len(results) else 1)
