"""inst_libs/NewFocus_stage.py against a fake New Focus 8752 on 127.0.0.1 (no instrument, no network).

The fake answers as the lab unit (firmware 1.3.1) did: '>' on connect, '<text>\\r\\n>' for a query, '>' for a
setting, '<message>\\r\\n?' for an error; 'REL A1=<n> G' is refused and DRT is unknown; 'CHL A1' answers the bare
channel number; after GO the status byte has bit 0 set for steps / velocity seconds. The RS-232 path runs through
pyserial's socket:// URL against the same fake.
"""
import re
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'inst_libs'))
from NewFocus_stage import NewFocusError, NewFocusPicomotor, parse_resource  # noqa: E402

results = []


def check(label, condition):
    results.append(bool(condition))
    print(('PASS ' if condition else 'FAIL ') + label)


def raises(fn, exc=NewFocusError, text=''):
    try:
        fn()
    except exc as e:
        return text in str(e)
    return False


class Fake8752:
    """One Telnet session at a time, like the controller."""

    def __init__(self):
        self.srv = socket.socket()
        self.srv.bind(('127.0.0.1', 0))
        self.srv.listen(1)
        self.port = self.srv.getsockname()[1]
        self.commands = []
        self.chl, self.vel, self.pos, self.rel = 0, {0: 1000, 1: 1000, 2: 1000}, 0, None
        self.moving_until, self.motor_on, self.joystick = 0.0, True, True
        self.split, self.delay, self.ver = False, 0.0, 'Version 1.3.1'
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            conn, _ = self.srv.accept()
            with conn:
                conn.sendall(b'>')
                buf = b''
                while True:
                    try:
                        data = conn.recv(4096)
                    except OSError:
                        break
                    if not data:
                        break
                    buf += data
                    while b'\r' in buf:
                        line, buf = buf.split(b'\r', 1)
                        reply = self.answer(line.decode().strip()).encode()
                        if self.delay:
                            time.sleep(self.delay)
                        if self.split and len(reply) > 1:
                            conn.sendall(reply[:-1])
                            time.sleep(0.03)
                            conn.sendall(reply[-1:])
                        else:
                            conn.sendall(reply)

    def answer(self, line):
        self.commands.append(line)
        c = line.upper()
        if c == '':
            return '>'
        if c == 'VER':
            return f'{self.ver}\r\n>'
        if c == 'STA':
            st = 0x1C if self.motor_on else 0x18
            st |= 0x01 if time.monotonic() < self.moving_until else 0
            return f'SYSTEM STATUS: 0x0\r\nA1=0x{st:X}\r\nNO ERROR, READY\r\n>'
        if m := re.fullmatch(r'CHL A1=(\d)', c):
            self.chl = int(m.group(1))
            return '>'
        if c == 'CHL A1':
            return f'{self.chl}\r\n>'
        if c == 'CHL':
            return f'A1={self.chl}\r\n>'
        if c in ('POS', 'POS A1'):
            return f'A1={self.pos}\r\n>'
        if m := re.fullmatch(r'VEL A1 (\d)=(\d+)', c):
            self.vel[int(m.group(1))] = int(m.group(2))
            return '>'
        if m := re.fullmatch(r'VEL A1 (\d)', c):
            return f'A1 M{m.group(1)}={self.vel[int(m.group(1))]}\r\n>'
        if re.fullmatch(r'REL A1=-?\d+ G', c):
            return 'TOO MANY PARAMETERS\r\n?'
        if m := re.fullmatch(r'REL A1=(-?\d+)', c):
            self.rel = int(m.group(1))
            return '>'
        if c == 'GO':
            if self.rel is not None and self.motor_on:
                self.moving_until = time.monotonic() + abs(self.rel) / self.vel[self.chl]
                self.pos += self.rel
            self.rel = None
            return '>'
        if c == 'STO':
            self.moving_until = 0.0
            return '>'
        if c in ('MON', 'MON A1', 'MOF', 'MOF A1'):
            self.motor_on = c.startswith('MON')
            return '>'
        if c in ('JON', 'JOF'):
            self.joystick = c == 'JON'
            return '>'
        return 'UNKNOWN COMMAND\r\n?'


# ---- addresses ----
check('addresses: VISA SOCKET and ASRL, COMn and a pyserial URL',
      [parse_resource(r) for r in ('TCPIP0::192.168.51.20::23::SOCKET', 'TCPIP::10.0.0.5::23::SOCKET', 'ASRL3::INSTR',
                                   'COM7', 'socket://127.0.0.1:5000')]
      == [('tcp', '192.168.51.20', 23), ('tcp', '10.0.0.5', 23), ('serial', 'COM3'), ('serial', 'COM7'),
          ('serial', 'socket://127.0.0.1:5000')])
check('addresses: a GPIB / INSTR address is refused', raises(lambda: NewFocusPicomotor('GPIB0::5::INSTR'), ValueError))

fake = Fake8752()
RES = f'TCPIP0::127.0.0.1::{fake.port}::SOCKET'
pico = NewFocusPicomotor(RES)
check('not connected: a command raises', raises(pico.version, text='Not connected'))

# ---- connection and queries ----
pico.open()
check('open: prompt on connect read, empty line answered, VER read', pico.is_open and fake.commands[:2] == ['', 'VER'])
check('version', pico.version() == 'Version 1.3.1')
check('status: driver bytes from the plain STA', pico.status() == {'A1': 0x1C} and fake.commands[-1] == 'STA')
check('status: not moving, motor on', not pico.is_moving('A1') and pico.is_motor_on('A1'))
check('selected motor: the bare number of CHL A1', pico.selected_motor('A1') == 0)
check('velocity of a motor', pico.velocity('A1', 'A') == 1000 and fake.commands[-1] == 'VEL A1 0')

n = len(fake.commands)
pico.select_motor('A1', 'B')
check('select_motor: CHL A1=1 sent and read back', fake.chl == 1 and fake.commands[n:] == ['CHL A1=1', 'CHL A1'])
pico.set_velocity('a1', 'c', 500)
check('set_velocity: VEL A1 2=500', fake.vel[2] == 500 and fake.commands[-1] == 'VEL A1 2=500')
pico.set_velocity('A1', 2, 1000)

n = len(fake.commands)
bad = [raises(lambda: pico.velocity('A0', 0), ValueError), raises(lambda: pico.velocity('B1', 0), ValueError),
       raises(lambda: pico.velocity('A32', 0), ValueError), raises(lambda: pico.select_motor('A1', 3), ValueError),
       raises(lambda: pico.select_motor('A1', 'D'), ValueError), raises(lambda: pico.set_velocity('A1', 0, 0), ValueError),
       raises(lambda: pico.set_velocity('A1', 0, 2001), ValueError)]
check('wrong driver, motor or velocity: ValueError, nothing sent', all(bad) and len(fake.commands) == n)

# ---- motion ----
n = len(fake.commands)
t0 = time.monotonic()
pico.move_relative('A1', 'C', 300)
took = time.monotonic() - t0
sent = fake.commands[n:]
check('move: VEL query, CHL set and check, REL without G, GO', sent[:5] == ['VEL A1 2', 'CHL A1=2', 'CHL A1', 'REL A1=300', 'GO'])
check('move: waits until the status says stopped (0.3 s at 1000 Hz)', took >= 0.28 and sent[5:] and set(sent[5:]) == {'STA'})
check('move: commanded steps and the fake position', pico.commanded_steps('A1', 'C') == 300 and fake.pos == 300)
pico.move_relative('A1', 2, -300)
check('move back: commanded steps 0, other motors untouched',
      pico.commanded_steps('A1', 'c') == 0 and pico.commanded_steps('A1', 'A') == 0 and fake.pos == 0)
n = len(fake.commands)
pico.move_relative('A1', 'A', 0)
check('a zero-step move sends nothing', len(fake.commands) == n)

pico.move_relative('A1', 'A', 300, wait=False)
moving = pico.is_moving('A1')
waited = pico.wait_stopped('A1')
check('wait=False returns while moving; wait_stopped waits it out', moving and waited >= 0.2 and not pico.is_moving())

n = len(fake.commands)
ok = raises(lambda: pico.move_relative('A1', 'A', 5000, timeout_s=0.5), text='still moving')
check('move timeout: STO sent, error raised, motor stopped',
      ok and 'STO' in fake.commands[n:] and not pico.is_moving())
pico.stop()
check('stop: STO', fake.commands[-1] == 'STO')

pico.motor_off('A1')
check('motor_off / motor_on', not pico.is_motor_on() and (pico.motor_on(), pico.is_motor_on())[1])
pico.joystick(False)
check('joystick off / on', not fake.joystick and (pico.joystick(True), fake.joystick)[1])

# ---- errors and odd replies ----
check('an error answer raises with its text', raises(lambda: pico.query('DRT'), text='UNKNOWN COMMAND'))
check('the session is usable after an error', pico.version() == 'Version 1.3.1')
check('the refused G form is reported', raises(lambda: pico.query('REL A1=10 G'), text='TOO MANY PARAMETERS'))
fake.split = True
check('a reply split over two packets', pico.version() == 'Version 1.3.1' and pico.status() == {'A1': 0x1C})
fake.split = False
fake.delay = 0.4
late = raises(lambda: pico.query('VER', timeout_s=0.2), text='no prompt')
fake.delay = 0.0
time.sleep(0.4)
check('a reply after the timeout is dropped, not taken as the next answer',
      late and pico.query('CHL A1') == '0' and pico.version() == 'Version 1.3.1')

answers = {'v': [], 'c': []}


def worker(key, fn):
    for _ in range(25):
        answers[key].append(fn())


threads = [threading.Thread(target=worker, args=('v', pico.version)),
           threading.Thread(target=worker, args=('c', lambda: pico.selected_motor('A1')))]
for t in threads:
    t.start()
for t in threads:
    t.join()
check('two threads: every answer belongs to its own command',
      answers['v'] == ['Version 1.3.1'] * 25 and answers['c'] == [0] * 25)

# ---- close, reopen, failures ----
pico.close()
check('close: not connected afterwards', not pico.is_open and raises(pico.version, text='Not connected'))
with NewFocusPicomotor(RES).connect() as again:
    check('the single session is free again after close', again.version() == 'Version 1.3.1')

fake.ver = 'garbage'
broken = NewFocusPicomotor(RES)
check('open with an unexpected VER answer fails', raises(broken.open, text='unexpected VER'))
fake.ver = 'Version 1.3.1'
check('a failed open leaves nothing open', not broken.is_open and NewFocusPicomotor(RES).connect().version().startswith('Version'))

free = socket.socket()
free.bind(('127.0.0.1', 0))
closed_port = free.getsockname()[1]
free.close()
check('connection refused: the one-session hint',
      raises(NewFocusPicomotor(f'TCPIP0::127.0.0.1::{closed_port}::SOCKET').open, text='one Telnet session'))

# ---- RS-232 code path (pyserial, socket:// URL to the same fake) ----
time.sleep(0.2)
ser = NewFocusPicomotor(f'socket://127.0.0.1:{fake.port}')
ser.open()
check('serial path: open and VER', ser.version() == 'Version 1.3.1')
ser.move_relative('A1', 'B', 200)
check('serial path: a move with wait', ser.commanded_steps('A1', 'B') == 200 and not ser.is_moving())
ser.move_relative('A1', 'B', -200)
ser.close()

moves = [c for c in fake.commands if c.startswith('REL') and c != 'REL A1=10 G']
check('no move of the class carried G', moves and all(re.fullmatch(r'REL A1=-?\d+', c) for c in moves))
print(f'RESULT NewFocus_stage.py: {sum(results)}/{len(results)} passed')
