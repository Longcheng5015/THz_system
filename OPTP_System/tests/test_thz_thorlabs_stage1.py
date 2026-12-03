"""THz_emission_system_ThorlabsStage_v1.0: Stage1 on a Thorlabs Kinesis stage and controller (as in OPTP).

Defaults (controller SN 73854033, channel 1, Lock-in 1 at GPIB0::3::INSTR); Conn. Instr. opens Stage1 with
the Kinesis LinearStage driver and the OPTP parameters and homes it; a failed connection leaves Stage1 closed;
Scan devices offers Kinesis serials for Stage1; the connection settings are stored apart from those of
THz Emission v2.0; Move to and Jog use the driver's move_to / move_by and read the position back; Close Instr.
closes it. The shared Kinesis driver: a failed channel start gives the controller back; the polling of a
channel is stopped only by its last open object, with the count and that decision under the controller's start
lock (also when two objects start, fail or close at the same time); a second close() does nothing; a simulated
object is not counted with the physical ones.

    python OPTP_System/tests/test_thz_thorlabs_stage1.py [path to the GUI .py]

No hardware, offscreen. QSettings and data go to a temporary folder that is removed at the end.
"""
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
ROOT = Path(__file__).resolve().parents[2]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
       else ROOT / 'THz_emission_system/THz_emission_system_ThorlabsStage_v1.0.py')
os.chdir(SRC.parent)
sys.path.insert(0, str(SRC.parent))
source = SRC.read_text(encoding='utf-8-sig')
ns = {'__file__': str(SRC), '__name__': 'thz_thorlabs_stage1_test'}
exec(compile(source[:source.rindex('app = QApplication()')], str(SRC), 'exec'), ns)

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

REAL = sys.__stdout__
TMP = Path(tempfile.mkdtemp(prefix='thz_thorlabs_stage1_'))
ns['QSettings'] = lambda org, name: QSettings(str(TMP / f'{org}.{name}.ini'), QSettings.IniFormat)


def data_folder(self):
    self.dataSave_path = str(TMP)
    self.ui.dataSavePath.setText(str(TMP))
    return str(TMP)


ns['moSys'].setup_data_folder = data_folder
printed = []
ns['print'] = lambda *args, **kwargs: printed.append(' '.join(str(a) for a in args))


class FakeLinearStage:
    """Like thorlabs_LinearStage_BBD202.LinearStage: move_to() / move_by() return nothing."""
    made = []
    fail_home = False

    def __init__(self, serial, channel, **kwargs):
        self.serial, self.channel, self.kwargs = serial, channel, kwargs
        self.pos, self.homed, self.closed, self.calls = 0.0, None, False, []
        FakeLinearStage.made.append(self)

    def home_with_guard(self, timeout_ms):
        if FakeLinearStage.fail_home:
            raise RuntimeError('simulated homing failure')
        self.homed, self.pos = timeout_ms, 0.0

    def move_to(self, target):
        self.calls.append(('move_to', target))
        self.pos = target

    def move_by(self, delta):
        self.calls.append(('move_by', delta))
        self.pos += delta

    def position(self):
        self.calls.append(('position', None))
        return self.pos + 0.0004

    def close(self):
        self.closed = True


ns['LinearStage'] = FakeLinearStage
app = QApplication.instance() or QApplication([])
m = ns['moSys']()
ui = m.ui
m.qwait_time = lambda ms: None
QMessageBox.warning = staticmethod(lambda *args: None)
results = []


def report(msg):
    REAL.write(msg + "\n")
    REAL.flush()


def check(label, condition, detail=''):
    results.append(bool(condition))
    report(('PASS ' if condition else 'FAIL ') + label + ('' if condition or not detail else f'  [{detail}]'))


# ---- defaults ----
check('defaults: Stage1 controller SN 73854033, channel 1; Lock-in 1 at GPIB0::3::INSTR; title names the Thorlabs Stage1',
      ui.Stage1_res.currentText() == '73854033' and ui.Stage1_ch.value() == 1
      and ui.Lockin1_res.currentText() == 'GPIB0::3::INSTR' and 'Thorlabs Stage1' in ui.windowTitle()
      and ui.connLabel_Stage1.text() == 'Stage1 (Thorlabs)',
      f'{ui.Stage1_res.currentText()!r}, {ui.Stage1_ch.value()}, {ui.Lockin1_res.currentText()!r}, {ui.windowTitle()!r}')
check('Stage1 ranges for the OPTP Thorlabs stage: iPos1 0..220 (110), Move to -50..220, current position -220..220',
      (ui.iPos1.minimum(), ui.iPos1.maximum(), ui.iPos1.value()) == (0, 220, 110)
      and (ui.stage1SetPos.minimum(), ui.stage1SetPos.maximum()) == (-50, 220)
      and (ui.stage1CurrPos.minimum(), ui.stage1CurrPos.maximum()) == (-220, 220))

# ---- Conn. Instr. ----
for name in ('activeLockin1', 'activeLockin2', 'activeStage2', 'activeRot1', 'activeRot2', 'activeRot3',
             'activeiTC', 'activePowerMeter', 'activeFlipMount'):
    getattr(ui, name).setChecked(False)
ui.activeStage1.setChecked(True)
m.connectInstruments()
stage = m.stage1
check('Conn. Instr.: Stage1 opened with the Kinesis driver (SN, channel, OPTP parameters) and homed',
      isinstance(stage, FakeLinearStage) and len(FakeLinearStage.made) == 1
      and (stage.serial, stage.channel) == ('73854033', 1)
      and stage.kwargs == {'poll_ms': 250, 'enable_state_guard': True, 'enable_wait_timeout_ms': 5000,
                           'enable_retry_count': 2, 'enable_poll_interval_ms': 100}
      and stage.homed == 60000 and ui.stage1Led.status is True and abs(ui.stage1CurrPos.value() - 0.0) < 1e-3
      and any('Stage1 connection successful (serial: 73854033, channel: 1)' in p for p in printed),
      f'made={len(FakeLinearStage.made)}, args={getattr(stage, "serial", None)}, {getattr(stage, "channel", None)}')

files = sorted(f.name for f in TMP.glob('*.ini'))
saved = QSettings(str(TMP / 'THz_emission_system_ThorlabsStage.InstrumentConnections.ini'), QSettings.IniFormat)
check('connection settings saved under their own name, not those of THz Emission v2.0',
      'THz_emission_system_ThorlabsStage.InstrumentConnections.ini' in files
      and 'THz_emission_system.InstrumentConnections.ini' not in files
      and saved.value('Stage1_res') == '73854033' and int(saved.value('Stage1_ch')) == 1
      and saved.value('Lockin1_res') == 'GPIB0::3::INSTR', f'files={files}')
ui.Stage1_res.setCurrentText('11111111')
m.load_connection_settings()
check('the saved Stage1 SN is restored', ui.Stage1_res.currentText() == '73854033')

# ---- Move to / Jog ----
ui.stage1SetPos.setValue(120.5)
moved = m.to_target_position('stage1')
check('Move to: move_to(120.5), then the position is read back into the current-position box',
      moved and stage.calls[-2:] == [('move_to', 120.5), ('position', None)]
      and abs(ui.stage1CurrPos.value() - 120.5) < 1e-3, f'calls={stage.calls[-2:]}')
ui.stage1JogStep.setValue(0.01)
m.single_move_by_step('stage1', 1)
check('Jog right: move_by(+0.01)', ('move_by', 0.01) in stage.calls, f'calls={stage.calls[-3:]}')

# ---- Scan devices ----
tools = ns['InstrumentTools']
real_kinesis, real_visa = tools.list_kinesis_serials, tools.list_visa_resources
tools.list_kinesis_serials = staticmethod(lambda: ['73854033', '27005114'])
tools.list_visa_resources = staticmethod(lambda: ['GPIB0::3::INSTR'])
m.reachable_sockets = lambda: []
try:
    m.scan_devices()
finally:
    tools.list_kinesis_serials, tools.list_visa_resources = real_kinesis, real_visa
items = [ui.Stage1_res.itemText(i) for i in range(ui.Stage1_res.count())]
check('Scan devices: Stage1 offers the Kinesis serials and keeps its setting',
      items == ['73854033', '27005114'] and ui.Stage1_res.currentText() == '73854033', f'items={items}')

# ---- Close Instr. ----
m.closeInstruments()
check('Close Instr.: Stage1 closed, reference cleared, LED off',
      stage.closed and m.stage1 is None and ui.stage1Led.status is False)

# ---- a failed connection ----
FakeLinearStage.fail_home = True
m.connectInstruments()
failed = FakeLinearStage.made[-1]
check('homing failure: Stage1 stays closed and the opened controller is released',
      m.stage1 is None and failed is not stage and failed.closed
      and any('Stage1 connection failed' in p for p in printed))

# ---- the shared Kinesis driver: a failed channel start gives the controller back ----
drv = sys.modules['thorlabs_LinearStage_BBD202']


class WatchedLock:
    """Start lock that knows which thread holds it."""
    def __init__(self):
        self._lock, self.owner = threading.Lock(), None

    def __enter__(self):
        self._lock.acquire()
        self.owner = threading.get_ident()
        return self

    def __exit__(self, *exc):
        self.owner = None
        self._lock.release()

    def held(self):
        return self.owner == threading.get_ident()


class FakeChannel:
    IsEnabled = True
    DeviceID = 'fake'
    MotorDeviceSettings = None
    fail_settings = False  # the settings step fails (after GetChannel and StartPolling)
    hold_b = None          # (started, go): StartPolling of the thread named 'B' signals and waits
    a_started = None       # event: StartPolling of the thread named 'A' signals that A holds the start lock
    lock = None            # WatchedLock of this channel's controller, to record StopPolling under it

    def __init__(self):
        self.stops, self.stops_held = 0, []

    def StartPolling(self, ms):
        if FakeChannel.a_started is not None and threading.current_thread().name == 'A':
            FakeChannel.a_started.set()
        if FakeChannel.hold_b is not None and threading.current_thread().name == 'B':
            started, go = FakeChannel.hold_b
            self.stops_when_b_started = self.stops
            started.set()
            go.wait(5)

    def StopPolling(self):
        self.stops += 1
        if FakeChannel.lock is not None:
            self.stops_held.append(FakeChannel.lock.held())

    def EnableDevice(self): pass
    def GetDeviceInfo(self): raise RuntimeError('no info')

    def LoadMotorConfiguration(self, device_id):
        if FakeChannel.fail_settings:
            raise RuntimeError('simulated settings failure')
        return type('Config', (), {'UpdateCurrentConfiguration': lambda self: None})()

    def SetSettings(self, settings, persist): pass
    def IsSettingsInitialized(self): return True


class FakeDevice:
    failing = set()  # channels whose start fails

    def __init__(self):
        self.disconnects, self.channels = 0, {}

    def Connect(self, serial): pass

    def Disconnect(self):
        self.disconnects += 1

    def GetChannel(self, index):
        if index in FakeDevice.failing:
            raise RuntimeError('simulated channel failure')
        return self.channels.setdefault(index, FakeChannel())  # one .NET channel object per index


devices = []
saved = drv.BenchtopBrushlessMotor, drv.DeviceManagerCLI, getattr(drv, 'SimulationManager', None)
drv.BenchtopBrushlessMotor = type('BBD', (), {'CreateBenchtopBrushlessMotor': staticmethod(
    lambda serial: devices.append(FakeDevice()) or devices[-1])})
drv.DeviceManagerCLI = type('DM', (), {'BuildDeviceList': staticmethod(lambda: None)})
drv.SimulationManager = type('SM', (), {'Instance': type('I', (), {'UninitializeSimulations': lambda self: None})()})
real = drv.LinearStage
real_register = real._register_channel
SERIALS = ('T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'T8')


def wait_until(condition, timeout=5.0):
    end = time.monotonic() + timeout
    while not condition() and time.monotonic() < end:
        time.sleep(0.005)
    return condition()


def open_stage(serial, channel, sim=False):
    return real(serial, channel, poll_ms=1, enable_state_guard=True, enable_wait_timeout_ms=50, use_sim=sim)


try:
    # 1. a failed start on a new controller, then a clean reconnect
    FakeDevice.failing = {1}
    try:
        open_stage('T1', 1)
        raised = False
    except RuntimeError:
        raised = True
    first = devices[-1]
    released = raised and 'T1' not in drv._BBD_REFCOUNT and 'T1' not in drv._BBD_DEVICES and first.disconnects == 1
    FakeDevice.failing = set()
    again = open_stage('T1', 1)
    reopened = drv._BBD_REFCOUNT.get('T1') == 1 and devices[-1] is not first
    again.close()
    closed = 'T1' not in drv._BBD_REFCOUNT and devices[-1].disconnects == 1
    check('driver: a failed channel start gives the controller back (reference, connection); a reconnect closes cleanly',
          released and reopened and closed, f'released={released}, reopened={reopened}, closed={closed}')

    # 2. a failed start on a controller another channel uses
    other = open_stage('T2', 2)
    shared = devices[-1]
    FakeDevice.failing = {1}
    try:
        open_stage('T2', 1)
        raised = False
    except RuntimeError:
        raised = True
    FakeDevice.failing = set()
    kept = raised and drv._BBD_REFCOUNT.get('T2') == 1 and shared.disconnects == 0
    other.close()
    check('driver: a failed channel on a controller shared with another channel leaves that channel connected',
          kept and shared.disconnects == 1 and 'T2' not in drv._BBD_REFCOUNT, f'kept={kept}, disconnects={shared.disconnects}')

    # 3. a failed second object on an open channel (Stage1 and Stage2 set to the same channel by mistake)
    first3 = open_stage('T3', 1)
    channel3 = devices[-1].channels[1]
    FakeChannel.fail_settings = True
    try:
        open_stage('T3', 1)
        raised = False
    except RuntimeError:
        raised = True
    FakeChannel.fail_settings = False
    still = raised and channel3.stops == 0 and drv._BBD_REFCOUNT.get('T3') == 1 and devices[-1].disconnects == 0
    first3.close()
    check('driver: a failed second object on the same channel leaves the first one polling and connected',
          still and channel3.stops == 1 and devices[-1].disconnects == 1 and ('T3', 1) not in drv._BBD_CHANNEL_USERS,
          f'raised={raised}, stops={channel3.stops}, disconnects={devices[-1].disconnects}')

    # 4. two objects open on one channel: closing one keeps the other polling; the last one stops it
    a4, b4 = open_stage('T4', 1), open_stage('T4', 1)
    channel4 = devices[-1].channels[1]
    a4.close()
    one_left = channel4.stops == 0 and drv._BBD_REFCOUNT.get('T4') == 1
    b4.close()
    check('driver: closing one of two objects on a channel keeps the other one polling; the last close stops it',
          one_left and channel4.stops == 1 and devices[-1].disconnects == 1, f'stops={channel4.stops}')

    # 5. a second close() of the same object
    first5, second5 = open_stage('T5', 1), open_stage('T5', 2)
    device5 = devices[-1]
    first5.close()
    first5.close()
    kept5 = drv._BBD_REFCOUNT.get('T5') == 1 and device5.disconnects == 0
    second5.close()
    check('driver: closing one object twice does not disconnect another channel of the same controller',
          kept5 and device5.disconnects == 1 and 'T5' not in drv._BBD_REFCOUNT, f'kept={kept5}, disconnects={device5.disconnects}')

    # 6. start, count and stop decisions are taken under the controller's start lock
    lock6 = drv._BBD_INIT_LOCKS['T6'] = WatchedLock()
    FakeChannel.lock = lock6
    registered_held = []
    real._register_channel = lambda self: (registered_held.append(lock6.held()), real_register(self))[1]
    anchor6 = open_stage('T6', 2)             # keeps the controller (and its channel objects) connected
    a6 = open_stage('T6', 1)                  # counted under the lock
    channel6 = devices[-1].channels[1]
    FakeChannel.fail_settings = True
    try:
        open_stage('T6', 1)                   # fails: its cleanup decides under the lock (another user: no stop)
    except RuntimeError:
        pass
    FakeChannel.fail_settings = False
    a6.close()                                # last user: stops under the lock
    FakeChannel.fail_settings = True
    try:
        open_stage('T6', 1)                   # fails with no other user: stops under the lock
    except RuntimeError:
        pass
    FakeChannel.fail_settings = False
    real._register_channel = real_register
    FakeChannel.lock = None
    anchor6.close()
    check('driver: counting and every StopPolling decision run under the controller start lock',
          registered_held == [True, True] and channel6.stops_held == [True, True],
          f'registered under lock={registered_held}, stops under lock={channel6.stops_held}')

    # 7. A fails first; B starts the same channel while A cleans up (B holds the start lock while it starts)
    a_started, b_started, b_go = threading.Event(), threading.Event(), threading.Event()
    results7, cleanup = {}, {}
    real_close = real.close

    def watched_close(self):
        if self.serial == 'T7' and threading.current_thread().name == 'A' and not cleanup:
            cleanup['b started'] = b_started.wait(5)  # B is starting the channel and not yet counted
            FakeChannel.fail_settings = False
            b_go.set()
        real_close(self)

    def run_a():
        try:
            open_stage('T7', 1)
            results7['a'] = 'opened'
        except RuntimeError:
            results7['a'] = 'failed'

    def run_b():
        results7['b'] = open_stage('T7', 1)

    anchor = open_stage('T7', 2)              # keeps the controller connected between A and B
    real.close = watched_close
    FakeChannel.hold_b, FakeChannel.a_started = (b_started, b_go), a_started
    FakeChannel.fail_settings = True          # A fails after starting the polling
    try:
        thread_a = threading.Thread(target=run_a, name='A')
        thread_a.start()
        a_first = a_started.wait(5)  # A holds the start lock before B asks for it
        thread_b = threading.Thread(target=run_b, name='B')
        thread_b.start()
        thread_a.join(10)
        thread_b.join(10)
        ended7 = not thread_a.is_alive() and not thread_b.is_alive()
    finally:
        real.close = real_close
        FakeChannel.hold_b, FakeChannel.a_started = None, None
        FakeChannel.fail_settings = False
    channel7 = devices[-1].channels[1]
    stopped_on_b = channel7.stops - getattr(channel7, 'stops_when_b_started', 0)
    opened_b = isinstance(results7.get('b'), real)
    kept7 = (a_first and ended7 and cleanup.get('b started') and results7.get('a') == 'failed' and opened_b and stopped_on_b == 0)
    if opened_b:
        results7['b'].close()
    anchor.close()
    check('driver: A fails first and B starts the same channel during the cleanup of A: B keeps polling',
          kept7 and 'T7' not in drv._BBD_REFCOUNT,
          f"ended={ended7}, B started in time={cleanup.get('b started')}, a={results7.get('a')}, b opened={opened_b}, "
          f"stops after B started={stopped_on_b}")

    # 8. a simulated object has its own device: not counted with the physical channel
    sim = open_stage('T8', 1, sim=True)
    sim_channel = devices[-1].channels[1]
    not_counted = ('T8', 1) not in drv._BBD_CHANNEL_USERS
    sim.close()
    check('driver: a simulated object is not counted with the physical objects; its close stops its own polling',
          not_counted and sim_channel.stops == 1 and devices[-1].disconnects == 1,
          f'not counted={not_counted}, stops={sim_channel.stops}')
finally:
    drv.BenchtopBrushlessMotor, drv.DeviceManagerCLI, drv.SimulationManager = saved
    real._register_channel = real_register
    FakeChannel.fail_settings, FakeChannel.hold_b, FakeChannel.lock, FakeChannel.a_started = False, None, None, None
    for serial in SERIALS:
        drv._BBD_REFCOUNT.pop(serial, None)
        drv._BBD_DEVICES.pop(serial, None)
        drv._BBD_INIT_LOCKS.pop(serial, None)
        for channel_index in (1, 2):
            drv._BBD_CHANNEL_USERS.pop((serial, channel_index), None)

m.stop_console_mirror()
ui.close()
shutil.rmtree(TMP, ignore_errors=True)
report(f'RESULT {SRC.name}: {sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
