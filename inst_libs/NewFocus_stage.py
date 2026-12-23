"""
New Focus (now Newport) Picomotor system: Model 8752 Ethernet controller with Model 8753 open-loop drivers.

The controller takes MCL text commands over Telnet (TCP port 23) or RS-232 (its COMPUTER port, COM A: 19200 baud,
8 data bits, no parity, 1 stop bit, null-modem cable). Every command ends with CR; the controller answers with
optional text and then the prompt '>' (accepted), or an error message and the prompt '?' (for example
'UNKNOWN COMMAND', 'TOO MANY PARAMETERS').

Lab unit (inst_docs/newfocus_Picomotor.md): 8752 at 192.168.51.20 (static) on the PC's "Ethernet 3", firmware
1.3.1, one 8753 (driver A1) with three standard Picomotors on motors A, B, C (channels 0, 1, 2).

Firmware 1.3.1 differs from the manual (Rev C describes 1.5.0 and later), as found on the lab unit:
- 'REL A1=<n> G' is refused (TOO MANY PARAMETERS): a move is REL, then GO.
- DRT is unknown. 'STA A1' answers without a prompt, so status() reads the plain 'STA'.
- 'CHL A1' answers the bare channel number ('0'); plain 'CHL' answers 'A1=0'.
- POS read 89 after a 1000-step move and 0 again after a channel change: its meaning is not clear yet, so
  commanded_steps() keeps this object's own count of the steps sent to each motor.
Checked on the lab unit: VER, STA, CHL (query and set), POS, VEL (query), ACC, MPV, TYP, REL + GO, STO.
Not checked there yet: VEL set, MON, MOF, JON, JOF, and the RS-232 port.

The 8752 serves one Telnet session at a time. A TCP connection closed before the controller's prompt arrived (a
bare port probe) left it refusing new sessions until a power cycle: connect only through this class, which reads
the prompt first, and close() it when done.

Open loop: no encoder. Steps forward and backward differ in size and depend on load, so a step count is not a
position; after a power cycle, a stall or a turn by hand the counts mean nothing.

Example:
    from NewFocus_stage import NewFocusPicomotor
    pico = NewFocusPicomotor("TCPIP0::192.168.51.20::23::SOCKET")   # or "ASRL3::INSTR" / "COM3"
    with pico.connect():
        print(pico.version())                     # 'Version 1.3.1'
        pico.move_relative("A1", "A", 1000)       # waits until the motor stops
        pico.move_relative("A1", "A", -1000)
        print(pico.commanded_steps("A1", "A"))    # 0
"""

from __future__ import annotations

import re
import socket
import threading
import time
from typing import Dict, Optional, Union

Motor = Union[int, str]     # 0, 1, 2 or 'A', 'B', 'C'

STATUS_MOVING = 0x01        # 8753 status byte, bit 0: motor is moving
STATUS_MOTOR_ON = 0x04      # bit 2: motor power driver enabled

_DRIVER = re.compile(r'^A([1-9]|[12][0-9]|3[01])$')
_TCPIP = re.compile(r'^TCPIP\d*::([^:]+)::(\d+)::SOCKET$', re.IGNORECASE)
_ASRL = re.compile(r'^ASRL(\d+)::INSTR$', re.IGNORECASE)


class NewFocusError(Exception):
    """Controller error answer, timeout or connection problem."""


def parse_resource(resource: str) -> tuple:
    """('tcp', host, port) or ('serial', port): VISA-style SOCKET / ASRL strings, 'COMn', or a pyserial URL."""
    text = resource.strip()
    m = _TCPIP.match(text)
    if m:
        return 'tcp', m.group(1), int(m.group(2))
    m = _ASRL.match(text)
    if m:
        return 'serial', f'COM{m.group(1)}'
    if re.match(r'^COM\d+$', text, re.IGNORECASE) or '://' in text:
        return 'serial', text
    raise ValueError(f'not a New Focus 8752 address: {resource!r} (TCPIP0::<ip>::23::SOCKET, ASRL<n>::INSTR or COM<n>)')


class _TcpLink:
    def __init__(self, host: str, port: int, timeout_s: float):
        self._sock = socket.create_connection((host, port), timeout=timeout_s)

    def write(self, data: bytes) -> None:
        self._sock.sendall(data)

    def read_some(self, wait_s: float) -> bytes:
        self._sock.settimeout(wait_s)
        try:
            data = self._sock.recv(4096)
        except socket.timeout:
            return b''
        if not data:
            raise NewFocusError('the controller closed the connection')
        return data

    def close(self) -> None:
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()


class _SerialLink:
    def __init__(self, port: str):
        import serial   # pyserial; imported here so that Telnet use does not need it
        self._ser = serial.serial_for_url(port, baudrate=19200, bytesize=8, parity='N', stopbits=1, timeout=0.05)

    def write(self, data: bytes) -> None:
        self._ser.write(data)

    def read_some(self, wait_s: float) -> bytes:
        self._ser.timeout = wait_s
        return self._ser.read(max(1, self._ser.in_waiting))

    def close(self) -> None:
        self._ser.close()


class NewFocusPicomotor:
    """One Model 8752 controller and the 8753 drivers (A1 to A31) on its network."""

    def __init__(self, resource: str, timeout_s: float = 3.0):
        self.resource = resource
        self.timeout_s = timeout_s
        self._kind = parse_resource(resource)   # raises ValueError for a wrong address
        self._link = None
        self._stale = False                      # a reply timed out: drain its late bytes before the next command
        self._lock = threading.RLock()           # one command and its answer at a time, across threads
        self._steps: Dict[tuple, int] = {}

    # ---------- connection ----------
    def open(self) -> None:
        """Connect, read the controller's prompt and its firmware version; on any failure nothing stays open."""
        with self._lock:
            if self._link is not None:
                return
            kind = self._kind
            try:
                link = _TcpLink(kind[1], kind[2], self.timeout_s) if kind[0] == 'tcp' else _SerialLink(kind[1])
            except ConnectionRefusedError as e:
                raise NewFocusError(f'{self.resource}: connection refused. The 8752 serves one Telnet session at a '
                                    f'time: close the other session, or power-cycle the controller.') from e
            except Exception as e:
                raise NewFocusError(f'{self.resource}: {type(e).__name__}: {e}') from e
            self._link = link
            try:
                self._drain(0.5)                     # Telnet: the prompt sent on connect
                link.write(b'\r')                     # an empty line: the controller answers with its prompt
                self._read_reply(self.timeout_s)
                self._drain(0.1)
                version = self.version()
                if 'version' not in version.lower():
                    raise NewFocusError(f'{self.resource}: unexpected VER answer {version!r}')
            except Exception:
                self._link = None
                link.close()
                raise

    def close(self) -> None:
        with self._lock:
            link, self._link = self._link, None
        if link is not None:
            link.close()

    def __enter__(self) -> "NewFocusPicomotor":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def connect(self) -> "NewFocusPicomotor":
        """Allow `with NewFocusPicomotor(...).connect():` usage."""
        self.open()
        return self

    @property
    def is_open(self) -> bool:
        return self._link is not None

    # ---------- low level ----------
    def _drain(self, wait_s: float) -> None:
        while self._link.read_some(wait_s):
            pass

    def _read_reply(self, timeout_s: float) -> str:
        buf, end = b'', time.monotonic() + timeout_s
        while time.monotonic() < end:
            buf += self._link.read_some(0.05)
            tail = buf.rstrip()
            if tail.endswith((b'>', b'?')):
                return tail.decode('ascii', 'replace')
        self._stale = True
        raise NewFocusError(f'no prompt within {timeout_s:.1f} s (received {buf!r})')

    def query(self, cmd: str, timeout_s: Optional[float] = None) -> str:
        """Send one MCL command; return its answer text without the prompt. An error answer raises NewFocusError."""
        with self._lock:
            if self._link is None:
                raise NewFocusError('Not connected. Call open() first.')
            if self._stale:
                self._drain(0.2)
                self._stale = False
            self._link.write(cmd.encode('ascii') + b'\r')
            reply = self._read_reply(self.timeout_s if timeout_s is None else timeout_s)
        text = reply[:-1].strip()
        if reply.endswith('?'):
            raise NewFocusError(f'{cmd!r}: {text or "error"}')
        return text

    @staticmethod
    def _driver(driver: str) -> str:
        d = driver.strip().upper()
        if not _DRIVER.match(d):
            raise ValueError(f'driver must be A1 to A31, not {driver!r}')
        return d

    @staticmethod
    def _motor(motor: Motor) -> int:
        m = {'A': 0, 'B': 1, 'C': 2}.get(motor.strip().upper(), -1) if isinstance(motor, str) else motor
        if m not in (0, 1, 2):
            raise ValueError(f'motor must be 0, 1, 2 or A, B, C, not {motor!r}')
        return m

    @staticmethod
    def _last_int(text: str, what: str) -> int:
        m = re.search(r'(-?\d+)\s*$', text.splitlines()[0] if text else '')
        if not m:
            raise NewFocusError(f'unexpected {what} answer {text!r}')
        return int(m.group(1))

    # ---------- information ----------
    def version(self) -> str:
        return self.query('VER')

    def status(self) -> Dict[str, int]:
        """Status byte of each driver on the network, e.g. {'A1': 0x1C}."""
        text = self.query('STA')
        drivers = {m.group(1).upper(): int(m.group(2), 16) for m in re.finditer(r'(A\d+)\s*=\s*0x([0-9A-Fa-f]+)', text)}
        if not drivers:
            raise NewFocusError(f'no driver in the STA answer {text!r}')
        return drivers

    def _status_of(self, driver: str) -> int:
        d = self._driver(driver)
        st = self.status()
        if d not in st:
            raise NewFocusError(f'driver {d} not on the network (found {", ".join(st)})')
        return st[d]

    def is_moving(self, driver: str = 'A1') -> bool:
        return bool(self._status_of(driver) & STATUS_MOVING)

    def is_motor_on(self, driver: str = 'A1') -> bool:
        return bool(self._status_of(driver) & STATUS_MOTOR_ON)

    def selected_motor(self, driver: str = 'A1') -> int:
        return self._last_int(self.query(f'CHL {self._driver(driver)}'), 'CHL')

    def velocity(self, driver: str, motor: Motor) -> int:
        """Step rate in Hz (1 to 2000)."""
        return self._last_int(self.query(f'VEL {self._driver(driver)} {self._motor(motor)}'), 'VEL')

    def position(self, driver: str = 'A1') -> int:
        """The controller's POS count for the driver (meaning on firmware 1.3.1 not clear: see the module notes)."""
        return self._last_int(self.query(f'POS {self._driver(driver)}'), 'POS')

    def commanded_steps(self, driver: str, motor: Motor) -> int:
        """Sum of the steps this object sent to the motor since it was created (not a measured position)."""
        return self._steps.get((self._driver(driver), self._motor(motor)), 0)

    # ---------- settings ----------
    def select_motor(self, driver: str, motor: Motor) -> None:
        d, m = self._driver(driver), self._motor(motor)
        with self._lock:
            self.query(f'CHL {d}={m}')
            got = self.selected_motor(d)
        if got != m:
            raise NewFocusError(f'{d}: motor channel {got} selected instead of {m}')

    def set_velocity(self, driver: str, motor: Motor, hz: int) -> None:
        hz = int(hz)
        if not 1 <= hz <= 2000:
            raise ValueError(f'velocity must be 1 to 2000 Hz, not {hz}')
        self.query(f'VEL {self._driver(driver)} {self._motor(motor)}={hz}')

    def motor_on(self, driver: Optional[str] = None) -> None:
        """Enable the motor driver (all drivers if none is given); needed before a move."""
        self.query('MON' if driver is None else f'MON {self._driver(driver)}')

    def motor_off(self, driver: Optional[str] = None) -> None:
        self.query('MOF' if driver is None else f'MOF {self._driver(driver)}')

    def joystick(self, enabled: bool) -> None:
        """JON: the 8754 joystick works stand-alone; JOF: joystick off (command mode, all its LEDs on)."""
        self.query('JON' if enabled else 'JOF')

    # ---------- motion ----------
    def move_relative(self, driver: str, motor: Motor, steps: int, wait: bool = True,
                      timeout_s: Optional[float] = None) -> None:
        """Move one motor by `steps` (negative: backward). Selects the motor, then REL and GO.

        GO starts the stored move of every driver; this class stores a move only right before its GO. With wait,
        returns when the driver reports the motor stopped; after timeout_s (default: 3 x the time at the motor's
        velocity + 5 s) it stops all motors and raises.
        """
        d, m, steps = self._driver(driver), self._motor(motor), int(steps)
        if steps == 0:
            return
        with self._lock:
            hz = self.velocity(d, m)
            self.select_motor(d, m)
            self.query(f'REL {d}={steps}')
            self.query('GO')
            self._steps[(d, m)] = self._steps.get((d, m), 0) + steps
        if wait:
            self.wait_stopped(d, abs(steps) / max(hz, 1) * 3 + 5 if timeout_s is None else timeout_s)

    def wait_stopped(self, driver: str = 'A1', timeout_s: float = 30.0, poll_s: float = 0.05) -> float:
        """Poll the status until the driver's motor stops; return the seconds waited. Timeout: stop all, raise."""
        start = time.monotonic()
        while True:
            if not self.is_moving(driver):
                return time.monotonic() - start
            if time.monotonic() - start > timeout_s:
                self.stop()
                raise NewFocusError(f'{driver} still moving after {timeout_s:.1f} s: all motors stopped')
            time.sleep(poll_s)

    def stop(self) -> None:
        """STO: stop the motors of all drivers at once."""
        self.query('STO')
