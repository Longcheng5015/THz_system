# New Focus Picomotor system (8752, 8753, 8754)

Recorded 2026-12-21 from the user's notes and photos of the three front panels. New Focus is now part of Newport.
The connector pins below are as printed on the panels; the rest is from the user's notes and not checked on the
hardware. Driver: `inst_libs/NewFocus_stage.py` (see Driver).

## Parts

- **Model 8752 Picomotor Ethernet Controller**: takes commands from a PC (Ethernet or RS-232), the joystick or a
  hand terminal, and passes them over its own network (RS-485, daisy chain) to the drivers.
- **Model 8753 Intelligent Picomotor Driver**: three motor channels (MOTOR A, B, C); drives one of them at a time.
- **Model 8754 Picomotor Joystick**: manual moves without a PC (first alignment of a mount or stage).
- **Actuators**: red New Focus Picomotor actuators, one per motor channel (serial 000604 on the one in the photo;
  model number not read yet).

![New Focus Picomotor actuator](images/newfocus_picomotor_actuator.webp)

## Connections

```
PC --(Ethernet cable, TCP/IP)--> 8752 ETHERNET (10BASE-T)
PC --(RS-232, or a USB-RS-232 cable)--> 8752 COMPUTER (COM A, DB-9)

24 VDC supply --> 8752 POWER (1: +24 V, 2: GND)
              --> 8753 POWER (two parallel terminals: one passes the supply on to the next 8753)

8752 JOYSTICK    --(RJ-45 cable)--> 8754 joystick
8752 HAND TERM.  --> hand terminal (Model 8757 in the user's notes), if one is used
8752 NETWORK OUT --(RJ-45, yellow cable)--> 8753 #1 NETWORK IN
     8753 #1 MOTOR A / B / C --> Picomotor actuators A / B / C
     8753 #1 NETWORK OUT --> 8753 #2 NETWORK IN ... (up to 31 driver nodes)
     last 8753 of the chain: termination DIP switches on
```

Only the 8752's ETHERNET socket is Ethernet. JOYSTICK and NETWORK OUT of the 8752, and NETWORK IN / OUT of the
8753 and 8754, are RJ-45 sockets of the controller's own network and carry +5 V (pin 7 on the 8752, pin 1 on the
8753 NETWORK IN): never connect them to a PC or a LAN.

## Front panels (as printed)

Model 8752:

![Model 8752 front panel](images/newfocus_8752_panel.webp)

| Socket | Type | Pins |
|---|---|---|
| ETHERNET | RJ-45, "10 BASE-T TCP/IP" | 1 +TX, 2 -TX, 3 +RX, 6 -RX; 4, 5, 7, 8 NC |
| COMPUTER | DB-9, "COM A RS-232" | 1 NC, 2 RX, 3 TX, 4 STAT, 5 GND, 6 HRST, 9 +5V; 7 and 8 not labelled |
| HAND TERM. | modular jack (not DB-9), "COM D RS-232" | 1 RX, 2 TX, 3 -D, 4 +D, 5 GND, 6 +5V |
| JOYSTICK | RJ-45, controller network | 1 NC, 2 GND, 3 +RX, 4 -RX, 5 -TX, 6 +TX, 7 +5V, 8 GND |
| NETWORK OUT | RJ-45, controller network | as JOYSTICK |
| POWER | terminal block | 1 POWER(+) 24 VDC, 2 POWER GND |

Also: DIP switches SW1 to SW8 marked "RESERVED"; one red LED.

Model 8753:

![Model 8753 front panel](images/newfocus_8753_panel.webp)

| Socket | Type | Pins |
|---|---|---|
| NETWORK IN | RJ-45 | 1 +5V, 2 GND, 3 +TX, 4 -TX, 5 -RX, 6 +RX, 7 -A in, 8 +A in |
| NETWORK OUT | RJ-45 | 1 NC, 2 GND, 3 +TX, 4 -TX, 5 -RX, 6 +RX, 7 -A out, 8 +A out |
| MOTOR A, B, C | 4-pin modular jack | 1 NC, 2 GND, 3 MOTOR, 4 GND |
| POWER (two, in parallel) | terminal block | 1 POWER(+) 24 VDC, 2 POWER GND |

Also: DIP switches "TERMN RES XMT" and "TERMN RES RCV" (on to the right): the network's termination resistors, on
in the last 8753 of the chain for reliable communication; one LED.

Model 8754:

![Model 8754 joystick](images/newfocus_8754_joystick.webp)


- NETWORK IN and NETWORK OUT sockets.
- LEDs: SET X, DRIVER 1, DRIVER 2, DRIVER 3 (left); SET Y, MOTOR A, MOTOR B, MOTOR C (right): the selected driver
  and motor.
- Buttons: SET AXIS / ENABLE, DRIVER, MOTOR (below the stick); an X/Y button on the right; DIP switches SW1, SW2
  marked "RESERVED".
- Stick: X- / X+ and Y+ / Y-, continuous or fine moves of the selected motor.

## Motion (user's notes)

- Open loop: no encoder. After a power cycle, a stall, a hard stop or a turn by hand, the controller's step count
  no longer gives the real position. Closed-loop absolute positions need the 8751-C driver with closed-loop
  actuators.
- Step: standard Picomotors typically < 30 nm (the miniature ones < 100 nm), stick-slip drive. The step varies with
  load, preload, thread condition and pulse rate, and gets clearly smaller near the maximum load.
- So take < 30 nm as the smallest increment, not as positioning accuracy. For alignment or scans that must be
  repeated across days, or for calibrated displacements, close the loop with a measurement (power meter,
  interferometer, camera).

## Network (8752)

From the Rev C manual (see Manuals; pages of the manual):

- 10BASE-T. MCL text commands over Telnet, TCP port 23; a web page shows the current IP settings; no other
  protocols (p. 48).
- Factory default `IPMODE=DHCP`: at power-up or reset the controller asks a DHCP server for its address; default
  host name `NF8752-xxxxxx`, the last three bytes of its MAC address (p. 48). Without a DHCP server it gets no
  address (p. 52-53).
- Static address: `IPMODE STAT`, `IPADDR`, the netmask and `GATEWAY`, then `SAV` and a restart (power cycle,
  the `RESET` command, or the joystick buttons Set Axis/Enable + Motor + X+Y Enable); new settings take effect
  only after the restart (p. 50-53, 95-96). They can be set from the COMPUTER port (COM A), the hand terminal or
  Telnet. `IPADDR`, `HOSTNAME` and `MACADDR` without an argument query the values (p. 95-98).
- DIP switch SW1 up and a reset: back to the factory network settings, then SW1 down and `SAV` (p. 49-50).
  SW2 on: Telnet asks for a password (default empty, set with `PASSWD`) (p. 97-98).

COMPUTER port (COM A): DB-9 null-modem cable, 19200 baud, 8 data bits, 1 stop bit, no parity (p. 26-27; not used
here).

### This unit: static 192.168.51.20 (set 2026-12-23)

The lab PC talks to the 8752 through its own USB network adapter, "Ethernet 3" (Lenovo USB Ethernet), static
192.168.51.10/24; "Ethernet 2" (192.168.50.10/24) stays for the Mercury iTC (192.168.50.100).

| Setting | Value |
|---|---|
| IP address | 192.168.51.20, static (`IPMODE=STAT`, saved) |
| Gateway | 192.168.51.10 (the PC) |
| Telnet | TCP port 23, no password (DIP SW2 off); prompt `>` |
| Firmware | `Version 1.3.1` |
| MAC address | `00-90-C2-80-5D-A5`; host name `nf8752-805da5` |
| Link | 10 Mbps |

- Commands end with CR (`\r`). A query answers `<text>\r\n>` (`IPMODE=STAT`, `IPADDR=192.168.51.20`,
  `GWay:192.168.51.10`, `MAC: 0090c2-805da5`); a setting answers only `>`, so read it back to check it.
- How it was set: as delivered it was in DHCP mode and, with no DHCP server on the cable, had no address (one DHCP
  DISCOVER about 2 s after power-up, then silence; seen with `pktmon`). A one-shot DHCP server on the PC, answering
  only this MAC, leased it 192.168.51.20 (it took the lease, sent a RELEASE at once and took it again 3 s later).
  Then over Telnet: `IPMODE=STAT`, `IPADDR=192.168.51.20`, `GATEWAY=192.168.51.10`, `SAV`, and a power cycle; it
  came back on 192.168.51.20 with no DHCP server. The netmask was not set (no command found in the manual text);
  the address works on the PC's /24.
- If it is ever unreachable: DIP SW1 up and a reset restore the factory DHCP mode (p. 49-50); then a DHCP lease
  from the PC and the Telnet commands above again.

## Manuals (local copies, not in git)

Downloaded 2026-12-21 into the git-ignored `manuals/NewFocus_Picomotor/`; not read yet for these notes. No official
Newport / MKS copy was found for the 8752, 8753 or 8754 (Newport hosts the manuals of newer Picomotor models such as
the 8742); both files are third-party mirrors. Contents below as listed by the search, not checked.

- `NewFocus_87XX_Intelligent_Picomotor_Modules_Manual_RevC.pdf` (5.2 MB): the "Intelligent Picomotor Control
  Modules" user's guide, Rev C, covering the 8752 Ethernet controller, the 8753 driver, the 8754 joystick and the
  8757 hand terminal among others. From
  https://7id.xray.aps.anl.gov/internal/hardware/motion/pico/87XX_Manual_RevC.pdf (also at
  https://www.artisantg.com/info/87xx_manual_revc.pdf). SHA-256
  `a0b13656a5ff2f4df579d79f47dac4adc62a44f09de0853c15552978aed7cff6`.
- `NewFocus_Picomotor_Users_Guide_15236_older.pdf` (1.6 MB): an older New Focus user's guide covering the 8750
  network controller, the 8753 driver and the 8754 joystick. From
  https://loel.ucolick.org/manual/SAO/documents/New%20Focus/Users%20Guide15236.pdf. SHA-256
  `bb156c97dabc3289dfd72305c968de0f35ccb9d70e3bca509c8c5fcf5fe32907`.

## Driver: `inst_libs/NewFocus_stage.py` (2026-12-23)

`NewFocusPicomotor(resource)`: one 8752 and the 8753 drivers (A1 to A31) on its network. No GUI uses it yet.

- Address: `TCPIP0::192.168.51.20::23::SOCKET` (Telnet), or `ASRL<n>::INSTR` / `COM<n>` (RS-232, 19200 baud,
  8N1). The strings look like the VISA addresses of the other drivers, but the module talks through a plain socket
  or pyserial: the controller ends a reply with its prompt (`>`, or `?` after an error), not with a line end, so a
  line-based VISA read would wait for its timeout.
- `open()` / `close()`, `connect()` and `with`. `open()` reads the prompt, sends an empty line, reads `VER`, and
  closes the link again on any failure.
- Queries: `version()`, `status()` (status byte per driver), `is_moving()`, `is_motor_on()`, `selected_motor()`,
  `velocity()`, `position()` (POS), `commanded_steps()` (this object's own count of the steps sent to a motor).
- Settings: `select_motor()`, `set_velocity()` (1 to 2000 Hz), `motor_on()` / `motor_off()`, `joystick()`.
- Motion: `move_relative(driver, motor, steps, wait=True)` (VEL query, CHL, REL, GO, then status polling until the
  motor stops; on timeout STO and an error), `wait_stopped()`, `stop()` (STO, all drivers). Motors 0, 1, 2 or
  'A', 'B', 'C'.
- One lock per object: a command and its answer, and the CHL, REL, GO of one move, are never interleaved with
  another thread's commands. An error answer raises `NewFocusError` with the controller's text.

Firmware 1.3.1 (this unit) against the manual, which describes 1.5.0 and later: `REL A1=<n> G` is refused (TOO
MANY PARAMETERS), so a move is REL, then GO; `DRT` and `HELP` are unknown; `STA A1` answers without a prompt, so
the module reads the plain `STA`; `CHL A1` answers the bare number. Checked on this unit: VER, STA, CHL (query and
set), POS, VEL (query), ACC, MPV, TYP, REL + GO, STO, the empty line. Not yet: VEL set, MON, MOF, JON, JOF, the
RS-232 port.

One Telnet session at a time: a TCP connection closed before the prompt arrived (`Test-NetConnection` to port 23,
2026-12-23) left the 8752 refusing connections until a power cycle. The GUIs' Scan devices checks SOCKET addresses
entered in the VISA boxes by such a bare TCP connect: when the module goes into a GUI, keep the 8752's address out
of those boxes, or check it by reading the prompt.

Verification:

- `python OPTP_System/tests/test_newfocus_stage.py`: 36/36 against a fake 8752 on 127.0.0.1 that answers as this
  unit did (addresses, queries, settings, moves with waiting and timeout, error answers, a reply split over two
  packets, a late reply, two threads, close and reopen, a failed open, connection refused, the RS-232 code path
  through pyserial's `socket://`). Six mutants each fail it: REL with G instead of GO, no lock, a late reply not
  drained, status from `STA A1`, a failed open keeping its link, a move not waiting.
- On this unit (2026-12-23, queries only): the module opened twice in a row (0.9 s and 1.4 s), read
  `Version 1.3.1`, status 0x1C (motor on, not moving), channel 0, 1000 Hz on all three motors, POS 0, and closed.
- First axis test (2026-12-23, agreed with the user, who watched the stages; script, not the module): motors A, B,
  C each +1000 then -1000 steps at 1000 Hz. All three stages moved. The status bit "moving" cleared about 0.4 s
  after GO (1000 steps at 1000 Hz should take about 1 s), and POS read 89 after +1000 and -89 after -1000; after a
  channel change POS was 0 again.

Open:

- What POS counts on firmware 1.3.1, and whether a REL of n steps gives n steps (time a longer move and compare
  with the stage).
- The actuator model, and which stage each motor moves.
- A GUI that uses the module.
