"""OPTP Imaging v2.6: the THz Emission PIStage v2.4 - v2.8 changes as MO v3.6 has them (Queue Conf. and negative rotary
steps; Ref. Block, the order window, the Scan Queue box and the Block/Pass button; the status bar strip and read-only
save boxes; set-once settings moved to Inst. Config. and dimmed inactive instruments; the review fixes and the review
follow-ups), with the real scan worker and fake instruments that record every move. Stage1 (Thorlabs BBD202, mm) is the
swept THz delay line, as in Imaging's THz_Scan; Stage2 (BBD202) is the pump delay; Rotary1 / Rotary2 are the X / Y axes
of the image grid.

1. The rotary step boxes take -99.99 .. 99.99 with 3 decimals; every value fits the box (native platform, real fonts);
   a configuration with a negative step validates. The Queue Conf. button fits its text.
2. Queue Conf. runs the chosen configuration files one after another, shown in file-name order (set2 before set10).
   Each file's iPos1, iRot1, iRot2 and Rotary2 step reach its own .h5 file, its own image grid and the stages; AutoBlock
   passes before and blocks after every scan; all files go to the save folder set at start-up (runScan never changes
   it); ScanLog lines name each queued scan and the end of the queue. A Run without a queue and with Ref. Block off
   moves the flip mount and writes the datasets as v2.5 (plus beam_blocked with AutoBlock on) and keeps the folder. A
   queue of all five Imaging modes leaves no NaN point (the NaN rule reads Imaging's layout).
3. The queue stops, with a ScanLog line naming the scan and the beam blocked, on: a NaN point in a finished scan (failed
   move or failed lock-in read), Stop, a scan error (planned position outside the travel), an exception in the scan, a
   failed Pass, a scan that cannot start (a mail says so), a failed end Block, and Exit. Two short queued scans in the
   same mode keep two files more than 1 s apart. Between two queued scans only Stop, Exit and the image view can be
   used; a dialog holds the next scan back; Stop there ends the queue "after" the finished scan, and the real Notify code
   mails that. An invalid file, files that differ in AutoBlock or in the Pass channel, a file whose instruments are not
   connected, or Cancel in the order window start nothing.
5. Ref. Block blocks instead of passing at both Pass points: before the data file, and after each temperature point's
   stabilization (Imaging has no soak). beam_blocked = 1 / 0; a failing Ref. Block aborts and stops the queue; it needs
   AutoBlock; a Run with it on is confirmed first; an export with it off leaves the field out; recipes of v2.5 still
   load. The order window (the real dialog); the Block/Pass button pressed (orange) while the beam passes, "unknown"
   after a failed move and read; no beam LED; the Flip Mount / Power Meter rows fit their texts and leave no empty patch.
6. The status bar: queue position, each scanning axis's point out of its total, the beam state, the time; "last scan"
   afterwards; the totals follow the planner (segments, step 0, the rotaries as one "Pol k/N" as build_pol_states makes
   it in Imaging: POL_2D is not paired). Save Name and the save path are read-only readouts, the "..." button square.
7. The Pass channel and Record's settle / average are in Inst. Config. > PM config; dimmed inactive instrument boxes.
8. Review fixes: a failed flip mount move (and a failed connect, Close Instr.) shows the beam state as unknown; a data
   file is created with mode 'x' and gets _2 .. _999 only while the name exists; the Queue Conf. tooltip; the strip
   numbers of a two-segment Stage1 scan; a queue that never ran blocks the beam.
9. Review follow-ups: a Block that fails before a temperature change, or for Record, aborts the scan; a Stop during
   the Block before a temperature change ends it before the ramp; an unticked rotary that keeps several states adds no
   points (data, reads, strip, image grid); the Lock-in reading boxes show the scan's readings during a scan; Imaging
   runs no Stage1 peak search (switched off since v1.5), also not under Ref. Block.
10. Imaging's own measurement stays as it was: the loop order of 2D_IMG, POL_2D and 2D_THz, the image of a negative
   Rotary2 step.
11. The test's own review (Codex findings 7, 12 - 14): the complete flip mount command history of a failed Pass and of
   a failed Ref. Block (also one after a temperature stabilization); a lock-in whose readings depend on where the
   stages stand, and the XY image (the ImageItem's own data, drawn ascending) and the data file must show each grid
   point's own reading: negative X and Y steps, two queued grids of different size, a coupled grid with a
   calibration table; whether the plot draws each image over its grid (each pixel centred on its point); the recipe
   identifiers, a recipe written by v2.5's own code, v2.5's own validator, recipes of other systems refused; Manu.
   Cali. loading a real calibration file.
12. The "..." button (Browse): the folder chosen there is where the data files, the ScanLog, the Live Process
   file, the screenshot and the suggested export name go from then on, not only what the save path box shows;
   a cancelled dialog keeps it; no new date folder.

    python OPTP_System/tests/test_img_queue.py [path to the GUI .py, default OPTP Imaging v2.6]

No hardware, no mail. Native platform with the window off screen (the text-fit checks need the real fonts).
QSettings and data go to a temporary folder that is removed at the end.
"""
import ast
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import types
from datetime import datetime
from pathlib import Path

os.environ.setdefault('PYQTGRAPH_QT_LIB', 'PySide6')
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / 'OPTP_image_System/OPTP_iTC_image_v2.6.py')
os.chdir(SRC.parent)  # Imaging loads its .ui by a relative name
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'img_queue_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

import h5py
import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QTransform
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFileDialog, QLabel, QLayout, QMessageBox, QPushButton

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='img_queue_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)
PENDING = [0.0]  # when the last single-shot timer the program started fires (time.monotonic())


class RecordingTimer(QTimer):
    """The program's QTimer: its single shots are noted, so that setup() can wait until those of the scenario before have
    fired. A queue stopped between two scans leaves its 1.1 s timer running; firing in the next scenario's gap between
    two queued scans, it would start that queue's next scan early."""
    @staticmethod
    def singleShot(msec, *args):
        PENDING[0] = max(PENDING[0], time.monotonic() + msec / 1000)
        QTimer.singleShot(msec, *args)


ns['QTimer'] = RecordingTimer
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
START_MIN = ui.minimumSizeHint().width()  # at start-up: v2.5's minimum width follows the Flip Mount row
START_STATUS = m._scan_status.text() if hasattr(m, '_scan_status') else None  # the strip right after start-up
START_DIM = {g: getattr(ui, g).property('inactive')
             for g in ('lockin1Group', 'lockin2Group', 'stage1Group', 'stage2Group', 'rotary2Group', 'FlipMount')}
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


calls = []  # (device, target) of every move, in order
reads = []  # flip mount position at every lock-in read
peak_reads = []  # Lockin.get_x() calls: the Stage1 peak search's single reads (off in Imaging)


class LinearStage:
    """Like thorlabs_LinearStage_BBD202.LinearStage (Imaging's Stage1 and Stage2): mm, move_to() returns nothing,
    position() reads back. delay: seconds per move (Stage1, the swept THz delay line, for the Stop and Exit cases).
    No close(): Close Instr. drops it with a warning, as a dead session."""
    def __init__(self, name, delay=0.0):
        self.name, self.delay, self.pos = name, delay, 50.0

    def move_to(self, target):
        calls.append((self.name, target))
        time.sleep(self.delay)
        self.pos = target

    def position(self):
        return self.pos

    def travel_limits(self):
        return 0.0, 220.0


class Axis:
    """Like thorlabs_RotaryStage (Imaging's Rotary1-3, the X / Y axes of an image): move_to() returns nothing, position()
    reads back; a 360 deg axis wraps, any other refuses targets outside its travel. fail_on: 1-based move_to calls that
    raise."""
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
    """Like stanford_SR830: snap(1, 2) gives X and Y from one query. fail_on: 1-based SNAP? reads that raise (a GPIB
    timeout). get_x() is only used by the Stage1 peak search, which Imaging keeps off: it counts its calls."""
    def __init__(self, fail_on=()):
        self.fail_on, self.snaps = set(fail_on), 0
        self.sens, self.tc, self.phase = 23, 8, 0.0  # as SR830 (by index; phase in degrees): v2.7 sends and reads them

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

    def get_x(self):
        peak_reads.append(FAKE_FM[0].pos if FAKE_FM[0] is not None else None)
        return 1.0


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


class FailingFlipper:
    """Like thorlabs_MFF02.FilterFlipper whose connect works but whose position cannot be read (Conn. Instr. check)."""
    def __init__(self, serial):
        self.serial = serial

    def position(self):
        raise RuntimeError('simulated USB read error')

    def move_to(self, target):
        raise RuntimeError('simulated USB error')

    def close(self):
        pass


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


class PowerMeter:
    """Like thorlabs_PM100D as Record uses it."""
    def measure_power(self):
        return 0.001

    def get_wavelength_nm(self):
        return 800.0


class H5Proxy:
    """Stands in for the program's h5py module: File(path, 'x') fails with the given error (FileExistsError: the name
    exists; PermissionError: no access) and is counted; from 1500 attempts on it raises RuntimeError, so a retry loop
    without a cap still ends. Every other mode and attribute is the real h5py."""
    def __init__(self, error):
        self.error, self.attempts = error, []

    def File(self, path, mode='r', *args, **kwargs):
        if mode == 'x':
            self.attempts.append(os.path.basename(path))
            if len(self.attempts) >= 1500:
                raise RuntimeError('H5Proxy: 1500 attempts')
            raise self.error(17 if self.error is FileExistsError else 13, 'simulated', str(path))
        return h5py.File(path, mode, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(h5py, name)


POINTS = 5  # Stage1 points per Rotary2 state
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
    """v2.7: a Queue Conf. queue waits for Run. Connected after the program's own slot, so it runs once the queue
    is set up; on earlier versions (no queue_waiting) it does nothing."""
    if getattr(m, 'queue_waiting', lambda: False)():
        ui.runButton.click()


ui.queueScanConfig.clicked.connect(press_run_if_waiting)


img_files = []  # [grid, img_update calls] per data file, as the scan thread's signals reach the window
img_shots = []  # (image data, transform) of the program's ImageItem per data file, after its last pixel
real_img_setup, real_img_update = m.on_img_setup, m.on_img_update


def record_img_setup(grid):
    img_files.append([grid, 0])
    img_shots.append((None, None))
    real_img_setup(grid)


def record_img_update(data):
    if img_files:
        img_files[-1][1] += 1
    real_img_update(data)
    if img_shots:  # what the window shows now: the ImageItem's own data and where the plot draws it
        image = m.img_item.image
        img_shots[-1] = (None if image is None else np.array(image, dtype=float), QTransform(m.img_item.transform()))


m.on_img_setup, m.on_img_update = record_img_setup, record_img_update  # runScan connects the scan thread to these


def setup(name, rot2_fail_on=(), pass_fail_on=(), stage_delay=0.0, read_fail_on=(), crash_at_irot2=None, block_fail_on=(),
          block_raise_on=()):
    while time.monotonic() < PENDING[0] + 0.05:  # no timer of the scenario before is left (RecordingTimer)
        app.processEvents()
        time.sleep(0.005)
    SCENARIO[0] = name
    ui.scanMode.setCurrentText('THz_Scan')
    for box in ('activeStage1', 'activeStage2', 'activeRot1', 'activeRot2', 'activeLockin1', 'activeFlipMount', 'AutoBlock'):
        getattr(ui, box).setChecked(True)
    # independent rotaries: X (Rotary1) has 1 state and Y (Rotary2) 2 (coupled mode needs equal numbers)
    for box in ('activeRot3', 'activeLockin2', 'activeiTC', 'ScanT', 'activePowerMeter', 'pmRecord',
                'pol_cali_mode', 'Rot_stages_couple', 'realtimeDisp1', 'realtimeDisp2'):
        getattr(ui, box).setChecked(False)
    ui.fmPassCh.setCurrentIndex(0)
    if hasattr(ui, 'fmRefBlock'):  # v2.6; a scenario may leave it on
        ui.fmRefBlock.setChecked(False)
    ui.wait1.setValue(0)
    ui.wait2.setValue(0)
    for box in ('scanRepNO1', 'scanRepNO2', 'ScanRepNO_R1', 'ScanRepNO_R2'):
        getattr(ui, box).setValue(1)
    ui.iPos1.setValue(10.0)
    ui.stage1Step1.setValue(1)  # Stage1 (THz delay) sweeps POINTS points of 1 um
    ui.stage1Step1NO.setValue(POINTS)
    ui.stage1Step2NO.setValue(0)
    ui.stage1Step3NO.setValue(0)
    ui.iPos2.setValue(50.0)
    ui.stage2Step1.setValue(0)  # Stage2 (pump delay) holds iPos2: one point
    ui.stage2Step1NO.setValue(1)
    ui.stage2Step2NO.setValue(0)
    ui.stage2Step3NO.setValue(0)
    ui.rotary1StepNO.setValue(1)
    ui.rotary2StepNO.setValue(2)
    ui.rotary3StepNO.setValue(1)
    ui.rotary1Step.setValue(0.5)  # a scenario may leave a step of 0
    ui.rotary2Step.setValue(22.5)
    ui.rotary3Step.setValue(0.3)
    ui.scanMode.setCurrentText('THz_Scan')
    m.cali_table = None
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()
    m.stage1, m.stage2 = LinearStage('stage1', stage_delay), LinearStage('stage2')
    m.rotary1 = Axis('rotary1', 0.0, 50.0)  # X stage, 0 .. 50
    m.rotary2 = Axis('rotary2', 0.0, 360.0, rot2_fail_on)  # Y axis, a full turn
    m.rotary3 = None
    m.lockin1, m.lockin2 = Lockin(read_fail_on), None
    m.flipmount = FAKE_FM[0] = FlipMount(pass_fail_on, block_fail_on, block_raise_on)  # kept: checks read the fake itself
    m.powermeter = m.mercuryiTC = None
    data_folder(m)  # this scenario's start-up folder: runScan keeps it

    def move(targets):  # crash_at_irot2: a driver exception that the scan does not catch (positioning move)
        if crash_at_irot2 is not None and targets[3] == crash_at_irot2:
            raise RuntimeError('simulated driver crash')
        return real_move(targets)
    m.move_active_stages = move
    calls.clear(); warnings.clear(); questions.clear(); folder_calls.clear(); mails.clear(); reads.clear(); orders.clear()
    peak_reads.clear(); img_files.clear(); img_shots.clear()


def config(name, ipos1, irot1, irot2, step2, **changes):
    """Export the UI as a configuration (the real Exp. Conf. path), then apply changes to its parameters. No extra-info
    box in Imaging: the files are told apart by their iPos1."""
    ui.iPos1.setValue(ipos1); ui.iRot1.setValue(irot1); ui.iRot2.setValue(irot2); ui.rotary2Step.setValue(step2)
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


def sweep(start, n=POINTS, step=0.001):
    return [round(start + step * k, 3) for k in range(n)]


def status_text():
    label = getattr(m, '_scan_status', None)
    return label.text() if label is not None else ''


UNKNOWN = (False, 'Block / Pass', True)


def beam_shown():
    """The Block/Pass button (pressed, text) and whether the strip shows the beam state as unknown."""
    return ui.fmManual.isChecked(), ui.fmManual.text(), 'Beam ?' in status_text()


def queue_rows():
    box = getattr(ui, 'queueList', None)
    return [box.item(i).text() for i in range(box.count())] if box is not None else []


def data_flags():
    out = []
    for path in files():
        with h5py.File(path, 'r') as f:
            out.append(int(f['beam_blocked'][()]) if 'beam_blocked' in f else None)
    return out


def grid_of(entry):
    """(nx, ny, x, y, img_update calls) of one data file's image; None for no image."""
    grid, updates = entry
    return None if grid is None else (grid['nx'], grid['ny'], list(grid['x']), list(grid['y']), updates)


def scenario(title, body):
    try:
        body()
    except Exception as e:
        check(f'{title}: runs', False, f'{type(e).__name__}: {e}')


def next_second():
    """Wait for the next full second: file names count seconds, and Imaging writes every Run into the same folder."""
    now = int(time.time())
    while int(time.time()) == now:
        time.sleep(0.01)


def three_sets():  # Stage1 starts 10 / 12 / 14 mm
    return [config('q_set1.json', 10.0, 5.0, 45.0, 22.5), config('q_set2.json', 12.0, 30.0, 56.25, 22.5),
            config('q_set3.json', 14.0, 5.0, 90.0, -22.5)]


def known_start():
    ui.iPos1.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(45.0)  # a scenario before may leave others


def temperature_setup(itc=None, points=(300.0,)):
    m.mercuryiTC, m.uid_TEMP, m.uid_HTR = itc or MercuryiTC(), 'MB1.T1', 'MB0.H1'
    ui.activeiTC.setChecked(True); ui.ScanT.setChecked(True)
    ui.T_stab_cnt.setValue(1); ui.Tolerance.setValue(0.3); ui.waitiTC.setValue(1)  # stable at the first read, no sleep
    m.tp_manager.temp_sequence = list(points)
    m.tp_manager.update_list_widget()


def temperature_cleanup():
    m.mercuryiTC = None
    ui.activeiTC.setChecked(False); ui.ScanT.setChecked(False)
    m.tp_manager.temp_sequence = []
    m.tp_manager.update_list_widget()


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


# ---- 2. a complete queue; a plain Run; all five modes ----
def complete_queue():
    setup('complete')
    a = config('q_set1.json', 10.0, 5.0, 45.0, 22.5)
    b = config('q_set2.json', 12.0, 30.0, 56.25, 22.5)
    c = config('q_set10.json', 14.0, 5.0, 90.0, -22.5)
    idle = run_queue([c, a, b])  # the dialog's order is not the run order
    check('the files are shown in file-name order before the start (set2 before set10)',
          orders and orders[-1] == ['q_set1.json', 'q_set2.json', 'q_set10.json'], orders[-1:])
    check('the queue ends by itself', idle and not warnings, warnings)
    h5 = files()
    check('three data files', len(h5) == 3, [p.name for p in h5])
    expected = [(10.0, 5.0, 45.0, 22.5), (12.0, 30.0, 56.25, 22.5), (14.0, 5.0, 90.0, -22.5)]
    seen = []
    for path in h5:
        with h5py.File(path, 'r') as f:
            seen.append((float(f['iPos1'][()]), float(f['iRot1'][()]), float(f['iRot2'][()]),
                         float(f['rotary2_array'][()][0][0]), int(np.isnan(f['lockin1_X'][()]).sum())))
    check('each file carries its own iPos1, iRot1, iRot2 and Rotary2 step, without NaN',
          [s[:4] for s in seen] == expected and all(s[4] == 0 for s in seen), seen)
    grids = [grid_of(e) for e in img_files]
    check(f'each file gets its own image grid from its recipe, 2 pixels each {grids}',
          grids == [(1, 2, [5.0], [45.0, 67.5], 2), (1, 2, [30.0], [56.25, 78.75], 2), (1, 2, [5.0], [90.0, 67.5], 2)])
    check('Rotary2 (Y) moves 45, 67.5 | 56.25, 78.75 | 90, 67.5 (negative step)',
          moves('rotary2') == [45.0, 67.5, 56.25, 78.75, 90.0, 67.5], moves('rotary2'))
    check('Rotary1 (X) moves 5 | 30 | 5', moves('rotary1') == [5.0, 30.0, 5.0], moves('rotary1'))
    check('Stage1 (BBD202, mm) sweeps each file from its own iPos1 at both Rotary2 states',
          moves('stage1') == sweep(10.0) * 2 + sweep(12.0) * 2 + sweep(14.0) * 2, moves('stage1'))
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
    setup('subset')
    idle = run_queue([b, c])  # go on from a chosen set
    log = scanlog()
    check('queueing a subset runs only those files, numbered from 1',
          idle and len(files()) == 2 and 'Queue scan 1/2 (q_set2.json)' in log and 'Queue scan 2/2 (q_set10.json)' in log,
          [p.name for p in files()])


scenario('complete', complete_queue)

V25_DATASETS = sorted(['rep_array', 'iPos1', 'stage1_array', 'iPos2', 'stage2_array', 'iRot1', 'rotary1_array', 'iRot2',
                       'rotary2_array', 'iRot3', 'rotary3_array', 'lockin1_X', 'lockin1_Y', 'lockin2_X', 'lockin2_Y'])


def plain_run():
    setup('plain')
    ui.runButton.click()
    wait_idle()
    with h5py.File(files()[0], 'r') as f:
        names, flag, shape = sorted(f.keys()), (int(f['beam_blocked'][()]) if 'beam_blocked' in f else None), f['lockin1_X'].shape
    fm = [t for d, t in calls if d == 'flipmount']
    check(f'a Run without a queue, Ref. Block off: Pass before, Block after, folder kept, no question; the datasets of v2.5 '
          f'(lock-in shape {shape}, Stage1 first) plus beam_blocked = 0',
          fm == [1, 2] and not folder_calls and not questions and names == sorted(V25_DATASETS + ['beam_blocked'])
          and flag == 0 and shape == (POINTS, 1, 1, 1, 2, 1), (fm, folder_calls, questions, names, flag))
    ui.AutoBlock.setChecked(False)
    calls.clear()
    next_second()
    ui.runButton.click()
    wait_idle()
    with h5py.File(files()[-1], 'r') as f:
        names = sorted(f.keys())
    check('a Run without AutoBlock: no flip mount move, no beam_blocked dataset (as v2.5)',
          len(files()) == 2 and not [c for c in calls if c[0] == 'flipmount'] and names == V25_DATASETS, names)


scenario('plain', plain_run)


def all_modes():
    """The NaN rule reads Imaging's own data layout: a complete scan in every Imaging mode leaves no NaN point."""
    setup('modes')
    ui.stage2Step1.setValue(2); ui.stage2Step1NO.setValue(2)  # Stage2 (pump delay) at 2 points
    ui.scanRepNO2.setValue(2); ui.ScanRepNO_R2.setValue(2)  # Stage2 repeats and polarization (grid) repeats
    paths, modes = [], ('THz_Scan', '1D_THz', 'POL_2D', '2D_THz', '2D_IMG')
    for k, mode in enumerate(modes, 1):
        ui.scanMode.setCurrentText(mode)
        paths.append(config(f'q_mode{k}.json', 10.0, 5.0, 45.0, 22.5))
    idle = run_queue(paths)
    shapes, nans = [], []
    for path in files():
        with h5py.File(path, 'r') as f:
            shapes.append(f['lockin1_X'].shape)
            nans.append(int(np.isnan(f['lockin1_X'][()]).sum()))
    check(f'a queue of the five Imaging modes with Stage2 at 2 points and repeats runs through: no NaN point, shape '
          f'Stage1 x rep x Stage2 x rep x pol x rep in every mode {shapes}',
          idle and len(shapes) == 5 and nans == [0] * 5 and set(shapes) == {(POINTS, 1, 2, 2, 2, 2)}
          and 'Queue finished: all 5 queued scans have run' in scanlog(),
          (nans, [l for l in scanlog().splitlines() if 'Queue' in l]))
    names = [p.name for p in files()]  # the worker names each file after the mode it scans in
    headers = re.findall(r'Mode        : (\S+)', scanlog())
    images = [e[0] is None for e in img_files]
    check(f'each queued file ran in its own mode (file names {names}, ScanLog headers {headers}); no image only in POL_2D '
          f'{images}',
          len(names) == 5 and all(name.endswith(f'_{mode}.h5') for name, mode in zip(names, modes))
          and headers == list(modes) and images == [False, False, True, False, False], (names, headers, images))


scenario('modes', all_modes)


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
    check('status bar during queued scan 1: queue position, Stage1 point of 5, Rot2 state of 2, beam passing, time',
          'Queue 1/3 q_set1.json' in text and re.search(r'Stage1 [0-5]/5', text) and re.search(r'Rot2 [0-2]/2', text)
          and 'Beam PASS' in text and re.search(r'\b00:0\d\b', text) and 'Stage2' not in text
          and getattr(m, '_status_timer', None) is not None and m._status_timer.isActive(), text)
    m.stopscan()


scenario('stop', lambda: stop_case(
    'stop', 'Stop during scan 1', 1, 'Queue stopped at scan 1/3 (q_set1.json): stopped by user; 2 queued scan(s) not run',
    setup_kwargs={'stage_delay': 0.03}, during=press_stop))
scenario('stopmarks', lambda: check('Scan Queue box after Stop: scan 1 ✗, scans 2 and 3 not run',
                                    [r[:2] for r in queue_rows()[1:]] == ['✗ ', '  ', '  '], queue_rows()))
scenario('error', lambda: stop_case(  # v2.7 checks the plan before the data file: no file for the rejected scan 2
    'error', 'scan error in scan 2 (Rotary1 target 60 outside 0 .. 50)', 1 if 'plan_error' in source else 2,
    'Queue stopped at scan 2/3 (q_set2.json): scan error:',
    configs=lambda: [config('q_set1.json', 10.0, 5.0, 45.0, 22.5), config('q_set2.json', 12.0, 60.0, 56.25, 22.5),
                     config('q_set3.json', 14.0, 5.0, 90.0, -22.5)]))


def failed_pass():
    stop_case('pass', 'failed Pass in scan 2', 1,
              'Queue stopped at scan 2/3 (q_set2.json): scan aborted (AutoBlock could not let the beam pass)',
              setup_kwargs={'pass_fail_on': (2,)})
    fm = [t for d, t in calls if d == 'flipmount']
    check(f'failed Pass in scan 2: every flip mount command of the queue, in order and uncompressed {fm}: scan 1 Pass, '
          f'Block; scan 2 a Pass that does not arrive, then its own end Block (the mount still stood blocked from scan 1)',
          fm == [1, 2, 1, 2], fm)


scenario('pass', failed_pass)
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
    m.rotary2 = None  # the Y axis controller is gone before scan 2 starts (1.1 s after scan 1)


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


def same_mode():
    """Imaging names a file HHhMMmSSs_<mode>: two queued scans in the same mode always share the stem."""
    setup('samename')
    paths = [config('q_same1.json', 10.0, 5.0, 45.0, 22.5), config('q_same2.json', 12.0, 30.0, 56.25, 22.5)]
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
    names = [p.name for p in files()]
    check('two short queued scans in the same mode keep two files', idle and sorted(with_values) == [10.0, 12.0], names)
    gap = starts[1] - ends[0] if len(starts) > 1 and ends else None
    stamps = [name.split('_')[0] for name in names]
    # the gap itself, not the _2 a name that exists already gets: the names differ in their seconds
    check(f'the next queued scan starts more than 1 s after the previous scan thread ended ({gap and round(gap, 2)} s), so the two file '
          f'names differ in their seconds {stamps}',
          gap is not None and gap >= 1.0 and len(set(stamps)) == 2 and not any(n.endswith('_2.h5') for n in names),
          (gap, names))


scenario('samename', same_mode)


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
    view = {n: getattr(ui, n).isEnabled() for n in ('imgChannel', 'imgMetric')}
    check('between two queued scans: Run, Queue Conf., Imp. Conf., Conn./Close Instr. disabled; Stop and Exit enabled',
          in_gap and blocked == {'runButton': False, 'queueScanConfig': False, 'importScanConfig': False,
                                 'connectInstr': False, 'closeInstr': False, 'stopButton': True, 'exitApp': True}, blocked)
    check(f'between two queued scans the image view (channel, metric) stays usable {view}', in_gap and all(view.values()))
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
    good = config('q_set1.json', 10.0, 5.0, 45.0, 22.5)
    broken = CFG / 'q_broken.json'
    broken.write_text('{"format": "OPTP_Image.scan_config"', encoding='utf-8')
    run_queue([good, broken])
    check('an invalid file starts nothing, and the warning names it',
          not files() and not getattr(m, '_scan_queue_total', 1) and any('q_broken.json' in w for w in warnings), warnings)
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, AutoBlock=False)
    run_queue([good, other])
    check('files that differ in AutoBlock start nothing', not files() and any('AutoBlock' in w for w in warnings), warnings)
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, fmPassCh=ui.fmPassCh.itemText(1))
    run_queue([good, other])
    check('files that differ in the Pass channel start nothing', not files() and any('Pass channel' in w for w in warnings),
          warnings)
    warnings.clear()
    other = config('q_set2.json', 12.0, 30.0, 56.25, 22.5, activeRot3=True)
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
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5), config('q_set2.json', 12.0, 30.0, 56.25, 22.5)]
    m.closeInstruments = lambda only_active=True: None
    QApplication.quit = staticmethod(lambda: None)
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(p) for p in paths], 'JSON (*.json)'))
    ui.queueScanConfig.click()
    deadline = time.monotonic() + 10
    while not (m._scanning and len(calls) > 3) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    try:
        m.exitApp()
        idle = wait_idle()
    finally:
        del m.closeInstruments
        ui.setEnabled(True)
    check('Exit during scan 1: the queue stops, scan 2 does not start, beam blocked',
          idle and len(files()) == 1 and 'Queue stopped at scan 1/2 (q_set1.json): program exit' in scanlog()
          and FAKE_FM[0].pos == 2, [p.name for p in files()])


scenario('exit', exit_during_queue)


# ---- 5. Ref. Block at both Pass points, order window, Block/Pass button, Flip Mount and Power Meter rows ----
def reference_scans():
    setup('reference')
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5),
             config('q_set2_bg.json', 12.0, 30.0, 56.25, 22.5, fmRefBlock=True),
             config('q_set3.json', 14.0, 5.0, 90.0, -22.5)]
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
    """Imaging's second Pass point: right after each temperature point's stabilization (no soak in Imaging)."""
    setup('temperature')
    temperature_setup(points=(300.0, 310.0))
    try:
        paths = [config('q_t1.json', 10.0, 5.0, 45.0, 22.5), config('q_t2_bg.json', 12.0, 30.0, 56.25, 22.5, fmRefBlock=True)]
        idle = run_queue(paths)
        setpoints = m.mercuryiTC.setpoints
    finally:
        temperature_cleanup()
    fm = [t for d, t in calls if d == 'flipmount']
    n = 2 * POINTS
    check('temperature queue: scan 1 blocks for each T and passes after the stabilization (2,1,2,1,2); the Ref. Block scan '
          'blocks at both T points instead (2,2,2,2,2)',
          idle and not warnings and fm == [2, 1, 2, 1, 2] + [2, 2, 2, 2, 2] and setpoints == [300.0, 310.0] * 2,
          (fm, setpoints, warnings))
    names = [p.name.split('_', 1)[1] for p in files()]
    check(f'temperature queue: four data files {names}, beam_blocked 0, 0, 1, 1; every read of the Ref. Block scan blocked',
          names == ['THz_Scan_300.0K.h5', 'THz_Scan_310.0K.h5'] * 2 and data_flags() == [0, 0, 1, 1]
          and reads == [1] * (2 * n) + [2] * (2 * n), ([p.name for p in files()], data_flags(), reads))


scenario('temperature', temperature_scans)


def reference_block_fails():
    setup('refabort', block_raise_on=(2,))  # Block 1 ends scan 1; Block 2 is scan 2's Ref. Block and raises
    paths = [config('q_set1.json', 10.0, 5.0, 45.0, 22.5),
             config('q_set2_bg.json', 12.0, 30.0, 56.25, 22.5, fmRefBlock=True),
             config('q_set3.json', 14.0, 5.0, 90.0, -22.5)]
    idle = run_queue(paths)
    log = scanlog()
    check('a Ref. Block that fails: scan 2 aborts before its data file, the queue stops, beam blocked',
          idle and len(files()) == 1
          and 'Queue stopped at scan 2/3 (q_set2_bg.json): scan aborted (Ref. Block could not block the beam)' in log
          and FAKE_FM[0].pos == 2, ([p.name for p in files()], [l for l in log.splitlines() if 'Queue' in l or 'Beam' in l]))
    fm = [t for d, t in calls if d == 'flipmount']
    check(f'a Ref. Block that fails: every flip mount command of the queue, in order and uncompressed {fm}: scan 1 Pass, '
          f'Block; scan 2 the Ref. Block that raises, then its own end Block', fm == [1, 2, 2, 2], fm)


scenario('refabort', reference_block_fails)


def reference_block_fails_temperature():
    """Ref. Block at Imaging's second Pass point, after the temperature stabilization: the mount flipped to Pass during
    the ramp and the Ref. Block raises, so only the scan's own end Block can block the beam again."""
    class FlippingiTC(MercuryiTC):
        def set_temp_point(self, uid, target):
            FAKE_FM[0].pos = 1  # the mount flips to Pass while the temperature changes
            return super().set_temp_point(uid, target)

    setup('reftemp', block_raise_on=(2,))  # Block 1: before the ramp; Block 2: the Ref. Block, which raises
    known_start()
    temperature_setup(FlippingiTC(), points=(300.0, 310.0))
    try:
        paths = [config('q_rt1_bg.json', 10.0, 5.0, 45.0, 22.5, fmRefBlock=True), config('q_rt2.json', 12.0, 30.0, 56.25, 22.5)]
        idle = run_queue(paths)
        setpoints = m.mercuryiTC.setpoints
    finally:
        temperature_cleanup()
    fm = [t for d, t in calls if d == 'flipmount']
    log = scanlog()
    check(f'a Ref. Block that fails after the temperature stabilization (the mount flipped to Pass during the ramp): '
          f'every flip mount command, uncompressed {fm}: Block before the ramp, the Ref. Block that raises, the end Block; '
          f'one ramp, no data file, the queue stops, the beam blocked',
          idle and fm == [2, 2, 2] and FAKE_FM[0].pos == 2 and setpoints == [300.0] and not files()
          and 'Queue stopped at scan 1/2 (q_rt1_bg.json): scan aborted (Ref. Block could not block the beam)' in log,
          (setpoints, [p.name for p in files()], [l for l in log.splitlines() if 'Queue' in l or 'Beam' in l]))


scenario('reftemp', reference_block_fails_temperature)


def reference_needs_autoblock():
    setup('refneeds')
    path = config('q_bg.json', 10.0, 5.0, 45.0, 22.5, AutoBlock=False, fmRefBlock=True)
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
    path = config('q_bg.json', 10.0, 5.0, 45.0, 22.5, fmRefBlock=True)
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
    off = json.loads(config('q_off.json', 10.0, 5.0, 45.0, 22.5).read_text(encoding='utf-8'))
    ui.fmRefBlock.setChecked(True)
    on = json.loads(Path(m.export_scan_config(str(CFG / 'q_on.json'))).read_text(encoding='utf-8'))
    ui.fmRefBlock.setChecked(False)
    check('export: Ref. Block off leaves the field out (v2.5 loads the file); on writes fmRefBlock = true',
          'fmRefBlock' not in off['parameters'] and on['parameters'].get('fmRefBlock') is True,
          (sorted(set(on['parameters']) - set(off['parameters']))))


scenario('export', export_field)


def old_configuration():
    setup('oldconfig')
    path = config('q_old.json', 10.0, 5.0, 45.0, 22.5)
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload['parameters'].pop('fmRefBlock', None)
    payload['application_version'] = '2.5'
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    imported = m.import_scan_config(str(path))
    idle = run_queue([path])
    check('a configuration saved by v2.5 (no Ref. Block) imports and queues as a normal scan',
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
    paths = three_sets()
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


def row_gaps(layout_name):
    """Blank between neighbouring widgets of a row and from its last widget to the group's inner right edge (px). A check
    box counts with what it draws (indicator and text, its size hint): an Expanding one fills its column, so a column
    that grows leaves the blank inside the check box's rect, after its text (the 'active' box before the LED)."""
    layout = ui.findChild(QLayout, layout_name)
    group = layout.parentWidget()
    widgets = sorted((layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget() is not None),
                     key=lambda w: w.geometry().x())
    drawn = lambda w: min(w.width(), w.sizeHint().width()) if isinstance(w, QCheckBox) else w.width()
    edges = [(w.objectName(), w.mapTo(group, QPoint()).x(), w.mapTo(group, QPoint()).x() + drawn(w)) for w in widgets]
    right = group.layout().contentsRect().right() + 1
    gaps = {f'{a[0]}-{b[0]}': b[1] - a[2] for a, b in zip(edges, edges[1:])}
    gaps[f'{edges[-1][0]}-edge'] = right - edges[-1][2]
    return gaps, layout.horizontalSpacing()


def flip_mount_and_power_rows():
    fits, patches, readout = {}, {}, {}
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
        for row in ('gridLayout_17', 'gridLayout_16'):  # Flip Mount, Power Meter
            gaps, spacing = row_gaps(row)
            patches.update({f'{label}:{k}': (v, spacing) for k, v in gaps.items() if v < 0 or v > spacing + 2})
        readout[label] = ui.PowerMeterDisp.width()
    ui.resize(*OPEN)
    for _ in range(6):
        app.processEvents()
    bad = {k: v for k, v in fits.items() if v[0] > v[1]}
    check(f'Flip Mount and Power Meter rows: the texts fit at the opening, minimum and 1920 x 1032 sizes '
          f'(minimum window {sizes["min"][0]} x {sizes["min"][1]}, below v2.5\'s 1583; opening {OPEN[0]} x {OPEN[1]})',
          not bad and sizes['min'][0] < 1583 and OPEN == (1667, 993), bad or fits)
    check(f'Flip Mount and Power Meter rows: no empty patch and no overlap at the three sizes (every blank 0 .. the layout '
          f'spacing + 2 px); '
          f'the readout keeps its width {readout}', not patches and set(readout.values()) == {110}, patches)


scenario('rows', flip_mount_and_power_rows)


# ---- 6. status bar strip, read-only save boxes ----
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
    if label is not None:
        totals = m.scan_status_totals()
        m._scanning, m._status_totals, m._status_points = True, totals, {}
        m.update_curr_stepNOs({'stage1_NO': 3, 'stage2_NO': 0, 'rotary1_NO': 1, 'rotary2_NO': 2, 'rotary3_NO': 0,
                               'pol_NO': 2, 'stage1_point': 3, 'stage2_point': 1})  # as the worker sends it
        text = status_text()
        m._scanning = False
        m.refresh_scan_status()
    else:
        totals, text = None, ''
    check(f'status bar: totals from the step boxes {totals}, the point numbers of each scan point ({text.strip()})',
          totals == {'stage1': POINTS, 'stage2': 1, 'rotary1': 1, 'rotary2': 2} and f'Stage1 3/{POINTS}  |  Rot2 2/2' in text
          and 'Rot1' not in text and 'Stage2' not in text)
    boxes = {n: (getattr(ui, n).isReadOnly(), getattr(ui, n).property('mytype')) for n in ('dataFileName', 'dataSavePath')}
    check('Save Name and the save path are read-only grey readouts', all(v == (True, 'readout') for v in boxes.values()), boxes)
    ui.tabWidget.setCurrentIndex(0)
    for _ in range(6):
        app.processEvents()
    b, path_box = ui.browseButton, ui.dataSavePath
    sizes = (b.width(), b.height(), path_box.height(), ui.dataFileName.height(), ui.cali_file_path.height())
    check(f'"..." square to the path box with room for its three dots; both save boxes as high as a line edit (the Cali. '
          f'file box) {sizes}',
          b.width() == b.height() == path_box.height() == ui.dataFileName.height() == ui.cali_file_path.height()
          and b.fontMetrics().horizontalAdvance('...') + 8 <= b.width())
    if label is not None:
        ui.stage1Step1.setValue(1); ui.stage1Step1NO.setValue(3)
        ui.stage1Step2.setValue(0); ui.stage1Step2NO.setValue(5)
        ui.stage1Step3.setValue(2); ui.stage1Step3NO.setValue(2)
        ui.rotary2Step.setValue(0); ui.rotary2StepNO.setValue(3)
        totals = m.scan_status_totals()
        ui.stage1Step2.setValue(3); ui.stage1Step3.setValue(5)
    else:
        totals = {}
    check(f'strip totals follow the planner: segments 1x3, 0x5, 2x2 give 5 points; a rotary with step 0 is one state {totals}',
          totals.get('stage1') == 5 and totals.get('rotary2') == 1)
    setup('statusreset')
    if label is not None:
        m._status_points = {'stage1': 5, 'rotary2': 2}  # left over from an earlier scan
        m.runScan()
        text = status_text()  # before the new scan's first point
        wait_idle()
        stopped = not m._status_timer.isActive()
    else:
        text, stopped = '', False
    check(f'a new scan starts the strip at point 0, and its timer stops when the scan ends ({text.strip()})',
          f'Stage1 0/{POINTS}' in text and 'Rot2 0/2' in text and stopped)


scenario('status', status_and_save_boxes)


def pol_status():
    """The rotaries together as one Pol k/N, N as Imaging's planner makes it, against the pol numbers of real scans."""
    def run(name, mode, expect_pol, change):
        setup(name, stage_delay=0.005)
        ui.scanMode.setCurrentText(mode)
        ui.iRot1.setValue(0.0); ui.rotary1Step.setValue(30.0); ui.rotary1StepNO.setValue(2)  # X at 0 and 30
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
        try:
            m.runScan()
            wait_idle()
        finally:
            del m.update_curr_stepNOs
        real = max((n for n in numbers if n is not None), default=None)
        shown = {f'Pol {k}/{expect_pol}' for k in range(1, expect_pol + 1)}
        check(f'{name}: the scan steps through {real} pol states; the strip total {totals.get("pol")}, '
              f'shown {sorted(texts, key=lambda t: int(t.split()[1].split("/")[0]))[:3]}..., no per-rotary numbers {sorted(parts)}',
              real == expect_pol and totals.get('pol') == expect_pol and texts == shown and not parts and not warnings,
              (numbers[:12], totals, warnings))

    run('pol_independent', 'THz_Scan', 4, lambda: None)  # 2 x 2, Cartesian product
    run('pol_POL_2D', 'POL_2D', 4, lambda: None)  # Imaging pairs only Coupled or a calibration table, not by mode
    cali = ns['ScanDataCore'].build_cali_table(np.array([5.0, 10.0, 15.0]), np.array([0.0, 22.5, 45.0]),
                                               np.array([0.0, 0.0, 0.0]), np.array([1.0, 1.0, 1.0]))

    def with_table():
        ui.rotary2StepNO.setValue(3)  # Rot2 is the master: 3 states; Rot1 follows the table, whatever its own boxes say
        ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(5)  # (5 states of its own, not used with a table)
        ui.pol_cali_mode.setChecked(True)
        m.cali_table = cali
    run('pol_calibration', 'THz_Scan', 3, with_table)

    def unticked_rot3():  # Independent: an unticked rotary's 3 states add nothing (it does not move; v2.5: x 3)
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
    check(f'the minimum window width at start-up drops (v2.5 1583 px, now {START_MIN} px)', START_MIN < 1583)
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
    path = config('q_ch.json', 10.0, 5.0, 45.0, 22.5, fmPassCh=other)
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

    check(f'right after start-up the dimming follows the .ui\'s ticks: Lock-in 1, Lock-in 2 and Stage1 lit, the others grey '
          f'{START_DIM}',
          START_DIM == {'lockin1Group': False, 'lockin2Group': False, 'stage1Group': False, 'stage2Group': True,
                        'rotary2Group': True, 'FlipMount': True})
    setup('dim')  # Stage1, Stage2, Rot1, Rot2, Lock-in 1, flip mount active; Rot3, Lock-in 2, iTC, power meter not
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
    check(f'ticking active undims at once and nothing moves; label text {grey} (dimmed, #808080) vs {black} (active) darkest '
          f'grey level',
          lit == (False, True) and before == after and grey >= 120 and abs(grey - 128) <= 8 and black <= 90,
          (lit, [g for g in groups if before[g] != after[g]]))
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
    path = config('q_dim.json', 10.0, 5.0, 45.0, 22.5, activeStage1=False, activeRot3=True)
    m.import_scan_config(str(path))
    check('after Imp. Conf. (boxes set with their signals blocked) the dimming follows the file',
          dim('stage1Group') == (True, True) and dim('rotary3Group') == (False, True), (dim('stage1Group'), dim('rotary3Group')))


scenario('dimming', dimming)


# ---- 8. review fixes ----
class ReadFails:  # the move is made, but the position cannot be read back
    def move_to(self, position):
        calls.append(('flipmount', position))

    def position(self):
        raise OSError('simulated read error')


def review_fixes():
    setup('fixes')
    m.show_flipmount_state(True)  # last confirmed: blocked
    m.flipmount = ReadFails()
    ok = m.set_flipmount_blocked(False)
    check('a failed flip mount move (read error, no scan) shows the beam state as unknown, not the last confirmed BLOCKED',
          not ok and beam_shown() == UNKNOWN, (ok, status_text(), ui.fmManual.text()))

    setup('fixes_scan', block_fail_on=(1,))  # the Block at the end of the scan does not arrive
    sent = []
    real_slot = m.on_fm_block_led

    def beam_slot(blocked):  # the beam state as the scan thread sends it (then the real slot)
        sent.append(blocked)
        real_slot(blocked)

    m.on_fm_block_led = beam_slot  # runScan connects the scan thread's signal to it
    try:
        ui.runButton.click()
        wait_idle()
    finally:
        del m.on_fm_block_led
    check(f'a failed Block at the end of a scan: the scan thread sends unknown (beam states {sent}); the button and the '
          f'strip show it instead of the last confirmed PASS ({status_text().strip()})',
          sent == [False, None] and beam_shown() == UNKNOWN, (sent, status_text(), ui.fmManual.text()))


scenario('review fixes', review_fixes)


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


def connect_fails():
    """Conn. Instr. with a flip mount that connects but cannot be read: no mount, LED off, beam state unknown."""
    setup('connect')
    for box in ('activeLockin1', 'activeLockin2', 'activeStage1', 'activeStage2', 'activeRot1', 'activeRot2', 'activeRot3',
                'activePowerMeter', 'activeiTC'):  # the .ui ticks Lock-in 1 / 2 and Stage1: only the flip mount connects
        getattr(ui, box).setChecked(False)
    m.flipmount = None
    m.show_flipmount_state(True)  # last shown: blocked
    m._fm_blocked_since = time.monotonic()
    real_class = ns['FilterFlipper']
    ns['FilterFlipper'] = FailingFlipper
    try:
        m.connectInstruments()
    finally:
        ns['FilterFlipper'] = real_class
    check(f'Conn. Instr. with a flip mount whose position cannot be read: no mount, LED off, the button and the strip show '
          f'unknown, Record\'s settle start cleared ({beam_shown()})',
          m.flipmount is None and not ui.FM_connect.status and beam_shown() == UNKNOWN and m._fm_blocked_since is None,
          (m.flipmount, ui.FM_connect.status, beam_shown(), m._fm_blocked_since))


scenario('connect', connect_fails)


def name_exists():
    setup('collide')
    folder = Path(m.dataSave_path)  # this scenario's start-up folder, which runScan keeps
    with h5py.File(folder / 'fixed_name.h5', 'w') as f:
        f.create_dataset('marker', data=7)
    m.setup_dataFile_Name = lambda add_str=None: 'fixed_name'
    try:
        idle = run_queue([config('q_collide.json', 10.0, 5.0, 45.0, 22.5)])
    finally:
        del m.setup_dataFile_Name
    with h5py.File(folder / 'fixed_name.h5', 'r') as f:
        kept = 'marker' in f and int(f['marker'][()]) == 7
    check('a data file whose name exists already goes to name_2.h5; the old file is kept',
          idle and kept and (folder / 'fixed_name_2.h5').exists() and 'Data file: fixed_name_2.h5' in scanlog(),
          sorted(p.name for p in folder.glob('*.h5')))


scenario('collide', name_exists)


def retry_policy():
    """The data file is created with mode 'x': only a name that exists is retried (_2 .. _999), any other error ends the
    scan at once."""
    out = {}
    for label, error in (('exists', FileExistsError), ('denied', PermissionError)):
        setup(f'retry_{label}')
        proxy = ns['h5py'] = H5Proxy(error)
        m.setup_dataFile_Name = lambda add_str=None: 'fixed_name'
        try:
            m.runScan()
            idle = wait_idle()
        finally:
            ns['h5py'] = h5py
            del m.setup_dataFile_Name
        out[label] = (idle, proxy.attempts, [t for d, t in calls if d == 'flipmount'], 'Scan error' in scanlog(),
                      ui.runButton.isEnabled(), files())
    idle, attempts, fm, error, enabled, h5 = out['exists']
    check(f"every name exists: {len(attempts)} 'x' attempts ({attempts[:2]} .. {attempts[-1:]}), then a scan error; the end "
          f"Block is sent and the controls come back",
          idle and len(attempts) == 999 and attempts[:2] == ['fixed_name.h5', 'fixed_name_2.h5']
          and attempts[-1] == 'fixed_name_999.h5' and error and fm == [1, 2] and enabled and not h5,
          (len(attempts), attempts[-1:], error, fm, enabled))
    idle, attempts, fm, error, enabled, h5 = out['denied']
    check(f"no access (PermissionError): one 'x' attempt {attempts}, no _2, a scan error; the end Block is sent",
          idle and attempts == ['fixed_name.h5'] and error and fm == [1, 2] and enabled and not h5,
          (attempts[:3], len(attempts), error, fm))


scenario('retry', retry_policy)


def tooltip_and_numbering():
    tip = ui.queueScanConfig.toolTip()
    check('the Queue Conf. tooltip names one scan per file, one data file per temperature point and the order window',
          'one scan each' in tip and 'one data file per point' in tip and 'order window' in tip, tip[:240])
    setup('numbering', stage_delay=0.005)
    ui.rotary2StepNO.setValue(1)  # one Y state: one sweep
    ui.stage1Step1.setValue(1); ui.stage1Step1NO.setValue(3)  # two segments: 1 um x 3, then 2 um x 2
    ui.stage1Step2.setValue(2); ui.stage1Step2NO.setValue(2)
    strip, boxes = [], []
    real_update = m.update_curr_stepNOs

    def after_point(point):  # the strip and the Curr.NO box after every scan point (the real slot first)
        real_update(point)
        found = re.findall(r'Stage1 (\d+)/(\d+)', status_text())
        strip.append('/'.join(found[0]) if found else None)
        boxes.append(ui.stage1CurrStepNO.value())

    m.update_curr_stepNOs = after_point  # runScan connects the scan thread's signal to it
    try:
        m.runScan()
        wait_idle()
    finally:
        del m.update_curr_stepNOs
    check(f'a two-segment Stage1 scan (1 um x 3, then 2 um x 2): the strip counts the points 1..5 of 5 {strip}; Curr.NO '
          f'keeps Imaging\'s numbers, which count on across segments {boxes}',
          strip == [f'{k}/5' for k in range(1, 6)] and boxes == [1, 2, 3, 4, 5], (strip, boxes))


scenario('tooltip', tooltip_and_numbering)


def first_scan_never_runs():
    """A queue that stops before its first scan ran: no scan worker blocks the beam at its end, so the queue does."""
    out = {}
    for label, kwargs in (('blocked', {}), ('not blocked', {'block_fail_on': (1,)})):
        setup('firstfail' if label == 'blocked' else 'firstfail2', **kwargs)
        FAKE_FM[0].pos = 1  # the beam passes, as after an alignment
        m.check_instruments_ready = lambda values=None: [] if values is not None else ['Stage1 (linear)']  # lost after the checks
        try:
            idle = run_queue([config('q_first.json', 10.0, 5.0, 45.0, 22.5)])
        finally:
            del m.check_instruments_ready
        stop = next((r for r, _ in mails if r.startswith('Queue stopped at scan 1/1 (q_first.json)')), '')
        out[label] = (idle, files(), FAKE_FM[0].pos, stop)
    idle, h5, pos, stop = out['blocked']
    check('a first queued scan that cannot start: no scan, the passing beam is blocked (AutoBlock on), and the stop line '
          'says so', idle and not h5 and pos == 2 and 'instruments not ready: Stage1 (linear); the beam was blocked;' in stop,
          (pos, stop))
    idle, h5, pos, stop = out['not blocked']
    check('the same with a mount that does not arrive: the stop line says the beam could NOT be blocked',
          idle and not h5 and pos == 1 and '; the beam could NOT be blocked;' in stop, (pos, stop))


scenario('firstfail', first_scan_never_runs)


# ---- 9. review follow-ups ----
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


def record_block_fails():
    """A Block that fails for Record (no temperature scan): no Pass, the queue stops."""
    setup('recordblock', block_fail_on=(1,))
    FAKE_FM[0].pos = 1
    record_setup()
    try:
        paths = [config('q_rec1.json', 10.0, 5.0, 45.0, 22.5), config('q_rec2.json', 12.0, 5.0, 90.0, 22.5)]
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
    """Record after a temperature point's stabilization finds the beam passing (the mount flipped during the ramp) and
    cannot block it: no Pass, no data file."""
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


def unticked_image_axes():
    """2D_IMG: an unticked X or Y axis that keeps 3 states in its boxes adds no grid column or row (and no points)."""
    out = {}
    for label in ('X unticked', 'Y unticked'):
        setup('unticked_x' if label == 'X unticked' else 'unticked_y')
        known_start()
        ui.scanMode.setCurrentText('2D_IMG')
        if label == 'X unticked':
            ui.activeRot1.setChecked(False)
            ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(3)
        else:
            ui.activeRot2.setChecked(False)
            ui.rotary2StepNO.setValue(3)
            ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(2)
        m.runScan()
        idle = wait_idle()
        shape = None
        if len(files()) == 1:
            with h5py.File(files()[0], 'r') as f:
                shape = f['lockin1_X'].shape
        out[label] = (idle, shape, [grid_of(e) for e in img_files], 'Scan error' in scanlog(), list(warnings))
    idle, shape, grids, error, warned = out['X unticked']
    check(f'2D_IMG, X (Rotary1) unticked with 3 states, Y with 2: one file {shape}, the grid 1 x 2 at the start X {grids}, '
          f'no scan error or warning',
          idle and shape == (POINTS, 1, 1, 1, 2, 1) and grids == [(1, 2, [5.0], [45.0, 67.5], 2)] and not error and not warned,
          (error, warned))
    idle, shape, grids, error, warned = out['Y unticked']
    check(f'2D_IMG, Y (Rotary2) unticked with 3 states, X with 2: one file {shape}, the grid 2 x 1 at the start Y {grids}, '
          f'no scan error or warning',
          idle and shape == (POINTS, 1, 1, 1, 2, 1) and grids == [(2, 1, [5.0, 15.0], [45.0], 2)] and not error and not warned,
          (error, warned))


scenario('unticked image', unticked_image_axes)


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


def no_peak_search():
    """Imaging's Stage1 peak search is off (since v1.5): a 1D_THz scan at a temperature point never sweeps around iPos1
    and never reads get_x, with or without Ref. Block."""
    def run(ref_block):
        setup('peakref' if ref_block else 'peak')
        known_start()
        ui.scanMode.setCurrentText('1D_THz')
        if ref_block:
            ui.fmRefBlock.setChecked(True)
        temperature_setup()
        try:
            m.runScan()
            idle = wait_idle()
        finally:
            temperature_cleanup()
            if hasattr(ui, 'fmRefBlock'):
                ui.fmRefBlock.setChecked(False)
            ui.scanMode.setCurrentText('THz_Scan')
        visited = sorted({t for d, t in calls if d == 'stage1'})
        return (idle, len(peak_reads), visited, 'peak tracking' in scanlog(), [t for d, t in calls if d == 'flipmount'],
                len(files()))

    own = sweep(10.0)
    idle, gets, visited, logged, fm, n = run(False)
    check(f'1D_THz at a temperature point: no Stage1 peak search ({gets} get_x reads; Stage1 only at the scan\'s own '
          f'{len(visited)} positions; no peak tracking line), flip mount {fm}, one file',
          idle and gets == 0 and visited == own and not logged and fm == [2, 1, 2] and n == 1, (visited[:5], len(visited)))
    idle, gets, visited, logged, fm, n = run(True)
    check(f'the same with Ref. Block: no peak search under the blocked beam ({gets} get_x reads, {len(visited)} Stage1 '
          f'positions), flip mount {fm}, one file',
          idle and gets == 0 and visited == own and not logged and fm == [2, 2, 2] and n == 1, (visited[:5], len(visited)))


scenario('no peak search', no_peak_search)


# ---- 10. Imaging's own measurement, unchanged ----
def loop_order():
    def run(name, mode, change):
        setup(name)
        ui.scanMode.setCurrentText(mode)
        ui.iPos1.setValue(10.0); ui.stage1Step1NO.setValue(3)  # Stage1: 10, 10.001, 10.002
        ui.iRot1.setValue(5.0); ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(2)  # X: 5, 15
        ui.iRot2.setValue(45.0); ui.rotary2Step.setValue(22.5); ui.rotary2StepNO.setValue(2)  # Y: 45, 67.5
        change()
        m.runScan()
        idle = wait_idle()
        shape = None
        if len(files()) == 1:
            with h5py.File(files()[0], 'r') as f:
                shape = f['lockin1_X'].shape
        return idle, shape, [(d, t) for d, t in calls if d in ('stage1', 'stage2', 'rotary1', 'rotary2')]

    idle, shape, timeline = run('order_img', '2D_IMG', lambda: None)
    expected = [('stage1', 10.0), ('rotary1', 5.0), ('rotary2', 45.0), ('stage1', 10.001), ('stage1', 10.002)]
    for x_move, y in ((None, 67.5), (15.0, 45.0), (None, 67.5)):  # the next grid points: Y fast, X slow
        expected += [('stage1', 10.0)] + ([('rotary1', x_move)] if x_move else []) + [('rotary2', y)]
        expected += [('stage1', 10.001), ('stage1', 10.002)]
    grids = [grid_of(e) for e in img_files]
    cells = sorted(getattr(m, 'img_blocks', {}))
    check(f'2D_IMG: X (Rotary1) slow, Y (Rotary2) fast, the Stage1 sweep inside every grid point; a 2 x 2 image of 4 '
          f'pixels {grids}, cells {cells}',
          idle and timeline == expected and shape == (3, 1, 1, 1, 4, 1)
          and grids == [(2, 2, [5.0, 15.0], [45.0, 67.5], 4)] and cells == [(0, 0), (0, 1), (1, 0), (1, 1)],
          (timeline, shape))
    idle, shape, timeline = run('order_pol', 'POL_2D', lambda: None)
    rot1 = [t for d, t in timeline if d == 'rotary1']
    check(f'POL_2D: the rotaries innermost (Stage1 3 positions in turn, all 4 grid states at each), no image',
          idle and moves('stage1') == [10.0, 10.001, 10.002] and moves('rotary1') == [5.0, 15.0] * 3
          and moves('rotary2') == [45.0, 67.5] * 6 and shape == (3, 1, 1, 1, 4, 1)
          and [grid_of(e) for e in img_files] == [None], (moves('stage1'), rot1, moves('rotary2'), img_files))

    def two_pump_delays():
        ui.stage2Step1.setValue(2); ui.stage2Step1NO.setValue(2)  # Stage2: 50, 50.002
        ui.rotary1StepNO.setValue(1); ui.rotary2StepNO.setValue(1)
    idle, shape, timeline = run('order_2d', '2D_THz', two_pump_delays)
    expected = [('stage1', 10.0), ('stage1', 10.001), ('stage1', 10.002), ('stage1', 10.0), ('stage2', 50.002),
                ('stage1', 10.001), ('stage1', 10.002)]
    stages = [(d, t) for d, t in timeline if d in ('stage1', 'stage2')]
    check('2D_THz: a full Stage1 trace at each Stage2 point (Stage1 innermost)',
          idle and stages == expected and shape == (3, 1, 2, 1, 1, 1), (stages, shape))


scenario('loop order', loop_order)


def negative_step_image():
    setup('negstep')
    ui.scanMode.setCurrentText('2D_IMG')
    ui.iPos1.setValue(10.0); ui.iRot1.setValue(5.0); ui.iRot2.setValue(90.0); ui.rotary2Step.setValue(-22.5)
    rects = []
    real_rect = m.img_item.setRect
    m.img_item.setRect = lambda *args: (rects.append(QRectF(args[0])), real_rect(*args))[1]
    try:
        m.runScan()
        idle = wait_idle()
    finally:
        del m.img_item.setRect
    grids = [grid_of(e) for e in img_files]
    span = [(round(r.top(), 3), round(r.top() + r.height(), 3)) for r in rects]
    check(f'2D_IMG with a negative Y step (Rotary2 90, -22.5): grid Y {grids}, the image spans Y {span} (min .. max)',
          idle and grids == [(1, 2, [5.0], [90.0, 67.5], 2)] and span == [(56.25, 101.25)], (grids, span))


scenario('negative step', negative_step_image)


# ---- 11. the test's own review (Codex findings 7, 12 - 14): pixel values, recipes, Manu. Cali. ----
position_reads = []  # (Stage1, Rotary1, Rotary2, X) at every read of PositionLockin


def trace_signal(stage1, rot1, rot2):
    """Lock-in X where the stages stand: a Stage1 trace whose height differs at every grid point (Rotary1 = X, Rotary2
    = Y), so a pixel can only show its own grid point's Peak-Peak, and a data point only its own reading."""
    return (1.0 + rot1 / 10 + rot2 / 1000) * (stage1 - 9.0) * 1000


class PositionLockin(Lockin):
    """The SR830 fake with readings that depend on where the stages are at the read: X = trace_signal, Y = -X."""
    def snap(self, *params):
        super().snap(*params)
        x = trace_signal(m.stage1.pos, m.rotary1.pos, m.rotary2.pos)
        position_reads.append((m.stage1.pos, m.rotary1.pos, m.rotary2.pos, x))
        return [x, -x][:len(params)]


def image_setup(name):
    """A 2D_IMG scenario: the position-dependent lock-in, the image's default view (L1 X, Peak-Peak) and no image yet,
    as right after start-up."""
    setup(name)
    known_start()
    m.lockin1 = PositionLockin()
    position_reads.clear()
    ui.imgChannel.setCurrentText('L1 X')
    ui.imgMetric.setCurrentText('Peak-Peak')
    m.img_item.clear()
    ui.scanMode.setCurrentText('2D_IMG')


def run_scan():
    m.runScan()
    return wait_idle()


def pixel_errors(shot, grid, reads, shape, x_only=False):
    """The image the window shows (the ImageItem's own data after the file's last pixel, shape = its planned nx x ny)
    against the readings. The program draws its image ascending (left -> right, bottom -> top), so pixel (i, j) stands
    for the i-th smallest X and the j-th smallest Y of the grid the scan sent, and must show the Peak-Peak of the trace
    read where the rotaries stood there. x_only: one image row (coupled rotaries, Y only nominal), matched by Rotary1."""
    image = shot[0] if shot else None
    if image is None or grid is None:
        return ['no image']
    xs, ys = sorted(grid['x']), sorted(grid['y'])
    traces = {}
    for _, r1, r2, x in reads:
        traces.setdefault((r1, r2), []).append(x)
    errors = [] if image.shape == (len(xs), len(ys)) == shape and image.size == len(traces) else [
        f'{image.shape} pixels for a {len(xs)} x {len(ys)} grid ({shape} planned) and {len(traces)} grid points read']
    for i in range(min(image.shape[0], len(xs))):
        for j in range(min(image.shape[1], len(ys))):
            x, y = xs[i], ys[j]
            key = next((k for k in traces if abs(k[0] - x) < 1e-6 and (x_only or abs(k[1] - y) < 1e-6)), None)
            want = None if key is None else float(np.ptp(traces[key]))
            if want is None or not np.isclose(image[i, j], want, rtol=1e-9, atol=1e-9):
                errors.append(f'pixel {i},{j} at ({x:g}, {y:g}) shows {image[i, j]:.6g}; read there: '
                              f'{"nothing" if want is None else format(want, ".6g")}')
    return errors


def saved_errors(path, stage1, points):
    """The data file against the readings due at each planned point: lockin1_X[s, 0, 0, 0, p, 0] is trace_signal at
    Stage1 position s and grid point p (Imaging's layout; p counts the grid points in scan order)."""
    with h5py.File(path, 'r') as f:
        data = f['lockin1_X'][()]
    if data.shape != (len(stage1), 1, 1, 1, len(points), 1):
        return [f'shape {data.shape}']
    got = data[:, 0, 0, 0, :, 0]
    want = np.array([[trace_signal(s, r1, r2) for r1, r2 in points] for s in stage1])
    return [f'[{s}, {p}] = {got[s, p]:.6g}, due {want[s, p]:.6g} (Stage1 {stage1[s]}, grid point {points[p]})'
            for s, p in np.argwhere(~np.isclose(got, want, rtol=1e-9, atol=1e-9))[:4]]


def drawn_errors(shot, grid):
    """Where the plot really draws the pixels (the ImageItem's transform after the file's last pixel): the centre of
    pixel (i, j) at the i-th smallest X and the j-th smallest Y of the grid (an evenly stepped grid)."""
    image, transform = shot if shot else (None, None)
    if image is None or grid is None:
        return ['no image']
    xs, ys = sorted(grid['x']), sorted(grid['y'])
    if image.shape != (len(xs), len(ys)):
        return [f'{image.shape} pixels for a {len(xs)} x {len(ys)} grid']
    errors = []
    for i in range(image.shape[0]):
        for j in range(image.shape[1]):
            p = transform.map(QPointF(i + 0.5, j + 0.5))
            x, y = xs[i], ys[j]
            if abs(p.x() - x) > 1e-6 or abs(p.y() - y) > 1e-6:
                errors.append(f'pixel {i},{j} drawn at ({p.x():g}, {p.y():g}), not ({x:g}, {y:g})')
    return errors


def image_negative_steps():
    """2D_IMG with negative X and Y steps (new in v2.6): both axes run downwards. The data file and the image must keep
    every grid point's own reading at its own coordinates: not mirrored, not shifted."""
    image_setup('imgneg')
    ui.iRot1.setValue(45.0); ui.rotary1Step.setValue(-10.0); ui.rotary1StepNO.setValue(3)  # X: 45, 35, 25
    ui.iRot2.setValue(90.0); ui.rotary2Step.setValue(-22.5); ui.rotary2StepNO.setValue(2)  # Y: 90, 67.5
    idle = run_scan()
    points = [(x, y) for x in (45.0, 35.0, 25.0) for y in (90.0, 67.5)]  # scan order: X slow, Y fast
    grids = [grid_of(e) for e in img_files]
    saved = saved_errors(files()[0], sweep(10.0), points) if len(files()) == 1 else ['not one data file']
    check(f'2D_IMG with negative X and Y steps (X 45, 35, 25; Y 90, 67.5): reads at the 6 grid points; the data file '
          f'holds each point\'s own trace in Imaging\'s layout {grids}',
          idle and grids == [(3, 2, [45.0, 35.0, 25.0], [90.0, 67.5], 6)]
          and sorted({(r1, r2) for _, r1, r2, _ in position_reads}) == sorted(points) and not saved, saved or grids)
    one = len(img_shots) == 1 and len(img_files) == 1
    shown = pixel_errors(img_shots[0], img_files[0][0], position_reads, (3, 2)) if one else ['not one image']
    check('2D_IMG with negative X and Y steps: the image the window shows (its ImageItem data, drawn ascending) has each '
          'grid point\'s own Peak-Peak in that point\'s pixel: not mirrored, not shifted', idle and not shown, shown)


scenario('image negative steps', image_negative_steps)


def image_queue_two_grids():
    """Two queued 2D_IMG recipes with grids of different size: 2 x 3 (X 45, 35 downwards; Y 45, 67.5, 90), then 3 x 2
    (X 5, 15, 25; Y 90, 67.5 downwards). Each data file and each image keeps its own grid's readings."""
    image_setup('imgqueue')
    ui.rotary1Step.setValue(-10.0); ui.rotary1StepNO.setValue(2); ui.rotary2StepNO.setValue(3)
    a = config('q_img_a.json', 10.0, 45.0, 45.0, 22.5)
    ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(3); ui.rotary2StepNO.setValue(2)
    b = config('q_img_b.json', 12.0, 5.0, 90.0, -22.5)
    idle = run_queue([a, b])
    plans = ((sweep(10.0), [(x, y) for x in (45.0, 35.0) for y in (45.0, 67.5, 90.0)]),
             (sweep(12.0), [(x, y) for x in (5.0, 15.0, 25.0) for y in (90.0, 67.5)]))
    n = POINTS * 6  # reads per file
    reads = (position_reads[:n], position_reads[n:])
    h5, grids = files(), [grid_of(e) for e in img_files]
    saved = [saved_errors(p, s, pts) for p, (s, pts) in zip(h5, plans)] if len(h5) == 2 else [['not two data files']]
    check(f'two queued 2D_IMG recipes, 2 x 3 then 3 x 2: each data file holds its own grid\'s traces {grids}',
          idle and len(position_reads) == 2 * n and not any(saved)
          and grids == [(2, 3, [45.0, 35.0], [45.0, 67.5, 90.0], 6), (3, 2, [5.0, 15.0, 25.0], [90.0, 67.5], 6)], saved)
    ok = len(img_shots) == 2 and len(img_files) == 2
    shown = ([pixel_errors(shot, e[0], r, shape)
              for shot, e, r, shape in zip(img_shots, img_files, reads, ((2, 3), (3, 2)))] if ok else ['not two images'])
    check('two queued 2D_IMG recipes: each image (the ImageItem data after its file) is its own grid, 2 x 3 then 3 x 2, '
          'each pixel with its own grid point\'s Peak-Peak', idle and ok and not any(shown), shown)
    drawn = [drawn_errors(shot, e[0]) for shot, e in zip(img_shots, img_files)] if ok else ['not two images']
    check('two queued 2D_IMG recipes: the plot draws each image over its own grid (each pixel centred on its grid point), '
          'the first after start-up (no image before) and the second after a grid of another size',
          idle and ok and not any(drawn), [d[:2] for d in drawn] if ok else drawn)


scenario('image queue', image_queue_two_grids)


def image_calibrated_coupled():
    """Coupled rotaries with a calibration table (its file in the recipe): Rotary2, the master, at 0, 22.5, 45, 67.5;
    Rotary1 from the table, 40 at 0 down to 10 at 135 (40, 35, 30, 25: downwards). One image row, each pixel at its
    Rotary1 position."""
    image_setup('imgcali')
    table = TMP / 'cali_grid.txt'
    table.write_text('# Rot1 Rot2 Rot3 Power\n40 0 0 1\n30 45 0 1\n20 90 0 1\n10 135 0 1\n', encoding='utf-8')
    ui.rotary2StepNO.setValue(4)
    ui.rotary1Step.setValue(10.0); ui.rotary1StepNO.setValue(2)  # Rotary1's own boxes: not used with a table
    ui.Rot_stages_couple.setChecked(True); ui.pol_cali_mode.setChecked(True); ui.cali_file_path.setText(str(table))
    try:
        path = config('q_img_cali.json', 10.0, 5.0, 0.0, 22.5)
        idle = run_queue([path])
    finally:
        ui.cali_file_path.setText('')
    points = [(40.0, 0.0), (35.0, 22.5), (30.0, 45.0), (25.0, 67.5)]  # scan order: Rotary2 up, Rotary1 from the table
    grids = [grid_of(e) for e in img_files]
    saved = saved_errors(files()[0], sweep(10.0), points) if len(files()) == 1 else ['not one data file']
    check(f'coupled rotaries with a calibration table: Rotary1 from the table at each Rotary2 point, one image row '
          f'{grids}; the data file holds each point\'s own trace',
          idle and grids == [(4, 1, [40.0, 35.0, 30.0, 25.0], [0.0], 4)]
          and sorted({(r1, r2) for _, r1, r2, _ in position_reads}) == sorted(points) and not saved, saved or grids)
    one = len(img_shots) == 1 and len(img_files) == 1
    shown = pixel_errors(img_shots[0], img_files[0][0], position_reads, (4, 1), x_only=True) if one else ['not one image']
    check('coupled rotaries with a calibration table: the image row (its ImageItem data, drawn ascending) shows each '
          'point\'s own Peak-Peak in the pixel of its Rotary1 position', idle and not shown, shown)


scenario('image calibration', image_calibrated_coupled)


V25_SOURCE = ROOT / 'OPTP_image_System/OPTP_iTC_image_v2.5.py'


def v25_recipe_code():
    """OPTP Imaging v2.5's own recipe code, read from its source text: SCAN_CONFIG_FIELDS, collect_scan_config and
    validate_scan_config, run on this window's widgets (v2.6 keeps their names) through a stand-in for v2.5's self."""
    tree = ast.parse(V25_SOURCE.read_text(encoding='utf-8-sig'))
    body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'moSys').body
    env, fields = dict(ns), None
    for node in body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'SCAN_CONFIG_FIELDS':
            fields = eval(compile(ast.Expression(node.value), str(V25_SOURCE), 'eval'), {'__builtins__': {'tuple': tuple}})
        elif isinstance(node, ast.FunctionDef) and node.name in ('collect_scan_config', 'validate_scan_config'):
            exec(compile(ast.Module([node], []), str(V25_SOURCE), 'exec'), env)
    v25 = types.SimpleNamespace(SCAN_CONFIG_FIELDS=fields, ui=ui, tp_manager=m.tp_manager)
    return (fields, lambda: env['collect_scan_config'](v25),
            lambda payload: env['validate_scan_config'](v25, payload, str(CFG)))


def recipe_compatibility():
    """Recipes across versions and systems, against literal identifiers and v2.5's own code."""
    setup('recipes')
    known_start()
    payload = json.loads(config('q_fmt.json', 10.0, 5.0, 45.0, 22.5).read_text(encoding='utf-8'))
    head = {k: payload.get(k) for k in ('format', 'schema_version', 'application_version')}
    check(f'an exported recipe carries its identifiers literally {head}',
          head == {'format': 'OPTP_Image.scan_config', 'schema_version': 1, 'application_version': SRC.stem.split('_v')[-1]}
          and type(head['schema_version']) is int)
    fields25, collect25, validate25 = v25_recipe_code()
    ui.iPos1.setValue(13.0)
    old = collect25()  # a recipe as v2.5 writes it
    old_path = CFG / 'q_v25.json'
    old_path.write_text(json.dumps(old, indent=2), encoding='utf-8')
    added = sorted(set(m.SCAN_CONFIG_FIELDS) - set(fields25)), sorted(set(fields25) - set(m.SCAN_CONFIG_FIELDS))
    check(f"a recipe written by v2.5's own collect_scan_config: application_version {old['application_version']!r}, "
          f"exactly v2.5's {len(fields25)} fields; v2.6 adds {added[0]} and drops {added[1]}",
          old['format'] == 'OPTP_Image.scan_config' and old['application_version'] == '2.5'
          and sorted(old['parameters']) == sorted(fields25) and added == ([f for f in ('beamSoak', 'fmRefBlock') if f in m.SCAN_CONFIG_FIELDS], []))
    known_start()
    ui.fmRefBlock.setChecked(True)  # on in the window: the v2.5 recipe must switch it off
    warnings.clear()
    state = (m.import_scan_config(str(old_path)), ui.fmRefBlock.isChecked(), ui.iPos1.value(), list(warnings))
    check(f'v2.6 imports the v2.5 recipe: its values (iPos1 13), Ref. Block off although it was on, no warning {state}',
          state == (True, False, 13.0, []))
    known_start()
    ui.fmRefBlock.setChecked(True)
    idle = run_queue([old_path])
    starts = []
    for path in files():
        with h5py.File(path, 'r') as f:
            starts.append(float(f['iPos1'][()]))
    fm = [t for d, t in calls if d == 'flipmount']
    check(f'v2.6 queues the v2.5 recipe as a normal scan: Ref. Block off, the beam passes (flip mount {fm}, beam_blocked '
          f'{data_flags()}, iPos1 {starts})',
          idle and not warnings and not ui.fmRefBlock.isChecked() and fm == [1, 2] and data_flags() == [0] and starts == [13.0],
          warnings)
    ui.fmRefBlock.setChecked(True)
    on = m.collect_scan_config()
    ui.fmRefBlock.setChecked(False)
    verdicts = []
    for recipe in (payload, on):
        try:
            validate25(recipe)
            verdicts.append('accepted')
        except ValueError as e:
            verdicts.append(str(e))
    check(f"v2.5's own validator accepts a v2.6 recipe with Ref. Block off and refuses one with Ref. Block on {verdicts}",
          verdicts == ['accepted', 'The scan parameter list is incomplete or contains unsupported fields.'])
    refused, before = {}, len(files())
    for fmt in ('MO.scan_config', 'THz_Emission.scan_config', 'OPTP.scan_config'):
        foreign = dict(payload, format=fmt, parameters=dict(payload['parameters'], iPos1=16.0))
        path = CFG / f'q_{fmt.split(".")[0]}.json'
        path.write_text(json.dumps(foreign, indent=2), encoding='utf-8')
        known_start()
        warnings.clear()
        imported = m.import_scan_config(str(path))
        run_queue([path])
        said = [w for w in warnings if 'This is not a OPTP Imaging scan configuration' in w]
        refused[fmt] = (imported, ui.iPos1.value(), len(said), any(path.name in w for w in said))
    check(f'a recipe of another system (this very recipe with the format of MO, THz Emission or OPTP) is refused by Imp. '
          f'Conf. and by Queue Conf.: no value changes, nothing runs, both warnings say why {refused}',
          all(v == (False, 10.0, 2, True) for v in refused.values()) and len(files()) == before and not m._scanning)


scenario('recipes', recipe_compatibility)


def manual_calibration_file():
    """Manu. Cali. > the load button: a real 4-column calibration text file (a comment line, rows not in Rot2 order)
    through the program's own loader, its file dialog patched to return the file (in the temporary folder)."""
    setup('manucali')
    table = TMP / 'manual_cali.txt'
    table.write_text('# Rot1 Rot2 Rot3 Power\n12.0 45.0 1.0 0.5\n10.0 0.0 0.0 0.1\n11.0 22.5 0.5 0.3\n', encoding='utf-8')
    earlier = {'rot2_cali': np.array([1.0]), 'rot1_cali': np.array([1.0]), 'rot3_cali': np.array([1.0]),
               'power_cali': np.array([1.0])}  # a table loaded before
    m.cali_table = earlier
    ui.pol_cali_mode.setChecked(True)
    ui.cali_file_path.setText('')
    errors = []
    real_dialog, real_critical = QFileDialog.getOpenFileName, QMessageBox.critical
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(table), 'Text Files (*.txt)'))
    QMessageBox.critical = staticmethod(lambda *a, **k: errors.append(a[2]))
    try:
        ui.load_cali_file.click()
        shown, table_now = ui.cali_file_path.text(), m.cali_table
    finally:
        QFileDialog.getOpenFileName, QMessageBox.critical = real_dialog, real_critical
        ui.cali_file_path.setText('')
        ui.pol_cali_mode.setChecked(False)
        m.cali_table = None
    got = ({k: [round(float(v), 6) for v in table_now[k]] for k in ('rot2_cali', 'rot1_cali', 'rot3_cali', 'power_cali')}
           if isinstance(table_now, dict) and table_now is not earlier else table_now is earlier and 'the earlier table')
    check(f'Manu. Cali. loads a real 4-column calibration file through the program\'s own loader: the new table (sorted by '
          f'Rot2) {got}, the path box shows the file, no error',
          got == {'rot2_cali': [0.0, 22.5, 45.0], 'rot1_cali': [10.0, 11.0, 12.0], 'rot3_cali': [0.0, 0.5, 1.0],
                  'power_cali': [0.1, 0.3, 0.5]} and shown == str(table) and not errors and not warnings,
          (shown, errors, warnings))


scenario('manual calibration', manual_calibration_file)


# ---- 12. the "..." button (Browse) ----
def browse_save_folder():
    """The "..." button: the folder chosen in its dialog (QFileDialog.getExistingDirectory as the program reaches it,
    patched to return a folder in the temporary folder, with '/' as Qt gives it) is where the data files, the ScanLog,
    the Live Process file, the screenshot and the suggested export name go from then on, not only what the save path
    box shows. A cancelled dialog keeps it. No new date folder: setup_data_folder runs only at start-up."""
    setup('browse')
    known_start()
    before = Path(m.dataSave_path)  # this scenario's start-up folder, in use until "..."
    custom = TMP / 'browse_custom'
    custom.mkdir()
    chosen = custom.as_posix()
    dialog = ns['QFileDialog']
    real_dir, real_save = dialog.getExistingDirectory, dialog.getSaveFileName
    stream, last_file = sys.stdout, None
    asked, suggested = [], []

    def kept_files(folder):  # data files, ScanLog files and screenshots in a folder
        return sorted(p.name for p in folder.iterdir() if p.suffix in ('.h5', '.png') or p.name.startswith('ScanLog_'))

    def screenshot():  # Save Screenshot; the path the status bar names
        ui.statusbar.clearMessage()
        ui.saveScreenshot.click()
        said = ui.statusbar.currentMessage()
        return Path(said[len('Screenshot saved: '):]) if said.startswith('Screenshot saved: ') else None

    old = kept_files(before)
    try:
        dialog.getExistingDirectory = staticmethod(lambda *a, **k: (asked.append(a[1]), chosen)[1])
        ui.browseButton.click()
        check(f'"...": the save path box shows the chosen folder and the program saves there (dataSave_path '
              f'{m.dataSave_path})',
              len(asked) == 1 and ui.dataSavePath.text() == chosen and Path(m.dataSave_path) == custom,
              (asked, ui.dataSavePath.text(), m.dataSave_path))
        paths = [config('q_browse1.json', 10.0, 5.0, 45.0, 22.5), config('q_browse2.json', 12.0, 30.0, 56.25, 22.5)]
        idle = run_queue(paths)
        h5, logs = sorted(p.name for p in custom.glob('*.h5')), sorted(custom.glob('ScanLog_*.txt'))
        log = logs[0].read_text(encoding='utf-8') if len(logs) == 1 else ''
        check(f'a queue of 2 scans after "...": both data files and the ScanLog in the chosen folder ({h5}, '
              f'{[p.name for p in logs]}), nothing new in the folder before, no new date folder',
              idle and not warnings and len(h5) == 2 and 'Queue scan 1/2 (q_browse1.json)' in log
              and 'Queue finished: all 2 queued scans have run' in log and f'Save folder : {chosen}' in log
              and kept_files(before) == old and not folder_calls,
              (kept_files(before), folder_calls, warnings, [p.name for p in custom.iterdir()]))
        if isinstance(stream, ns['ConsoleMirrorStream']) and stream.emit == m.mirror_console_text:
            token = f'browse probe {time.time()}'
            with stream.lock:
                terminal, stream.terminal = stream.terminal, None  # the probe line stays out of this report
            try:
                stream.write(token + '\n')  # as any print() of the program reaches the Live Process mirror
            finally:
                with stream.lock:
                    stream.terminal = terminal
            live = [p.name for p in custom.glob('LiveProcess_*.txt') if token in p.read_text(encoding='utf-8')]
            elsewhere = [p.name for p in before.glob('LiveProcess_*.txt') if token in p.read_text(encoding='utf-8')]
            check(f'Live Process after "...": console text goes to LiveProcess_<date>.txt in the chosen folder {live}',
                  len(live) == 1 and not elsewhere, (live, elsewhere))
        else:
            report('SKIP Live Process after "...": the console mirror is not active in this test')
        dialog.getExistingDirectory = staticmethod(lambda *a, **k: (asked.append(a[1]), '')[1])
        ui.browseButton.click()  # Cancel in the dialog
        kept = (ui.dataSavePath.text(), m.dataSave_path)
        next_second()
        ui.runButton.click()
        idle = wait_idle()
        h5 = sorted(p.name for p in custom.glob('*.h5'))
        check(f'a cancelled "..." keeps the chosen folder: the box and dataSave_path {kept}, the next Run\'s data file '
              f'there ({len(h5)} data files)',
              len(asked) == 2 and kept == (chosen, chosen) and idle and len(h5) == 3 and kept_files(before) == old
              and not folder_calls, (kept, kept_files(before), folder_calls))
        dialog.getSaveFileName = staticmethod(lambda *a, **k: (suggested.append(a[2]), ('', ''))[1])
        ui.exportScanConfig.click()
        check(f'Exp. Conf. after "...": the suggested file is in the chosen folder {suggested}',
              len(suggested) == 1 and Path(suggested[0]).parent == custom and not list(custom.glob('*.json')), suggested)
        last_file = m.fullFilePath
        beside = screenshot()  # beside the latest data file
        m.fullFilePath = None  # as before the first data file of a session: into the save folder
        next_second()  # a name of its own (the time of day)
        first = screenshot()
        shots = (beside, first)
        check(f'Save Screenshot after "...": beside the last data file and, before any data file, into the save folder, '
              f'both in the chosen folder {[p and p.name for p in shots]}',
              beside == Path(last_file).with_suffix('.png') and first != beside
              and all(p is not None and p.parent == custom and p.is_file() for p in shots)
              and kept_files(before) == old and not warnings, (shots, last_file, warnings))
    finally:
        dialog.getExistingDirectory, dialog.getSaveFileName = real_dir, real_save
        if last_file is not None:
            m.fullFilePath = last_file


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
