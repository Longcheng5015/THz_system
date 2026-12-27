"""OPTP v5.0: the THz Emission PIStage v2.4-v2.7 changes adapted to OPTP in v4.9 (Queue Conf. and negative rotary steps;
Ref. Block, the order window, the Scan Queue box and the Block/Pass button; the status bar strip and read-only save
boxes; set-once settings on Inst. Config. and dimmed inactive instruments), with the real scan worker and fake
instruments that record every move.

1. The rotary step boxes take -99.99 .. 99.99 with 3 decimals (5.625 stays 5.625); every value in that range fits the
   box (native platform, real fonts), and a configuration with a negative step validates. Queue Conf. fits its text.
2. Queue Conf. runs the chosen configuration files one after another, in file-name order (set2 before set10). Each
   file's iPos1, iRot1, iRot2 and Rotary2 step reach its own .h5 file and the stages; AutoBlock passes before and
   blocks after every scan; all files go to the save folder of the first scan; ScanLog lines name each queued scan
   and the end of the queue. Two short scans with the same extra info keep two files. Between two queued scans only
   Stop, Exit and the like can be used, a dialog open then holds the next scan back, and Stop there ends the queue
   "after" the finished scan; the next scan starts more than 1 s after the previous scan thread ended (measured). A Run
   without a queue still updates the date folder. A queue of the four OPTP modes runs each file in its own mode.
3. The queue stops, with a ScanLog line naming the scan and the beam blocked, on: a NaN reading in a finished scan,
   Stop, a failed move and a failed lock-in read (OPTP ends the scan with an error), a failed Pass, a scan whose plan
   is invalid (checked before runScan, so its dialog does not appear), an instrument disconnected after the queue
   started (a mail says so), and Exit. An invalid file, files that differ in AutoBlock or in the Pass channel, a file
   whose instruments are not connected, a Drift comp. file without TDS Ppos, or Cancel in the order window start
   nothing. When Run refuses a queued scan after all (its own plan check), the queue stops and the controls come
   back. A queue stopped between scans sends its own mail (the real Notify code, a fake send_mail).
4. Drift comp. (OPTP): queued files with it on run their peak search around their own TDS Ppos without the question
   a single Run asks; the order window says so; a single Run still asks (with Ref. Block there is no Drift comp.:
   only the Ref. Block question, no peak search).
5. Beam history: every confirmed Pass and Block of a scan is a dated ScanLog line (manual moves are not). A Block that
   fails at the end of a scan stops the queue and the result says "beam NOT blocked".
6. Ref. Block blocks at OPTP's own Pass points: without a temperature scan before the measurement, with 'Pass -> Soak'
   after the stabilization (before the soak), with 'Soak -> Pass' after the soak, and no beam settle wait follows
   (the beam stays blocked); beam_blocked = 1 / 0 in the data
   files; a failing Ref. Block aborts and stops the queue; it needs AutoBlock (queue and Run); a Run with it on is
   confirmed first; the recipe field is written only when on and old recipes load. The order window (the real
   dialog) moves files with Up and OK / Cancel. The Scan Queue box marks running / finished / stopping scans. The
   Block/Pass button is pressed (orange) while the beam passes, unknown after a failed move and read; no beam LED.
7. The status bar: queue position, each scanning axis k/N with N from the step boxes by the planner's rule (segments,
   step 0), several rotaries as one "Pol k/N", the beam state and the time; "last scan" afterwards. Save Name and the save path are read-only readouts as high as the line edit beside
   them, and the "..." button is square.
8. The Pass channel and Record settle / average on Inst. Config. > PM config (the iTC settings stay); still recipe fields,
   disabled during a scan; the Flip Mount and Power Meter rows fit their texts and leave no blank where the moved boxes
   were; the window keeps its sizes. Inactive instrument boxes have a grey title and labels, the grey of the window's
   style rule (also after Imp. Conf.).
9. Review fixes (in place in v4.9): a failed flip mount move (also from the scan, through its signal), a move without
   a mount, a position read that fails on its own and Close Instr. show the beam state as unknown and clear Record's
   settle start, also after a failed end
   Block; a data file name that exists already gets _2 and the old file is kept; the Pol total follows the planner (an
   unticked rotary adds no states since v5.0, only ticked ones when coupled, Rotary2 with a calibration table); the
   Queue Conf. tooltip; a queue whose first recipe cannot start blocks a passing beam and says so in its stop line.
10. Review follow-ups (v5.0): a Block that fails before a temperature change, or for Record (also Record right after
   the stabilization with 'Pass -> Soak'), aborts the scan (no ramp, no Pass, no soak; the queue stops; the end Block
   is still sent); in Independent an unticked rotary that keeps several states adds no points (data file, reads,
   strip); Ref. Block has no Drift comp. (its recipe needs no TDS Ppos, no order-window note, no peak search) and no
   beam settle wait, and a Stop pressed during its Block still ends the scan there; during a scan the Lock-in
   reading boxes show the scan's readings (outside a scan the slot leaves them); a Stop pressed during the Block
   before a temperature change ends the scan before the ramp.

    python OPTP_System/tests/test_optp_queue.py [path to the GUI .py, default OPTP v5.0]

Set SYS_COM_MAIL_DIR to an empty folder for the run (the program lists the sender accounts at start-up).

No hardware, no mail. Native platform with the window off screen (the text-fit checks need the real fonts).
QSettings and data go to a temporary folder that is removed at the end.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'OPTP_System/OPTP_system_iTC_v5.0.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'optp_queue_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

import h5py
import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox, QPushButton

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='optp_queue_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)
SCENARIO = ['init']
folder_calls = []


def data_folder(self):
    """A new date folder on every call, as when a scan starts after midnight."""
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
START_STATUS = m._scan_status.text() if hasattr(m, '_scan_status') else None  # the strip right after start-up
START_DIM = {g: getattr(ui, g).property('inactive') for g in ('lockin1Group', 'stage1Group', 'rotary2Group', 'FlipMount')}
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


calls = []     # (device, target) of every move, in order; ('soak', flip mount position) when the sample soak starts
reads = []     # flip mount position at every lock-in SNAP? read
searches = []  # flip mount position at every peak-search read (get_x)
PEAK = [10.004]  # the Stage1 position of the THz peak that the drift compensation searches


class Stage1:
    """Like thorlabs_LinearStage_BBD202: move_to() returns nothing, position() reads back."""
    def __init__(self, delay=0.0):
        self.pos, self.delay = 10.0, delay

    def move_to(self, target):
        calls.append(('stage1', target))
        time.sleep(self.delay)
        self.pos = target

    def position(self):
        return self.pos

    def travel_limits(self):
        return 0.0, 220.0


class Stage2(Stage1):
    """The pump delay line, the same Thorlabs linear stage."""
    def move_to(self, target):
        calls.append(('stage2', target))
        self.pos = target


class Axis:
    """Like thorlabs_RotaryStage: move_to() returns nothing, position() reads back; a 360 deg axis wraps, any other
    refuses targets outside its travel. fail_on: 1-based move_to calls that raise."""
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
    """fail_on: 1-based SNAP? reads that raise (a GPIB timeout); nan_on: reads that return NaN. get_x(): the peak
    search's single read, a THz peak at PEAK mm on Stage1."""
    def __init__(self, fail_on=(), nan_on=()):
        self.fail_on, self.nan_on, self.snaps = set(fail_on), set(nan_on), 0
        self.sens, self.tc, self.phase = 23, 8, 0.0  # as SR830 (by index; phase in degrees): v5.1 sends and reads them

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
        if self.snaps in self.nan_on:
            return [float('nan')] * len(params)
        return [1.0, -1.0][:len(params)]

    def get_x(self):
        searches.append(FAKE_FM[0].pos if FAKE_FM[0] is not None else None)
        return float(np.exp(-((m.stage1.pos - PEAK[0]) / 0.005) ** 2))


class FlipMount:
    """Like thorlabs_MFF02: positions 1 and 2 (CH1 passes). pass_fail_on / block_fail_on: 1-based moves to pass /
    to block that do not arrive; block_raise_on: moves to block that raise."""
    def __init__(self, pass_fail_on=(), block_fail_on=(), block_raise_on=()):
        self.pos, self.pass_fail_on, self.block_fail_on, self.passes, self.blocks = 2, set(pass_fail_on), set(block_fail_on), 0, 0
        self.block_raise_on = set(block_raise_on)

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


class ReadFails:
    """A flip mount that moves but whose position cannot be read back."""
    def move_to(self, position):
        calls.append(('flipmount', position))

    def position(self):
        raise OSError('simulated read error')


class StabilizedAtOnce:
    """Stand-in for the iTC stabilization thread: the temperature is reached at once."""
    stab_success = True

    def wait(self, *args):
        return True

    def isRunning(self):
        return False

    def request_stop(self):
        pass


POINTS = 5  # Stage1 points per angle
CFG = TMP / 'configs'
CFG.mkdir()
mails = []  # results of every Notify call (the real mail is not sent)
FAKE_FM = [None]  # the flip mount fake of the current scenario
m.send_scan_notification = lambda result, block, scan=True: mails.append((result, scan))
real_soak, real_settle = m.wait_sample_stable, m.wait_beam_stable
orders, notes, ORDER = [], [], [None]  # the order window: files shown, its note; ORDER: None = accept, 'cancel', or indices


def fake_order(entries, note=''):
    orders.append([os.path.basename(path) for path, _ in entries])
    notes.append(note)
    return None if ORDER[0] == 'cancel' else (list(range(len(entries))) if ORDER[0] is None else list(ORDER[0]))


m.ask_queue_order = fake_order


def press_run_if_waiting():
    """v5.1: a Queue Conf. queue waits for Run. Connected after the program's own slot, so it runs once the queue
    is set up; on earlier versions (no queue_waiting) it does nothing."""
    if getattr(m, 'queue_waiting', lambda: False)():
        ui.runButton.click()


ui.queueScanConfig.clicked.connect(press_run_if_waiting)


def soak(thread=None):  # the real soak (0 min), with the flip mount position when it starts
    calls.append(('soak', FAKE_FM[0].pos))
    return real_soak(thread)


m.wait_sample_stable = soak


def settle(thread=None):  # the real beam settle wait (0 min), with the flip mount position when it starts
    calls.append(('settle', FAKE_FM[0].pos))
    return real_settle(thread)


m.wait_beam_stable = settle


def setup(name, rot2_fail_on=(), pass_fail_on=(), stage_delay=0.0, read_fail_on=(), nan_on=(), block_fail_on=(),
          block_raise_on=()):
    SCENARIO[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeRot1', 'activeRot2', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    # independent rotaries: the filter has 1 state and the plate 2 (coupled mode needs equal numbers)
    for box in ('activeStage2', 'activeRot3', 'activeLockin2', 'activeiTC', 'ScanT', 'activePowerMeter', 'pmRecord',
                'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2', 'driftComp', 'passOrder'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)
    if hasattr(ui, 'fmRefBlock'):  # v4.9; a scenario may leave it on
        ui.fmRefBlock.setChecked(False)
    ui.TDS_Ppos.setValue(ui.TDS_Ppos.minimum())  # 'Not set'
    for box, value in (('R1_step', 3), ('R1_pts', 5), ('R2_step', 1), ('R2_pts', 5), ('beamSettle', 0),
                       ('WaitSamStable', 0), ('wait1', 0), ('wait2', 0)):
        getattr(ui, box).setValue(value)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.stage1Step1.setValue(1)
    ui.stage1Step1NO.setValue(POINTS)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.stage2Step1.setValue(1); ui.stage2Step1NO.setValue(1)  # the planner counts an unticked Stage2's points too
    ui.stage2Step2NO.setValue(0); ui.stage2Step3NO.setValue(0)
    ui.rotary1StepNO.setValue(1)
    ui.rotary2StepNO.setValue(2)
    ui.rotary3StepNO.setValue(1)  # before v5.0 independent mode counted the states of an unticked rotary too
    ui.rotary1Step.setValue(0.5)  # a scenario may leave a step of 0
    ui.rotary2Step.setValue(22.5)
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    m.cali_table = None
    m.stage1, m.stage2 = Stage1(stage_delay), None
    m.rotary1 = Axis('rotary1', 0.0, 50.0)  # the filter slide (MTS50)
    m.rotary2 = Axis('rotary2', 0.0, 360.0, rot2_fail_on)  # the half-wave plate (PRM1)
    m.rotary3 = None
    m.lockin1, m.lockin2 = Lockin(read_fail_on, nan_on), None
    m.flipmount = FAKE_FM[0] = FlipMount(pass_fail_on, block_fail_on, block_raise_on)  # kept: checks read the fake itself
    m.powermeter = m.mercuryiTC = None
    m.itc_stab_thread = None
    m.is_custom_save_path = False
    calls.clear(); warnings.clear(); questions.clear(); folder_calls.clear(); mails.clear(); reads.clear()
    orders.clear(); notes.clear(); searches.clear(); infos.clear()


def config(name, ipos1, irot1, irot2, step2, ext, **changes):
    """Export the UI as a configuration (the real Exp. Conf. path), then apply changes to its parameters."""
    ui.iPos1.setValue(ipos1); ui.iRot1.setValue(irot1); ui.iRot2.setValue(irot2); ui.rotary2Step.setValue(step2)
    ui.ext_info.setText(ext)
    path = Path(m.export_scan_config(str(CFG / name)))
    if changes:
        payload = json.loads(path.read_text(encoding='utf-8'))
        payload['parameters'].update(changes)
        path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    return path


def three_sets():
    return [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
            config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB'),
            config('q_set3.json', 10.0, 5.0, 135.0, -22.5, 'setC')]


def wait_idle(timeout=25.0):
    """Process events until no queue and no scan runs (the next queued scan starts from a timer)."""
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


def data_flags():
    out = []
    for path in files():
        with h5py.File(path, 'r') as f:
            out.append(int(f['beam_blocked'][()]) if 'beam_blocked' in f else None)
    return out


def status_text():
    label = getattr(m, '_scan_status', None)
    return label.text() if label is not None else ''


def beam_shown():
    """The beam state as the Block/Pass button and the strip show it: (text, pressed, strip says 'Beam ?')."""
    return ui.fmManual.text(), ui.fmManual.isChecked(), 'Beam ?' in status_text()


UNKNOWN = ('Block / Pass', False, True)


def queue_rows():
    box = getattr(ui, 'queueList', None)
    return [box.item(i).text() for i in range(box.count())] if box is not None else []


def totals():
    """The strip totals for the UI as it stands."""
    return m.scan_status_totals()


def scenario(title, body):
    try:
        body()
    except Exception as e:
        check(f'{title}: runs', False, f'{type(e).__name__}: {e}')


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
    fits = {}
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(5):
        app.processEvents()
    for n in (1, 2, 3):
        b = getattr(ui, f'rotary{n}Step')
        for value in (-22.5, -99.99, 5.625, -5.625, 99.99):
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


# ---- 2. a complete queue ----
def complete_queue():
    setup('complete')
    a = config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA')
    b = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB')
    c = config('q_set10.json', 10.0, 5.0, 135.0, -22.5, 'setC')
    folder_calls.clear()
    idle = run_queue([c, a, b])  # the dialog's order is not the run order
    check('the files are shown in file-name order before the start (set2 before set10)',
          orders and orders[-1] == ['q_set1.json', 'q_set2.json', 'q_set10.json'], orders[-1:])
    check('the queue ends by itself, without a warning or a question', idle and not warnings and not questions,
          (warnings, questions))
    h5 = files()
    check('three data files', len(h5) == 3, [p.name for p in h5])
    expected = [('setA', 10.0, 5.0, 45.0, 22.5), ('setB', 12.0, 30.0, 56.25, 22.5), ('setC', 10.0, 5.0, 135.0, -22.5)]
    seen = []
    for path in h5:
        with h5py.File(path, 'r') as f:
            seen.append((next((e for e in ('setA', 'setB', 'setC') if e in path.name), path.name),
                         float(f['iPos1'][()]), float(f['iRot1'][()]), float(f['iRot2'][()]),
                         float(f['rotary2_array'][()][0][0]), int(np.isnan(f['lockin1_X'][()]).sum())))
    check('each file carries its own iPos1, iRot1, iRot2 and Rotary2 step, without NaN',
          [s[:5] for s in seen] == expected and all(s[5] == 0 for s in seen), seen)
    check('half-wave plate moves 45, 67.5 | 56.25, 78.75 | 135, 112.5 (negative step)',
          moves('rotary2') == [45.0, 67.5, 56.25, 78.75, 135.0, 112.5], moves('rotary2'))
    check('filter moves 5 | 30 | 5', moves('rotary1') == [5.0, 30.0, 5.0], moves('rotary1'))
    check('AutoBlock passes before and blocks after every scan', moves('flipmount') == [1, 2, 1, 2, 1, 2],
          moves('flipmount'))
    check('all files in the folder of the first scan, though the date folder changed',
          len(folder_calls) == 1 and all(p.parent == folder_calls[0] for p in h5), [str(p) for p in folder_calls])
    log = scanlog()
    check('ScanLog names each queued scan and the end of the queue',
          all(f'Queue scan {k}/3 ({n})' in log for k, n in ((1, 'q_set1.json'), (2, 'q_set2.json'), (3, 'q_set10.json')))
          and 'Queue finished: all 3 queued scans have run' in log)
    check('controls enabled after the queue', ui.runButton.isEnabled() and ui.queueScanConfig.isEnabled())
    text = status_text()
    check('status bar after the queue: beam blocked and the last scan time, no queue', 'Beam BLOCKED' in text
          and re.search(r'last scan 00:\d\d', text) and 'Queue' not in text and 'Stage1' not in text, text)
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
    before = len(folder_calls)
    m.runScan()
    wait_idle()
    check('a Run without a queue still updates the date folder', len(folder_calls) == before + 1, folder_calls)
    setup('subset')
    idle = run_queue([b, c])  # go on from a chosen set
    log = scanlog()
    check('queueing a subset runs only those files, numbered from 1',
          idle and len(files()) == 2 and 'Queue scan 1/2 (q_set2.json)' in log and 'Queue scan 2/2 (q_set10.json)' in log,
          [p.name for p in files()])


scenario('complete', complete_queue)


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
          f'files {[p.name for p in files()]}; log lines: ' + ' | '.join(l for l in log.splitlines() if 'Queue' in l))
    check(f'{label}: beam blocked at the end', FAKE_FM[0].pos == 2, moves('flipmount'))
    return log


scenario('nan', lambda: stop_case(
    'nan', 'NaN reading in scan 2', 2, 'Queue stopped at scan 2/3 (q_set2.json): 1 NaN point(s) in',
    setup_kwargs={'nan_on': (2 * POINTS + 3,)}))  # the 3rd read of scan 2 comes back as NaN
scenario('movefail', lambda: stop_case(
    'movefail', 'failed move in scan 2 (OPTP: scan error)', 2,
    'Queue stopped at scan 2/3 (q_set2.json): scan error: Error moving Rotary2 to 78.75 deg: simulated move failure',
    setup_kwargs={'rot2_fail_on': (4,)}))  # Rotary2 moves: 45 (start), 67.5 | 56.25 (start), 78.75 fails
scenario('readfail', lambda: stop_case(
    'readfail', 'failed lock-in read in scan 2 (OPTP: scan error)', 2,
    'Queue stopped at scan 2/3 (q_set2.json): scan error: Lock-in 1 read failed: simulated GPIB timeout',
    setup_kwargs={'read_fail_on': (2 * POINTS + 3,)}))


def press_stop():
    deadline = time.monotonic() + 10
    while not (m._scanning and len(calls) > 3) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    for _ in range(5):  # deliver the queued signals (the Pass) before reading the strip
        app.processEvents()
    check('Queue Conf. is disabled during a scan', not ui.queueScanConfig.isEnabled())
    box = getattr(ui, 'queueList', None)
    item = box.item(1) if box is not None and box.count() > 1 else None
    check('Scan Queue box: the running scan is green and bold',
          item is not None and item.background().color().getRgb()[:3] == (144, 238, 144) and item.font().bold(),
          item.text() if item is not None else 'no box')
    text = status_text()  # read at once: scan 1 must still be running when Stop is pressed below
    check('status bar during queued scan 1: queue position, Stage1 point of 5, Rot2 state of 2, beam passing, time',
          'Queue 1/3 q_set1.json' in text and re.search(r'Stage1 [0-5]/5', text) and re.search(r'Rot2 [0-2]/2', text)
          and 'Beam PASS' in text and re.search(r'\b00:0\d\b', text)
          and getattr(m, '_status_timer', None) is not None and m._status_timer.isActive(), text)
    m.stopscan()


scenario('stop', lambda: stop_case(
    'stop', 'Stop during scan 1', 1, 'Queue stopped at scan 1/3 (q_set1.json): stopped by user; 2 queued scan(s) not run',
    setup_kwargs={'stage_delay': 0.1}, during=press_stop))  # scan 1 lasts > 1 s, also on a busy PC
scenario('stopmarks', lambda: check('Scan Queue box after Stop: scan 1 ✗, scans 2 and 3 not run',
                                    [r[:2] for r in queue_rows()[1:]] == ['✗ ', '  ', '  '], queue_rows()))
scenario('pass', lambda: stop_case(
    'pass', 'failed Pass in scan 2', 1,
    'Queue stopped at scan 2/3 (q_set2.json): scan aborted (AutoBlock could not let the beam pass)',
    setup_kwargs={'pass_fail_on': (2,)}))


def invalid_plan():
    stop_case('plan', 'invalid plan of scan 2 (filter target 60 outside 0 .. 50), checked before runScan', 1,
              'Queue stopped at scan 2/3 (q_set2.json): the scan could not start: Error: planned positions do not fit '
              'the stage travel.',
              configs=lambda: [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
                               config('q_set2.json', 12.0, 60.0, 56.25, 22.5, 'setB'),
                               config('q_set3.json', 10.0, 5.0, 135.0, -22.5, 'setC')])
    check('invalid plan of a queued scan: the queue warning names the scan, runScan\'s plan dialog does not appear, '
          'a mail says the queue stopped, the controls are back',
          any('2/3 (q_set2.json) could not start' in w for w in warnings)
          and not any('invalid scan plan' in w for w in warnings)
          and any(r.startswith('Queue stopped at scan 2/3') and not scan for r, scan in mails) and ui.runButton.isEnabled(),
          (warnings, mails))


scenario('plan', invalid_plan)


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


def run_refuses():
    """Run's own plan check refuses scan 2 although the check just before passed (a travel read that changed)."""
    setup('refusal')
    real_prepare, count = type(m).prepare_scan_plan, {}

    def changing_plan():
        k = getattr(m, '_scan_queue_number', 0)
        count[k] = count.get(k, 0) + 1
        if k == 2 and count[k] == 2:
            raise ValueError('Error: planned positions do not fit the stage travel (test)')
        return real_prepare(m)

    m.prepare_scan_plan = changing_plan
    idle = run_queue(three_sets())
    del m.prepare_scan_plan
    check('Run refusing a queued scan after all (its plan dialog): the queue stops at that scan, both not-run scans '
          'counted, the controls are back, beam blocked',
          idle and len(files()) == 1 and 'Queue stopped at scan 2/3 (q_set2.json): the scan did not start; 2 queued scan(s) '
          'not run' in scanlog() and any('invalid scan plan' in w for w in warnings) and ui.runButton.isEnabled()
          and FAKE_FM[0].pos == 2 and [r[:2] for r in queue_rows()[1:]] == ['✓ ', '✗ ', '  '],
          ([l for l in scanlog().splitlines() if 'Queue' in l], warnings, queue_rows()))


scenario('refusal', run_refuses)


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
            with_values.append(float(f['iPos1'][()]))
    check('two short queued scans with the same extra info keep two files', idle and sorted(with_values) == [10.0, 12.0],
          (idle, [p.name for p in files()], [l for l in scanlog().splitlines() if 'Queue' in l or 'Data file' in l or 'Scan ' in l]))
    names = [p.name for p in files()]
    gap = starts[1] - ends[0] if len(starts) > 1 and ends else None
    stamps = [name.split('_')[0] for name in names]
    # the gap itself, not the _2 that a name existing already gets: the two names differ in their seconds
    check(f'the next queued scan starts more than 1 s after the previous scan thread ended ({gap and round(gap, 2)} s), so the two '
          f'file names differ in their seconds {stamps}',
          gap is not None and gap >= 1.0 and len(set(stamps)) == 2 and not any(n.endswith('_2.h5') for n in names), (gap, names))


scenario('samename', same_extra_info)


def all_modes():
    """The NaN rule reads OPTP's own data layout: a complete scan in every OPTP mode leaves no NaN point."""
    setup('modes')
    ui.activeStage2.setChecked(True)
    m.stage2 = Stage2()
    ui.iPos2.setValue(50.0)
    ui.stage2Step1.setValue(2); ui.stage2Step1NO.setValue(3); ui.stage2Step2NO.setValue(0); ui.stage2Step3NO.setValue(0)
    ui.scanRepNO2.setValue(2); ui.ScanRepNO_R2.setValue(2)  # Stage2 repeats and polarization repeats
    paths, modes = [], ('THz_Scan', '1D_THz', 'POL_2D', '2D_THz')
    for k, mode in enumerate(modes, 1):
        ui.scanMode.setCurrentText(mode)
        paths.append(config(f'q_mode{k}.json', 10.0, 5.0, 45.0, 22.5, f'm{k}'))
    idle = run_queue(paths)
    shapes, nans = [], []
    for path in files():
        with h5py.File(path, 'r') as f:
            shapes.append(f['lockin1_X'].shape)
            nans.append(int(np.isnan(f['lockin1_X'][()]).sum()))
    check(f'a queue of the four OPTP modes with Stage2 and repeats runs through: no NaN point in a complete scan {shapes}',
          idle and len(shapes) == 4 and nans == [0] * 4 and 'Queue finished: all 4 queued scans have run' in scanlog(),
          (nans, [l for l in scanlog().splitlines() if 'Queue' in l]))
    names = [p.name for p in files()]  # the worker names each file after the mode it scans in
    headers = re.findall(r'Mode        : (\S+)', scanlog())
    check(f'each queued file ran in its own mode (file names {names}, ScanLog headers {headers})',
          len(names) == 4 and all(name.endswith(f'_{mode}_m{k}.h5') for k, (name, mode) in enumerate(zip(names, modes), 1))
          and headers == list(modes), (names, headers))


scenario('modes', all_modes)


def end_block_fails():
    setup('endblock', block_fail_on=(1,))  # the Block at the end of scan 1 does not arrive
    idle = run_queue(three_sets())
    log = scanlog()
    check('a failed Block at the end of scan 1: ScanLog line, the queue stops, the result says "beam NOT blocked"',
          idle and len(files()) == 1 and 'Beam BLOCK FAILED: flip mount did not reach position 2' in log
          and 'Queue stopped at scan 1/3 (q_set1.json): the beam could not be blocked at the end of the scan' in log
          and any(r == 'Scan finished - beam NOT blocked' for r, _ in mails),
          ([p.name for p in files()], [l for l in log.splitlines() if 'Beam' in l or 'Queue' in l], mails))
    check('after the failed end Block the button and the strip show the beam state as unknown (not the PASS of the '
          'scan), and Record\'s settle start is cleared', beam_shown() == UNKNOWN and m._fm_blocked_since is None,
          (beam_shown(), m._fm_blocked_since))


scenario('endblock', end_block_fails)


def wait_for_gap():
    """Wait until scan 1 has ended and scan 2 is due (the 1.1 s between two queued scans)."""
    deadline = time.monotonic() + 20
    while not (len(files()) == 1 and not m._scanning and getattr(m, '_scan_queue_total', 0)) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.002)
    return len(files()) == 1 and not m._scanning and bool(getattr(m, '_scan_queue_total', 0))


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


def queue_stop_mail():
    """The real Notify code: a queue stopped between two scans sends its own mail, without a ScanLog part."""
    setup('mail')
    sent = []

    def fake_send(account, recipients, subject, body):  # looked up in the program's namespace
        sent.append((recipients, subject, body))
        return True, 'sent (fake)'

    ns['send_mail'] = fake_send
    m._mail_accounts = {'sender@example.com': object()}
    for box, action in ((ui.notifySender, lambda: (ui.notifySender.clear(), ui.notifySender.addItem('sender@example.com'))),
                        (ui.notifyRecipient, lambda: ui.notifyRecipient.setText('user@example.com')),
                        (ui.activeNotify, lambda: ui.activeNotify.setChecked(True))):
        box.blockSignals(True)  # no login check (verify_mail_account)
        action()
        box.blockSignals(False)
    del m.send_scan_notification  # the real method of the class
    try:
        paths = three_sets()
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in paths], 'JSON (*.json)'))
        ui.queueScanConfig.click()
        in_gap = wait_for_gap()
        m.stopscan()
        wait_idle()
        deadline = time.monotonic() + 5
        while len(sent) < 2 and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
    finally:
        m.send_scan_notification = lambda result, block, scan=True: mails.append((result, scan))
        ns['send_mail'] = no_mail
        ui.activeNotify.blockSignals(True)
        ui.activeNotify.setChecked(False)
        ui.activeNotify.blockSignals(False)
    title = ui.windowTitle()
    stop = [s for s in sent if 'Queue stopped' in s[1]]
    scan = [s for s in sent if 'Scan finished' in s[1]]
    check('a queue stopped between scans mails its own result (subject "[title] Queue stopped after scan 1/3 ...", no '
          'ScanLog part); the finished scan 1 mailed its ScanLog block',
          in_gap and len(stop) == 1 and stop[0][1] == f'[{title}] Queue stopped after scan 1/3 (q_set1.json)'
          and 'ScanLog of this scan' not in stop[0][2] and 'stopped by user' in stop[0][2] and stop[0][0] == ['user@example.com']
          and len(scan) == 1 and 'ScanLog of this scan' in scan[0][2], [s[1] for s in sent])


scenario('mail', queue_stop_mail)


def refused():
    setup('refused')
    good = config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA')
    broken = CFG / 'q_broken.json'
    broken.write_text('{"format": "OPTP.scan_config"', encoding='utf-8')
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
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB', driftComp=True)  # TDS Ppos 'Not set'
    run_queue([good, other])
    check('a Drift comp. file without TDS Ppos starts nothing, and the warning names it (OPTP)',
          not files() and any('q_set2.json: Drift comp. needs TDS Ppos' in w for w in warnings) and not questions,
          (warnings, questions))
    ORDER[0] = 'cancel'
    run_queue([good])
    ORDER[0] = None
    check('Cancel in the order window starts nothing', not files() and not m._scanning)


scenario('refused', refused)


def exit_during_queue():
    setup('exit', stage_delay=0.1)
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'), config('q_set2.json', 12.0, 30.0, 56.25, 22.5, 'setB')]
    real_close, real_quit = m.closeInstruments, QApplication.quit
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
    m.closeInstruments, QApplication.quit = real_close, real_quit


scenario('exit', exit_during_queue)


# ---- 4. Drift comp. (OPTP) ----
def drift_queue():
    setup('drift')
    ui.driftComp.setChecked(True)
    ui.TDS_Ppos.setValue(10.0)  # the peak lies at 10.004 mm
    paths = [config('q_dc1.json', 9.99, 5.0, 45.0, 22.5, 'dc1'),
             config('q_dc2.json', 9.99, 30.0, 56.25, 22.5, 'dc2', TDS_Ppos=10.002)]  # each recipe its own reference
    idle = run_queue(paths)
    log = scanlog()
    starts = []
    for path in files():
        with h5py.File(path, 'r') as f:
            starts.append(round(float(f['iPos1'][()]), 3))
    check('Drift comp. queue: no question asked; each scan searches around its own TDS Ppos (10.000 -> 10.004, then '
          '10.002 -> 10.004, not the 10.004 that scan 1 found) and stores its compensated iPos1 (9.994, 9.992)',
          idle and not questions and log.count('Peak search: Ppos 10.000 -> 10.004 mm') == 1
          and log.count('Peak search: Ppos 10.002 -> 10.004 mm') == 1 and starts == [9.994, 9.992],
          (questions, starts, [l for l in log.splitlines() if 'Peak search' in l]))
    check(f'the order window says that the Drift comp. scans start without the question ({notes[-1:]!r})',
          notes and 'Drift comp. is on in 2 of these scans' in notes[-1])
    check('the peak search of a queued scan reads with the beam passing (AutoBlock passes before the search)',
          searches and set(searches) == {1}, sorted(set(searches)))
    ANSWER[0] = QMessageBox.No
    questions.clear()
    m.import_scan_config(str(paths[0]))
    ui.runButton.click()
    wait_idle()
    ANSWER[0] = QMessageBox.Yes
    check('a single Run with Drift comp. on still asks first (No starts nothing)',
          questions and questions[-1].startswith('Drift compensation is on') and len(files()) == 2, questions[-1:])
    ui.fmRefBlock.setChecked(True)
    questions.clear(); searches.clear(); reads.clear()
    ui.runButton.click()  # Yes to the Ref. Block question
    wait_idle()
    ui.fmRefBlock.setChecked(False)
    check('Ref. Block with Drift comp.: a Run asks only the Ref. Block question; no peak search (no Drift comp. with the '
          'beam blocked); every read with the beam blocked, beam_blocked 1',
          len(questions) == 1 and 'Ref. Block is on' in questions[0] and not searches
          and reads and set(reads) == {2} and len(files()) == 3 and data_flags()[-1] == 1,
          (questions, len(searches), sorted(set(reads)), data_flags()))
    ui.driftComp.setChecked(False)
    path = config('q_nodc.json', 10.0, 5.0, 45.0, 22.5, 'nodc')
    notes.clear()
    run_queue([path])
    check('no Drift comp. in the queue: no note in the order window', notes == [''], notes)


scenario('drift', drift_queue)


# ---- 6. Ref. Block at OPTP's Pass points; order window; Block/Pass button ----
def reference_scans():
    setup('reference')
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
             config('q_set2_bg.json', 12.0, 30.0, 56.25, 22.5, 'setB', fmRefBlock=True),
             config('q_set3.json', 10.0, 5.0, 135.0, -22.5, 'setC')]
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


def temperature_point(pass_soak: bool, ref_block: bool):
    """One scan at one temperature point (iTC stand-in stabilizes at once, soak and beam settle 0 min)."""
    setup(f'temp_{int(pass_soak)}{int(ref_block)}')
    m.mercuryiTC = object()
    m.tp_manager.temp_sequence = [300.0]
    m.tp_manager.update_list_widget()

    def goto(target_T, update_ui=True):
        m.itc_stab_thread = StabilizedAtOnce()
        return True
    m.iTC_goto_targetT = goto
    m.setup_pid_mode = lambda checked: True
    for box in ('activeiTC', 'ScanT'):
        getattr(ui, box).setChecked(True)
    ui.passOrder.setChecked(pass_soak)
    ui.fmRefBlock.setChecked(ref_block)
    m.runScan()
    idle = wait_idle()
    events = [(d, t) for d, t in calls if d in ('flipmount', 'soak', 'settle')]
    flags = data_flags()
    header = next((l for l in reversed(scanlog().splitlines()) if l.startswith('AutoBlock')), '')
    del m.iTC_goto_targetT, m.setup_pid_mode
    m.mercuryiTC, m.itc_stab_thread = None, None
    for box in ('activeiTC', 'ScanT', 'passOrder', 'fmRefBlock'):
        getattr(ui, box).setChecked(False)
    return idle, events, list(reads), flags, header


def reference_temperature():
    n = 2 * POINTS
    idle, events, rd, flags, header = temperature_point(True, False)
    check('temperature point, Pass -> Soak: Block, Pass, soak and beam settle with the beam passing, measure, Block (as v4.8)',
          idle and events == [('flipmount', 2), ('flipmount', 1), ('soak', 1), ('settle', 1), ('flipmount', 2)] and rd == [1] * n
          and flags == [0], (events, flags))
    idle, events, rd, flags, header = temperature_point(True, True)
    check('temperature point, Pass -> Soak with Ref. Block: the Block replaces the Pass before the soak, no beam settle '
          'wait (the beam stays blocked); every read blocked; beam_blocked 1; ScanLog header names both',
          idle and events == [('flipmount', 2), ('flipmount', 2), ('soak', 2), ('flipmount', 2)] and rd == [2] * n
          and flags == [1] and 'Pass → Soak, Ref. Block: the whole scan with the beam blocked' in header, (events, flags, header))
    idle, events, rd, flags, header = temperature_point(False, True)
    log = scanlog()
    check('temperature point, Soak -> Pass with Ref. Block: the Block replaces the Pass after the soak, no beam settle '
          'wait (header and event line say why); every read blocked',
          idle and events == [('flipmount', 2), ('soak', 2), ('flipmount', 2), ('flipmount', 2)] and rd == [2] * n
          and flags == [1] and 'Beam settle : none (Ref. Block: the beam is blocked)' in log
          and 'Beam settle: none (Ref. Block: the beam is blocked)' in log, (events, flags))


scenario('reftemp', reference_temperature)


def reference_block_fails():
    setup('refabort', block_raise_on=(2,))  # Block 1 ends scan 1; Block 2 is scan 2's Ref. Block and raises
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5, 'setA'),
             config('q_set2_bg.json', 12.0, 30.0, 56.25, 22.5, 'setB', fmRefBlock=True),
             config('q_set3.json', 10.0, 5.0, 135.0, -22.5, 'setC')]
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
    check('export: Ref. Block off leaves the field out (OPTP v4.8 loads the file); on writes fmRefBlock = true',
          'fmRefBlock' not in off['parameters'] and on['parameters'].get('fmRefBlock') is True,
          (sorted(set(on['parameters']) - set(off['parameters']))))


scenario('export', export_field)


def old_configuration():
    setup('oldconfig')
    path = config('q_old.json', 10.0, 5.0, 45.0, 22.5, 'setA')
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload['parameters'].pop('fmRefBlock', None)
    payload['application_version'] = '4.8'
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    imported = m.import_scan_config(str(path))
    idle = run_queue([path])
    check('a configuration saved by v4.8 (no Ref. Block) imports and queues as a normal scan',
          imported and idle and len(files()) == 1 and data_flags() == [0] and not warnings, (imported, warnings))


scenario('oldconfig', old_configuration)


def order_window():
    setup('order')
    entries = [('C:/x/q_a.json', False), ('C:/x/q_b_bg.json', True), ('C:/x/q_c.json', False)]
    dialog, listing = m._queue_order_dialog(entries, 'Drift comp. is on in 1 of these scans: ...')
    dialog.setAttribute(Qt.WA_DontShowOnScreen, True)
    up = next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Up')
    listing.setCurrentRow(2)
    up.click()
    up.click()
    order = [listing.item(r).data(Qt.UserRole) for r in range(listing.count())]
    texts = [listing.item(r).text() for r in range(listing.count())]
    label = ' '.join(l.text() for l in dialog.findChildren(QLabel))
    dialog.deleteLater()
    check('order window: Up twice moves the last file to the top; Ref. Block files are marked; the note is shown',
          order == [2, 0, 1] and texts[2] == 'q_b_bg.json   [beam blocked]' and 'Drift comp. is on in 1' in label,
          (order, texts, label))
    real_builder = m._queue_order_dialog

    def hidden_builder(entries, note=''):  # the real window, kept off the screen
        dialog, listing = real_builder(entries, note)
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
             config('q_set3.json', 14.0, 5.0, 135.0, -22.5, 'setC')]
    ORDER[0] = [2, 0, 1]
    idle = run_queue(paths)
    ORDER[0] = None
    starts = []
    for path in files():
        with h5py.File(path, 'r') as f:
            starts.append(float(f['iPos1'][()]))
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


def flip_mount_and_power_rows():
    fits, gaps, readout = {}, {}, {}
    sizes = {'open': OPEN, 'min': (ui.minimumSizeHint().width(), ui.minimumSizeHint().height()), 'max': (1920, 1032)}
    ui.tabWidget.setCurrentIndex(0)
    for label, size in sizes.items():
        ui.resize(*size)
        for _ in range(6):
            app.processEvents()
        for name, texts in (('AutoBlock', ['AutoBlock']), ('fmRefBlock', ['Ref. Block']),
                            ('fmManual', ['Block / Pass', 'Blocked', 'Pass']), ('pmZero', ['Zero']),
                            ('pmRecord', ['Record']), ('PM_realDisp', ['Realtime'])):
            w = getattr(ui, name)
            need = max(w.fontMetrics().horizontalAdvance(t) for t in texts) + 12
            fits[f'{label}:{name}'] = (need, w.width())
        # the 'active' box and the LED of the Power Meter row: the boxes that left the row must leave no blank
        box, led = ui.activePowerMeter, ui.PMLed
        gaps[label] = led.mapTo(ui, QPoint()).x() - box.mapTo(ui, QPoint()).x()
        readout[label] = ui.PowerMeterDisp.width()
    ui.resize(*OPEN)
    for _ in range(6):
        app.processEvents()
    bad = {k: v for k, v in fits.items() if v[0] > v[1]}
    check(f'Flip Mount and Power Meter rows: the texts fit at the opening, minimum and 1920 x 1032 sizes '
          f'(minimum window {sizes["min"][0]} x {sizes["min"][1]}, opening {OPEN[0]} x {OPEN[1]}, as v4.8)',
          not bad and sizes['min'] == (1585, 1009) and OPEN == (1684, 1009), bad or fits)
    check(f'Power Meter row: no blank where Record settle / average were (active box to LED {gaps} px, at most the '
          f'44 px of v4.8 at its opening size); the readout keeps 110 px {readout}',
          all(g <= 44 for g in gaps.values()) and set(readout.values()) == {110})


scenario('rows', flip_mount_and_power_rows)


# ---- 7. status bar strip, read-only save boxes ----
def status_and_save_boxes():
    label = getattr(m, '_scan_status', None)
    before = ui.minimumSizeHint().width()
    if label is not None:
        old = label.text()
        label.setText('Queue 16/16 ' + 'a_very_long_configuration_file_name_' * 6 + '.json  |  Stage1 9999/9999')
        for _ in range(5):
            app.processEvents()
        after = ui.minimumSizeHint().width()
        label.setText(old)
    else:
        after = None
    check(f'the status bar text never widens the window (minimum width {before} -> {after})', label is not None and after == before)
    check(f'the strip is filled at start-up ({START_STATUS!r})', START_STATUS is not None and 'Beam ?' in START_STATUS)
    setup('statuspoints')
    t = totals()
    m._scanning, m._status_totals, m._status_points = True, t, {}
    m.update_curr_stepNOs({'stage1_NO': 3, 'stage2_NO': None, 'rotary1_NO': 1, 'rotary2_NO': 2, 'rotary3_NO': None})
    text = status_text()
    m._scanning = False
    m.refresh_scan_status()
    check(f'status bar: totals from the step boxes {t}, the point numbers of each scan point ({text.strip()})',
          t == {'stage1': 5, 'rotary1': 1, 'rotary2': 2} and 'Stage1 3/5' in text and 'Rot2 2/2' in text and 'Rot1' not in text)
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
    ui.stage1Step1.setValue(1); ui.stage1Step1NO.setValue(3)
    ui.stage1Step2.setValue(0); ui.stage1Step2NO.setValue(5)
    ui.stage1Step3.setValue(2); ui.stage1Step3NO.setValue(2)
    ui.rotary2Step.setValue(0); ui.rotary2StepNO.setValue(3)
    t = totals()
    check(f'strip totals follow the planner: segments 1x3, 0x5, 2x2 give 5 points; a rotary with step 0 is one state {t}',
          t.get('stage1') == 5 and t.get('rotary2') == 1)
    setup('statusreset')
    m._status_points = {'stage1': 5, 'rotary2': 2}  # left over from an earlier scan
    m.runScan()
    text = status_text()  # before the new scan's first point
    wait_idle()
    check(f'a new scan starts the strip at point 0, and its timer stops when the scan ends ({text.strip()})',
          'Stage1 0/5' in text and 'Rot2 0/2' in text and not m._status_timer.isActive())


scenario('status', status_and_save_boxes)


def pol_status():
    setup('pol', stage_delay=0.02)
    ui.iRot1.setValue(0.0); ui.rotary1Step.setValue(30.0); ui.rotary1StepNO.setValue(2)  # the filter out / in
    seen, parts = set(), set()
    real_update = m.update_curr_stepNOs

    def after_point(numbers):  # the strip as it stands after every scan point (the real slot, then its text)
        real_update(numbers)
        text = status_text()
        seen.update(re.findall(r'Pol (\d)/4', text))
        parts.update(re.findall(r'(Rot\d) \d', text))

    m.update_curr_stepNOs = after_point  # runScan connects the scan thread's signal to it
    m.runScan()
    wait_idle()
    del m.update_curr_stepNOs
    check(f'two rotaries stepping together (independent, 2 x 2): the strip shows Pol 1..4 of 4, no per-rotary numbers '
          f'(seen {sorted(seen)}, rotary parts {sorted(parts)})', seen == {'1', '2', '3', '4'} and not parts)
    ui.Rot_stages_couple.setChecked(True)
    coupled = totals()
    ui.Rot_stages_couple.setChecked(False)
    check(f'coupled rotaries with 2 states each: Pol 2 states in total {coupled}', coupled.get('pol') == 2)


scenario('pol', pol_status)


# ---- 8. set-once settings on Inst. Config., dimmed inactive instruments ----
def moved_settings():
    homes = {'fmPassCh': 'configTab2', 'pmSettle': 'configTab2', 'pmAvgNO': 'configTab2',
             'waitiTC': 'groupBox', 'HeaterLim': 'groupBox', 'T_stab_cnt': 'groupBox'}  # groupBox: Mercury iTC
    where = {n: next((page for page in set(homes.values()) if getattr(ui, page, None) is not None
                      and getattr(ui, page).isAncestorOf(getattr(ui, n))), 'Scan tab / iTC box') for n in homes}
    tabs = [ui.configTabs.tabText(i) for i in range(ui.configTabs.count())]
    check(f'set-once settings on Inst. Config. > PM config, the iTC settings in the Mercury iTC box ({tabs})',
          where == homes and tabs == ['Peak search', 'PM config', 'Notify'], where)
    labels = {n: getattr(ui, n).text() for n in ('pmLabel_settle', 'pmLabel_avg', 'fmLabel_pass') if hasattr(ui, n)}
    check(f'PM config labels {labels}', labels == {'pmLabel_settle': 'Record settle (s)', 'pmLabel_avg': 'Record average (N)',
                                                    'fmLabel_pass': 'Flip mount pass'})
    m.set_ControlsEnabledDuringScan(True)
    during = {n: getattr(ui, n).isEnabled() for n in homes}
    m.set_ControlsEnabledDuringScan(False)
    after = all(getattr(ui, n).isEnabled() for n in homes)
    fields = [n for n in homes if n in m.SCAN_CONFIG_FIELDS]
    check('moved settings: disabled during a scan, enabled after it; the recipe fields among them stay recipe fields',
          not any(during.values()) and after and fields == ['fmPassCh', 'pmSettle', 'pmAvgNO', 'waitiTC', 'T_stab_cnt'],
          (during, fields))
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
    ui.configTabs.setCurrentIndex(0)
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
    def dim(group):
        g = getattr(ui, group)
        return g.property('inactive'), all(l.property('inactive') == g.property('inactive') for l in g.findChildren(QLabel))

    def darkest(label):
        for _ in range(3):
            app.processEvents()
        img = label.grab().toImage()
        return min(min(img.pixelColor(x, y).red(), img.pixelColor(x, y).green(), img.pixelColor(x, y).blue())
                   for x in range(img.width()) for y in range(img.height()))

    check(f'right after start-up the boxes OPTP ticks by default (Lock-in, Stage) are not dimmed, the others are {START_DIM}',
          START_DIM == {'lockin1Group': False, 'stage1Group': False, 'rotary2Group': True, 'FlipMount': True})
    setup('dim')  # Stage1, Rot1, Rot2, Lock-in 1, flip mount active; Stage2, Rot3, Lock-in 2, iTC, power meter not
    states = {g: dim(g) for g in ('stage1Group', 'stage2Group', 'rotary3Group', 'lockin2Group', 'FlipMount', 'groupBox')}
    check('inactive instrument boxes are dimmed (title and labels), active ones not',
          states == {'stage1Group': (False, True), 'stage2Group': (True, True), 'rotary3Group': (True, True),
                     'lockin2Group': (True, True), 'FlipMount': (False, True), 'groupBox': (True, True)}, states)
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(6):
        app.processEvents()
    pos = lambda g: (getattr(ui, g).mapTo(ui, QPoint()), getattr(ui, g).size())
    groups = ('stage1Group', 'stage2Group', 'rotary1Group', 'rotary3Group', 'lockin1Group', 'lockin2Group', 'FlipMount', 'groupBox_4')
    before = {g: pos(g) for g in groups}
    find = lambda g: next(l for l in getattr(ui, g).findChildren(QLabel) if 'iPos' in l.text())
    rule = re.search(r'\*\[inactive="true"\]\s*\{\s*color:\s*(#[0-9A-Fa-f]{6})', ui.styleSheet())  # the program's own grey
    rule_grey = rule.group(1).lower() if rule else None
    colours = tuple(find(g).palette().color(QPalette.WindowText).name() for g in ('stage2Group', 'stage1Group'))
    check(f'a dimmed label has the style rule\'s grey ({rule_grey}) at once, before any repaint (palette {colours[0]}; '
          f'active {colours[1]})', rule_grey is not None and colours == (rule_grey, '#000000'))
    grey, black = darkest(find('stage2Group')), darkest(find('stage1Group'))
    ui.activeStage2.setChecked(True)
    for _ in range(6):
        app.processEvents()
    after = {g: pos(g) for g in groups}
    lit = dim('stage2Group')
    check(f'ticking active undims at once and nothing moves; label text {grey} (dimmed) vs {black} (active) darkest grey level',
          lit == (False, True) and before == after and rule_grey is not None
          and grey >= min(QColor(rule_grey).red(), QColor(rule_grey).green(), QColor(rule_grey).blue()) - 12 and black <= 90,
          (lit, rule_grey, [g for g in groups if before[g] != after[g]]))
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
    path = config('q_dim.json', 10.0, 5.0, 45.0, 22.5, 'dim', activeStage2=False, activeRot3=True)
    m.import_scan_config(str(path))
    check('after Imp. Conf. (boxes set with their signals blocked) the dimming follows the file',
          dim('stage2Group') == (True, True) and dim('rotary3Group') == (False, True), (dim('stage2Group'), dim('rotary3Group')))


scenario('dimming', dimming)


# ---- 9. review fixes (in place in v4.9) ----
def unknown_beam_state():
    setup('unknown')
    m.set_flipmount_blocked(True)  # confirmed: blocked; Record's settle time counts from now
    since = m._fm_blocked_since
    m.flipmount = ReadFails()
    ok = m.set_flipmount_blocked(False)
    check('a failed flip mount move (read error) shows the beam state as unknown, not the last confirmed BLOCKED, and '
          'clears Record\'s settle start', since is not None and not ok and beam_shown() == UNKNOWN and m._fm_blocked_since is None,
          (since, ok, beam_shown(), m._fm_blocked_since))
    m.flipmount = FAKE_FM[0]
    m.set_flipmount_blocked(True)
    m.flipmount = ReadFails()
    thread = m.scan_Thread  # a finished scan thread: its beam signal is still connected to the button
    ok = m.set_flipmount_blocked(False, thread) if thread is not None else None
    for _ in range(5):
        app.processEvents()
    check("the same failure from the scan (thread given) reaches the button and the strip as unknown, through the scan's signal",
          thread is not None and ok is False and beam_shown() == UNKNOWN and m._fm_blocked_since is None, (ok, beam_shown()))
    m.flipmount = None
    m.show_flipmount_state(True)
    ok = m.set_flipmount_blocked(True)
    check('a move without a mount shows the beam state as unknown', not ok and beam_shown() == UNKNOWN, beam_shown())
    m.flipmount = ReadFails()
    m.show_flipmount_state(False)  # shown: passing
    ui.fmPassCh.setCurrentIndex(1)  # a new Pass channel: the program reads the mount again, and the read fails
    shown = beam_shown()
    ui.fmPassCh.setCurrentIndex(0)
    check('a position read that fails on its own (Pass channel changed) shows the beam state as unknown, not a guess',
          shown == UNKNOWN, shown)
    setup('closereset')
    m.set_flipmount_blocked(True)
    since = m._fm_blocked_since
    m.closeInstruments(only_active=True)  # the fakes have no close(): each is dropped with a warning, as a dead session
    check('Close Instr. shows the beam state as unknown and clears Record\'s settle start',
          since is not None and m.flipmount is None and beam_shown() == UNKNOWN and m._fm_blocked_since is None,
          (since, beam_shown(), m._fm_blocked_since))


scenario('unknown', unknown_beam_state)


def name_exists():
    setup('collide')
    folder = TMP / 'collide_day1'  # the folder the scan will use
    folder.mkdir(exist_ok=True)
    with h5py.File(folder / 'fixed_name.h5', 'w') as f:
        f.create_dataset('marker', data=7)
    m.setup_dataFile_Name = lambda add_str=None, thread=None: 'fixed_name'
    try:
        idle = run_queue([config('q_collide.json', 10.0, 5.0, 45.0, 22.5, 'coll')])
    finally:
        del m.setup_dataFile_Name
    with h5py.File(folder / 'fixed_name.h5', 'r') as f:
        kept = 'marker' in f and int(f['marker'][()]) == 7
    check('a data file whose name exists already goes to name_2.h5 (so named in the ScanLog); the old file and its marker are kept',
          idle and kept and (folder / 'fixed_name_2.h5').exists() and 'Data file: fixed_name_2.h5' in scanlog(),
          (sorted(p.name for p in folder.glob('*.h5')), [l for l in scanlog().splitlines() if 'Data file' in l]))


scenario('collide', name_exists)


def pol_totals_follow_planner():
    def pol_total(t):  # what the strip shows for the rotaries: Pol, or the one stepping rotary
        return t.get('pol') or max([v for k, v in t.items() if k.startswith('rotary')], default=1)

    setup('poltotal')
    ui.rotary3Step.setValue(0.3); ui.rotary3StepNO.setValue(2)  # Rotary3 unticked, with 2 states
    t, n_pol = totals(), m.prepare_scan_plan()['pol_plan']['N_pol']
    check(f'independent: an unticked Rotary3 with 2 states adds no states, as in the planner (Rot2 k/{n_pol}) {t}',
          'pol' not in t and t.get('rotary2') == 2 == n_pol, (t, n_pol))
    ui.Rot_stages_couple.setChecked(True); ui.activeRot1.setChecked(False)  # coupled: Rotary2 alone is ticked
    t, n_pol = totals(), m.prepare_scan_plan()['pol_plan']['N_pol']
    check(f'coupled: only the ticked rotaries count (Rot2 k/2, the planner {n_pol}) {t}',
          'pol' not in t and t.get('rotary2') == 2 == n_pol, (t, n_pol))
    ui.Rot_stages_couple.setChecked(False); ui.activeRot1.setChecked(True); ui.rotary3StepNO.setValue(1)
    ui.rotary1Step.setValue(5.0); ui.rotary1StepNO.setValue(4); ui.rotary2StepNO.setValue(3)  # 4 filter, 3 plate states
    ui.pol_cali_mode.setChecked(True)
    m.cali_table = ns['ScanDataCore'].build_cali_table(np.array([0.0, 10.0]), np.array([0.0, 360.0]), np.array([0.0, 0.0]),
                                                       np.array([1.0, 1.0]))
    try:
        t, n_pol = totals(), m.prepare_scan_plan()['pol_plan']['N_pol']
    finally:
        ui.pol_cali_mode.setChecked(False)
        m.cali_table = None
    check(f'with a calibration table Rotary2 sets the states (the planner {n_pol}), not the larger Rotary1 count {t}',
          pol_total(t) == 3 == n_pol, (t, n_pol))
    tip = ui.queueScanConfig.toolTip()
    check('the Queue Conf. tooltip names one data file per temperature point and the order window',
          'one data file per point' in tip and 'order window' in tip, tip[:240])


scenario('poltotal', pol_totals_follow_planner)


def first_scan_never_runs():
    """A queue that stops before its first scan ran: no scan worker blocks the beam at its end, so the queue does."""
    results_here = {}
    for label, kwargs in (('blocked', {}), ('not blocked', {'block_fail_on': (1,)})):
        setup('firstfail', **kwargs)
        FAKE_FM[0].pos = 1  # the beam passes, as after an alignment
        idle = run_queue([config('q_first.json', 10.0, 60.0, 45.0, 22.5, 'first')])  # Rotary1 at 60 mm: the slide ends at 50
        stop = next((r for r, _ in mails if r.startswith('Queue stopped at scan 1/1 (q_first.json)')), '')
        results_here[label] = (idle, files(), FAKE_FM[0].pos, stop, stop in ui.scanLogText.toPlainText())
    idle, h5, pos, stop, shown = results_here['blocked']
    check('a first recipe whose plan the queue rejects (Rotary1 at 60 mm on the 0-50 mm slide): no scan, the passing beam is '
          'blocked (AutoBlock on), and the stop line says so',
          idle and not h5 and pos == 2 and 'the scan could not start: Error: planned positions do not fit the stage travel' in stop
          and '; the beam was blocked' in stop and shown, (pos, stop))
    idle, h5, pos, stop, shown = results_here['not blocked']
    check('the same with a mount that does not arrive: the stop line says the beam could NOT be blocked',
          idle and not h5 and pos == 1 and '; the beam could NOT be blocked' in stop, (pos, stop))


scenario('firstfail', first_scan_never_runs)

# ---- 10. review follow-ups (v5.0) ----
class PowerMeter:
    """Like thorlabs_PM100D as Record uses it."""
    def measure_power(self):
        return 0.001

    def get_wavelength_nm(self):
        return 800.0


def temperature_run(goto_hook=None, boxes=()):
    """One Run at one temperature point (the iTC stand-in stabilizes at once); goto_hook runs when the ramp starts.
    Returns the temperatures ramped to."""
    ui.iPos1.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(45.0)  # a scenario before may leave a start outside the travel
    ramps = []
    m.mercuryiTC = object()
    m.tp_manager.temp_sequence = [300.0]
    m.tp_manager.update_list_widget()

    def goto(target_T, update_ui=True):
        ramps.append(target_T)
        if goto_hook:
            goto_hook()
        m.itc_stab_thread = StabilizedAtOnce()
        return True
    m.iTC_goto_targetT = goto
    m.setup_pid_mode = lambda checked: True
    for box in ('activeiTC', 'ScanT') + tuple(boxes):
        getattr(ui, box).setChecked(True)
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        del m.iTC_goto_targetT, m.setup_pid_mode
        m.mercuryiTC, m.itc_stab_thread = None, None
        m.tp_manager.temp_sequence = []
        m.tp_manager.update_list_widget()
        for box in ('activeiTC', 'ScanT') + tuple(boxes):
            getattr(ui, box).setChecked(False)
    return idle, ramps


def ramp_block_fails():
    """A Block that fails before a temperature change: no ramp with the sample exposed."""
    setup('rampblock', block_fail_on=(1,))
    FAKE_FM[0].pos = 1  # the beam passes, as after an alignment
    idle, ramps = temperature_run()
    fm = [t for d, t in calls if d == 'flipmount']
    log = scanlog()
    check('a Block that fails before a temperature change aborts the scan: no ramp, no data file, the end Block is sent',
          idle and not ramps and not files() and fm == [2, 2] and FAKE_FM[0].pos == 2
          and 'Scan aborted: AutoBlock could not block the beam before the change to 300.0 K' in log,
          (ramps, [p.name for p in files()], fm, [l for l in log.splitlines() if 'abort' in l.lower()]))


scenario('ramp block', ramp_block_fails)


def record_setup():
    m.powermeter = PowerMeter()
    for box in ('activePowerMeter', 'pmRecord'):
        getattr(ui, box).setChecked(True)
    ui.pmSettle.setValue(ui.pmSettle.minimum())
    ui.pmAvgNO.setValue(1)


def record_block_fails():
    """A Block that fails for Record (no temperature scan): no Pass, the queue stops."""
    setup('recordblock', block_fail_on=(1,))
    FAKE_FM[0].pos = 1
    record_setup()
    try:
        paths = [config('q_rec1.json', 10.0, 5.0, 45.0, 22.5, 'recA'), config('q_rec2.json', 10.0, 5.0, 90.0, 22.5, 'recB')]
        idle = run_queue(paths)
    finally:
        for box in ('activePowerMeter', 'pmRecord'):
            getattr(ui, box).setChecked(False)
        m.powermeter = None
    fm = [t for d, t in calls if d == 'flipmount']
    log = scanlog()
    check('a Block that fails for Record aborts the scan before Pass, the queue stops, the end Block is sent',
          idle and not files() and fm == [2, 2] and FAKE_FM[0].pos == 2
          and 'Pump power NOT recorded: the beam could not be blocked' in log
          and 'Queue stopped at scan 1/2 (q_rec1.json): scan aborted (Record could not block the beam)' in log,
          ([p.name for p in files()], fm, [l for l in log.splitlines() if 'Queue' in l or 'Pump' in l or 'abort' in l.lower()]))


scenario('record block', record_block_fails)


def record_block_fails_pass_soak():
    """'Pass -> Soak': Record right after the stabilization finds the beam passing (the mount flipped during the ramp)
    and cannot block it: no Pass, no soak, no data file."""
    setup('recordsoak', block_fail_on=(2,))  # Block 1: before the ramp; Block 2: Record's, which does not arrive
    record_setup()
    try:
        idle, ramps = temperature_run(goto_hook=lambda: setattr(FAKE_FM[0], 'pos', 1), boxes=('passOrder',))
    finally:
        for box in ('activePowerMeter', 'pmRecord'):
            getattr(ui, box).setChecked(False)
        m.powermeter = None
    events = [(d, t) for d, t in calls if d in ('flipmount', 'soak', 'settle')]
    check("'Pass -> Soak': a Block that fails for Record aborts before the Pass and the soak; the end Block is sent",
          idle and ramps == [300.0] and events == [('flipmount', 2)] * 3 and not files() and FAKE_FM[0].pos == 2
          and 'Scan aborted: Record could not block the beam' in scanlog(), (events, [p.name for p in files()]))


scenario('record soak', record_block_fails_pass_soak)


def unticked_rotary_scan():
    """Independent rotaries: an unticked Rotary3 that keeps 2 states in its boxes adds no points."""
    setup('unticked')
    ui.iPos1.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(45.0)  # a scenario before may leave a start outside the travel
    ui.rotary3Step.setValue(0.3)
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
    rot2 = [t for d, t in calls if d == 'rotary2']
    check(f'Independent: an unticked Rotary3 with 2 states adds no points (data {shape}, {len(reads)} reads, Rotary2 {rot2}, '
          f'strip {status})',
          shape is not None and shape[4] == 2 and len(reads) == 2 * POINTS and 'pol' not in status
          and status.get('rotary2') == 2)


scenario('unticked rotary', unticked_rotary_scan)


def reference_without_drift():
    """Ref. Block: no Drift comp. (no peak search with the pump blocked), so its recipe needs no TDS Ppos."""
    setup('refdrift')
    ui.driftComp.setChecked(True)  # TDS Ppos stays 'Not set'
    try:
        idle = run_queue([config('q_bgdc.json', 9.99, 5.0, 45.0, 22.5, 'bgdc', fmRefBlock=True)])
    finally:
        ui.driftComp.setChecked(False)
    log = scanlog()
    starts = []
    for path in files():
        with h5py.File(path, 'r') as f:
            starts.append(round(float(f['iPos1'][()]), 3))
    check("a Ref. Block recipe with Drift comp. on: queued without TDS Ppos, no order-window note, no peak search, the "
          "recipe's iPos1 (9.99), every read blocked, logged as off",
          idle and not warnings and notes == [''] and not searches and starts == [9.99] and set(reads) == {2}
          and 'Drift comp. : off (Ref. Block: the beam is blocked)' in log, (warnings, notes, len(searches), starts))


scenario('ref drift', reference_without_drift)


def reading_boxes():
    """During a scan the Lock-in reading boxes show the scan's readings, not a value from before it."""
    setup('readings')
    ui.iPos1.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(45.0)  # a scenario before may leave a start outside the travel
    ui.realDisChart1Num.setText('stale1')
    ui.realDisChart2Num.setText('stale2')
    m.runScan()
    idle = wait_idle()
    shown = (ui.realDisChart1Num.text(), ui.realDisChart2Num.text())
    check(f'the reading boxes during a scan: Lock-in 1 shows its scan reading, the unused Lock-in 2 keeps its box {shown}',
          idle and shown == ('1.0000e+00', 'stale2'))


scenario('reading boxes', reading_boxes)


class StopOnBlock(FlipMount):
    """Stop is pressed while the mount moves to Block for the stop_on-th time (1-based)."""
    def __init__(self, stop_on):
        super().__init__()
        self.stop_on = stop_on

    def move_to(self, target):
        if target == 2 and self.blocks + 1 == self.stop_on:
            m.stop_flag = True  # what Stop sets, pressed while the mount moves
        super().move_to(target)


def stop_during_ramp_block():
    """Stop pressed while the mount moves to Block before a temperature change: no ramp follows."""
    setup('rampstop')
    m.flipmount = FAKE_FM[0] = StopOnBlock(1)
    idle, ramps = temperature_run()
    check('Stop pressed during the Block before a temperature change: no ramp, no data file, the scan stops blocked',
          idle and not ramps and not files() and 'Scan stopped by user' in scanlog() and FAKE_FM[0].pos == 2,
          (ramps, [p.name for p in files()]))


scenario('ramp stop', stop_during_ramp_block)


def stop_during_reference_block():
    """'Soak -> Pass' with Ref. Block: Stop pressed during the Block that replaces the Pass ends the scan there, as the
    beam settle wait's own Stop check did before the wait was dropped for Ref. Block."""
    setup('refstop')
    m.flipmount = FAKE_FM[0] = StopOnBlock(2)  # Block 1: before the ramp; Block 2: Ref. Block, after the soak
    ui.fmRefBlock.setChecked(True)
    try:
        idle, ramps = temperature_run()
    finally:
        ui.fmRefBlock.setChecked(False)
    events = [(d, t) for d, t in calls if d in ('flipmount', 'soak', 'settle')]
    check('Ref. Block: Stop pressed during its Block ends the scan before the data file (no settle wait, no file)',
          idle and ramps == [300.0] and not files() and ('settle', 2) not in events and 'Scan stopped by user' in scanlog(),
          (events, [p.name for p in files()]))


scenario('ref stop', stop_during_reference_block)


def reading_boxes_both():
    """Both lock-ins used: each box shows its reading; outside a scan the slot leaves them."""
    setup('readings2')
    ui.iPos1.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(45.0)
    ui.activeLockin2.setChecked(True)
    m.lockin2 = Lockin()
    ui.realDisChart2Num.setText('stale2')
    try:
        m.runScan()
        idle = wait_idle()
        shown = (ui.realDisChart1Num.text(), ui.realDisChart2Num.text())
        m.update_lockin_charts({'l1x': 5.0, 'l2x': 6.0})  # not from a scan: the boxes stay Realtime's
        after = (ui.realDisChart1Num.text(), ui.realDisChart2Num.text())
    finally:
        ui.activeLockin2.setChecked(False)
        m.lockin2 = None
    check(f'the reading boxes with both lock-ins used {shown}; outside a scan the slot leaves them {after}',
          idle and shown == ('1.0000e+00', '1.0000e+00') and after == shown)


scenario('reading boxes 2', reading_boxes_both)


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
