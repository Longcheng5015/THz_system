# THz System Control & Data Acquisition GUI

Windows laboratory control software for terahertz spectroscopy, optical pump–THz probe measurements, magneto-optical measurements, and spatial imaging. Four PySide6 applications share instrument drivers and scan utilities, with interfaces designed in Qt Designer and live plots built with pyqtgraph.

## Latest versions

Packaged Windows applications and their hardware requirements are listed in [releases](releases/README.md).

Current source versions as of **2026-12-27**. Each application has its own Python entry point and matching UI file.

| System | Latest version | Python entry point | Qt Designer UI |
| --- | --- | --- | --- |
| OPTP | **v5.0** | [OPTP_system_iTC_v5.0.py](OPTP_System/OPTP_system_iTC_v5.0.py) | [OPTP_iTC_main_v5.0.ui](OPTP_System/OPTP_iTC_main_v5.0.ui) |
| Magneto-optical (MO) | **v3.6** | [MO_system_iTC_v3.6.py](MO_System/MO_system_iTC_v3.6.py) | [MO_system_iTC_v3.6.ui](MO_System/MO_system_iTC_v3.6.ui) |
| OPTP Imaging | **v2.6** | [OPTP_iTC_image_v2.6.py](OPTP_image_System/OPTP_iTC_image_v2.6.py) | [OPTP_iTC_image_v2.6.ui](OPTP_image_System/OPTP_iTC_image_v2.6.ui) |
| THz Emission | **v3.0** | [THz_emission_system_PIStage_v3.0.py](THz_emission_system/THz_emission_system_PIStage_v3.0.py) | [THz_emission_system_PIStage_v3.0.ui](THz_emission_system/THz_emission_system_PIStage_v3.0.ui) |
| THz Emission, Thorlabs Stage1 | **v1.6** | [THz_emission_system_ThorlabsStage_v1.6.py](THz_emission_system/THz_emission_system_ThorlabsStage_v1.6.py) | [THz_emission_system_ThorlabsStage_v1.6.ui](THz_emission_system/THz_emission_system_ThorlabsStage_v1.6.ui) |

Older versions stay in each system folder (THz Emission v1.0-v1.61 in `THz_emission_system/old_version/`).

## Shared capabilities

- **Instrument configuration:** editable VISA addresses, controller serial numbers and channels in the Inst. Config. tab; connection settings saved separately for each system. **Scan devices** lists the VISA resources and Thorlabs Kinesis serials visible to the PC, plus the Mercury iTC Ethernet address (`TCPIP0::192.168.50.100::7020::SOCKET`, or a SOCKET address already entered) when its TCP port answers. VISA cannot list raw network sockets, so only these addresses are checked; no network range is scanned.
- **Lock-in settings:** X-channel Auto Zero and an editable decimal Phase field for each SR830. Enter a number; the degree symbol is added automatically. Connecting reads sensitivity, time constant and phase without writing defaults or changing acquisition Wait(ms) and multipliers. Failed readbacks show unknown settings; before connection, existing defaults remain. Phase is also read back after edits. The controls have multiline help and are disabled during scans.
- **Acquisition:** SR830 X/Y readings, linear and rotary stage scans, repeat measurements, temperature sequences, and live time-domain/frequency-domain plots where supported by the selected mode.
- **Coupled rotary scans:** pair the checked axes by point index, with equal point counts and individual starting angles/steps. Rot1 and Rot2 can scan together with Rot3 unchecked, regardless of Rot3's point count; unchecked axes receive no movement commands. Independent mode retains its Cartesian scan pattern. Calibration remains driven by Rot2.
- **Temperature control:** Oxford Mercury iTC setpoints, stability monitoring, heater/PID controls and temperature display, over USB/serial (for example `ASRL11::INSTR`) or Ethernet (`TCPIP0::<IP>::7020::SOCKET`). The iTC occasionally drops a newly opened Ethernet connection; the shared driver checks each new Ethernet session with `*IDN?` and reconnects automatically, up to three attempts.
- **Beam control:** manual Block/Pass and AutoBlock through a Thorlabs flip mount, with a selectable physical Pass channel. Temperature/soak timing follows each system's scan logic.
- **Pump power:** PM100D live display in mW, wavelength and range settings, Zero, and optional Record. With Record and AutoBlock enabled, the program waits for the meter to settle and averages readings while the beam is blocked, just before passing it at each temperature point, or once for a scan without temperature points. Results are saved with the measurement data.
- **Interface screenshots:** Screenshot captures the visible application interface, including plots and the selected tabs, during or after a scan. It saves beside the current/latest data file with the same basename and a `.png` extension; before the first scan, it uses the selected data folder and the system's time/mode/suffix naming convention. In OPTP (v4.01 and later) each click saves a separate PNG with a date/time suffix; in the other systems repeated clicks update the same screenshot.
- **Scan configurations:** **Imp. Conf. / Exp. Conf.** beside Screenshot load/save JSON recipes for each system's stage/rotary scan settings, ordered temperature list, acquisition waits, beam controls and power-record settings, plus its own additional scan controls. Import validates the complete recipe and referenced calibration file, then restores the UI/model without operating instruments; THz Emission PIStage v2.9 also saves the lock-in settings and sends them to the lock-ins (see THz Emission). Other hardware settings, live readouts and data paths are excluded. Each system has a distinct format identifier to prevent cross-system imports. Import is disabled during scans; export remains available and saves current UI values. Calibration files remain external and must be available when importing. THz Emission v2.4 adds **Queue Conf.**, which runs several recipes one after another, and v2.5 its order window, the Scan Queue box and Ref. Block (see THz Emission).
- **Data and logs:** HDF5 measurement files and a daily `ScanLog_YYYY-MM-DD.txt` containing scan conditions and progress events.
- **Scan points and missing data (OPTP v4.4, MO v3.0, OPTP Imaging v2.1, THz Emission v1.9):** Stage2 and the rotaries are moved and read back only when their target changes; each active Lock-in is read with one `SNAP? 1,2` (X and Y at the same instant, no 50 ms gap); a Lock-in is read only when its active box is ticked, and Lock-in 2 alone waits its own wait time. Points not acquired are NaN in the HDF5 data: a Lock-in not used, a failed move or read (OPTP ends the scan instead), and the points not reached after a stop; offline analysis should use NaN-aware statistics. A trace with missing points or fewer than 3 points shows no FFT spectrum. Jog buttons are disabled and both Realtime displays switched off during a scan; controls come back when the scan thread has ended; Exit stops a running scan and closes the instruments only after it has ended.
- **Realtime lock-in display (OPTP v4.5, MO v3.1, OPTP Imaging v2.2, THz Emission v2.0):** each Realtime switch reads its lock-in in a background thread every Wait(ms), counted from the start of one read to the next, so other work in the window no longer delays or bunches the reads. The Realtime interval follows every change of the Wait box: a typed value when the edit is finished, the mouse wheel, the arrow keys, and the time constant or multiplier (before, only typing did). Every 50 intervals (at most one line every 10 s), at an interval change and at switch-off, Live Process shows the real intervals and read times, for example `Realtime realDisChart1 (lockin1): 50 intervals, min 300 / median 301 / max 302 ms (set 300 ms); read time median 12 / max 15 ms`. A failing lock-in is retried 1 s after each failed read. A scan waits for a Realtime read in progress before it starts; Exit and closing the window stop the readers first. The shared SR830 driver lets only one command or query at a time reach each lock-in address (also when both Lock-in boxes are set to the same instrument).
- **Clear Display (all four systems from these versions):** first button of the Scan-tab action row; clears the four Lock-in X/Y traces and both Realtime traces, also during a scan, without touching data or number boxes.
- **Live Process (all four systems):** a read-only box shows the program's console output (print messages and errors) from program start until it quits. The terminal still receives the same text; the box keeps the latest 1000 lines and is not cleared between scans. Since OPTP v4.3, THz Emission v1.8, MO v2.9 and OPTP Imaging v2.0, the same text is also appended at once to a daily `LiveProcess_YYYY-MM-DD.txt` in the data folder, which keeps everything (one header per program session); in OPTP v4.2 and THz Emission v1.7 it is display only, and earlier MO and OPTP Imaging versions have no Live Process box. MO and OPTP Imaging share `TPOP_Data/`, so on a day both are used they write to the same file, as they do for ScanLog. The box is below ScanLog on the Inst. Config. & Log tab up to OPTP v4.5, MO v3.1, OPTP Imaging v2.2, THz Emission v2.0 and Thorlabs Stage1 v1.0, and on the main measurement page from the next versions (see Main window layout).
- **Main window layout (OPTP v4.6, MO v3.2, OPTP Imaging v2.3, THz Emission v2.1, Thorlabs Stage1 v1.1; .ui only, program code unchanged):** Live Process is below the six plots of the right-hand column, in a splitter with them (the divider can be dragged), visible on both tabs, 8 lines high; the polarisation chart (in OPTP Imaging the live image) and the Mercury iTC and Temperature Scan boxes above it are lower. On the Scan tab the Lockin 1/2 realtime charts are 96-126 px high: a taller window gives its extra height to them first, up to 126 px, and the rest evenly to the gaps between the boxes; the bottom edges of Rot3, General Config and Live Process are level. The scan progress readouts (Curr.Scan, Curr.Step, Curr.NO, Curr. Pos.) are read-only grey boxes; the title is 18 pt; an empty configuration tab was removed. Details and heights per system in the development logs.
- **Lock-in LEDs, alignment and display (OPTP v4.7, MO v3.3, OPTP Imaging v2.4, THz Emission v2.2; first in Thorlabs Stage1 v1.2 / v1.3):**
  - Each Lock-in box has a connection LED, on while the lock-in is connected; its 'active' box sits on the line of the Sensitivity box.
  - The Lock-in boxes and Live Process take their height limits from their contents, so the Scan tab also fits with PySide6 6.11. Live Process uses all 8 lines; before, its bottom line stayed empty.
  - F. Min / F. Max (the display range of the spectrum) stay usable during a scan.
  - Rot3's Step NO., Curr.NO and Curr. Pos. are on one line, and its buttons are higher; both span the width of the Cali. file box.
  - The "..." button of the save path is square, in the row of the path box. Run / Stop / Exit end level with Close Instr.
  - The jog arrows of the five stages are 30 px wide, and each jog row is as wide as its Move to row.
  - The Mercury iTC and Temperature Scan boxes line up with the two plot columns below them. OPTP and OPTP Imaging therefore open slightly wider (1684 / 1667 px).
  - With the Windows 11 style, the buttons have a darker grey outline.
  - The scan, instrument and data code is unchanged.
- **Notification e-mail (OPTP v4.8, MO v3.4, OPTP Imaging v2.5, THz Emission v2.3; first in Thorlabs Stage1 v1.4):** Notify is the last configuration tab on Inst. Config. & Log. It follows Peak search and PM config in OPTP and PM config alone in the other systems. Tick the box, select a Sender account set up on this PC and enter the Recipient. At the end of each scan, the program e-mails the ScanLog block for that scan to the chosen recipient. The subject says whether the scan finished, stopped, aborted or failed. The LED lights when the recipient is valid and the sender logs in to the mail server without sending anything. Config. Mail copies the account setup command to the clipboard. Run it in a new PowerShell window and enter the address and app password. The password is stored encrypted for the Windows user. Update lists the accounts again. Each system keeps its own settings for the tick box, sender and recipient. All use `func_cores/sys_com_core.py`.
- **Queue Conf., Ref. Block and the scan-state display (OPTP v4.9, MO v3.5, Thorlabs Stage1 v1.5, OPTP Imaging v2.6; first in THz Emission v2.4 - v2.7, described there):** several saved recipes run one after another with an order window and a Scan Queue box; Ref. Block measures a recipe with the beam blocked; every flip mount move of a scan is a dated ScanLog line; a status bar strip shows the queue position, the points out of their totals, the beam state and the time; Save Name and the save path are read-only; the flip mount Pass channel and Record's settle / average are on Inst. Config. > PM config; instrument boxes whose 'active' box is unticked are grey; rotary steps can be negative. OPTP and MO block for a Ref. Block scan at their own Pass points (OPTP: after the temperature stabilization with Pass -> Soak, otherwise before the peak search; MO and OPTP Imaging: after each temperature point's soak, otherwise before the data file). OPTP's queued scans do not ask its drift question, and its plan is checked before each queued scan starts. MO's strip follows MO's own planner.
- **Review fixes (OPTP v4.9, MO v3.5, Thorlabs Stage1 v1.5, THz Emission v2.8, OPTP Imaging v2.6):** from read-only Codex reviews of the ports and of THz Emission v2.8. A failed flip mount move, a failed connect and a closed mount show the beam state as unknown (before, the last confirmed state stayed) and restart Record's settle time. A data file never overwrites an existing one: it is created exclusively, with `_2`, `_3` ... while the name exists (a queue keeps its folder after midnight, where the time of day can repeat); other file errors end the scan as before. A queue that stops before its first scan ran blocks the beam when AutoBlock is on, and its stop line says whether the Block was confirmed (before, only a scan's end blocked it). The strip's polarization total follows the planner (THz Emission, Thorlabs Stage1, OPTP); MO's strip counts the points of multi-segment stage scans. The Queue Conf. tooltip names one data file per temperature point and the order window.
- **Review follow-ups (OPTP v5.0, MO v3.6, THz Emission v2.8, Thorlabs Stage1 v1.6, OPTP Imaging v2.6):** the remaining review findings, fixed at the user's request. A flip mount Block that fails before a temperature change, or for Record, now aborts the scan: the end Block is still tried and a queue stops. Before, the ramp went on with the sample possibly exposed, or the scan went on to the Pass. A Stop pressed while the mount moves to that Block now also ends the scan before the ramp. In Independent mode an unticked rotary keeps its start angle, so the states left in its boxes no longer repeat every point (the shared planner is unchanged; each program gives it no states for an unticked rotary). During a scan the Lock-in reading boxes show the scan's readings instead of a value from before it (outside a scan they stay the Realtime readouts). With Ref. Block, OPTP runs no drift compensation and no beam settle wait, and MO no Stage2 peak search; THz Emission has no 1D_THz mode and OPTP Imaging's peak search is switched off, so they run no peak tracking anyway. MO's Stop ends the Stage2 peak search at once, also during its settle wait. Inactive instruments are a darker grey (#808080), and the Flip Mount / Power Meter rows leave no empty patch at wide windows. Two layout variants of the left half were reviewed and not kept: the original layout stays.

## System features

### OPTP — v5.0

Optical pump–THz probe spectroscopy with Stage1 as the THz detection delay and Stage2 as the pump delay.

Changes since v3.9:

- **v4.0:** manual **Home** buttons for Stage1 and Stage2 beside their iPos inputs; a new **Go to T** first stops the running temperature-stabilization worker before sending the setpoint. If it does not stop within 2 s, a manual request is rejected and an automated scan request ends the scan with an error.
- **v4.01:** the current stage positions and rotary angle are shown before a peak search starts; Save Name refreshes as soon as a scan starts; each Screenshot click saves a separate timestamped PNG.
- **v4.2:** Live Process console view below ScanLog (see Shared capabilities). A Realtime lock-in display without a connected lock-in prints its warning once per switch-on instead of on every update.
- **v4.3:** Scan devices offers the Mercury iTC Ethernet address (see Shared capabilities). Live Process output is also saved to a daily `LiveProcess_YYYY-MM-DD.txt`.
- **v4.4:** scan-point speed and fixes from THz Emission v1.9 (see Shared capabilities). A failed move or Lock-in read still ends the scan, as since v3.5; Clear Display also clears the Realtime traces.
- **v4.5:** Realtime lock-in display in a background thread, interval following the time constant, real intervals in Live Process (see Shared capabilities).
- **v4.6:** main window layout (see Shared capabilities); the window opens at 1663 x 1008 (its Stage rows with the Home buttons are higher than in the other systems).
- **v4.7:** Lock-in LEDs, alignment and display (see Shared capabilities). OPTP keeps its Phase arrows; the window opens at 1684 x 1008 so that the Mercury iTC box lines up with the plot column below it. Also packaged as a single-file Windows program: [releases/OPTP_System/v4.7](releases/README.md).
- **v4.8:** notification e-mail (see Shared capabilities).
- **v4.9:** Queue Conf., Ref. Block, beam history, Scan Queue box, status bar strip, read-only save boxes, set-once settings on Inst. Config., dimmed inactive instruments and negative rotary steps, with the review fixes (see Shared capabilities). A recipe with Drift comp. needs TDS Ppos, Stage1 and Lock-in 1 to be queued; a queued scan does not ask the drift question; a queue stops if a scan is refused when it should start. The Power Meter row has no empty patch.
- **v5.0:** the review follow-ups (see Shared capabilities). A Ref. Block scan runs no drift compensation: no question, no peak search; the recipe's TDS Ppos and start positions are used, and a queued Ref. Block recipe needs no TDS Ppos. It has no beam settle wait either.

- **Scan modes:** `THz_Scan` for THz waveforms, `1D_THz` for pump-delay traces at a fixed THz detection position, `2D_THz` for a full THz waveform at each pump delay, and `POL_2D` for polarization scans.
- **Peak tracking:** **Drift comp.** enables the two-round search around `TDS Ppos` in every mode, with or without temperature scanning. The initial search runs before acquisition, once per temperature when ScanT is active. In `1D_THz`, changing active rotary angles also triggers a search before the first sweep at the new angles, even with Stage2 Repeat = 1 or Re-peak OFF. Searches use the current planned angles, including interpolated calibration angles. A fixed-Stage1 `1D_THz` scan follows the found peak directly; other modes and multi-point Stage1 scans retain their window offset. Stage2 compensates the actual Stage1 correction according to Forward/Reverse. Drift comp. OFF disables all automatic searches.
- **Repeat peak search:** `Re-peak: ON` is the default. With **Drift comp. ON, `1D_THz`, and Stage2 Repeat > 1**, it searches before repeats 2, 3, etc. at the current angle, independently of ScanT. OFF skips these same-angle repeat searches while retaining the initial and angle-change searches. Each search updates subsequent scan positions without repeating the temperature wait, sample soak or beam-settle wait. Other modes, including `THz_Scan`, `2D_THz` and `POL_2D`, retain their initial search only.
- **Beam-heating wait:** Peak search settings offer `Pass → Soak` and `Soak → Pass`. With AutoBlock and temperature scanning enabled, `Beam settle (min)` adds a full extra wait after both sample soak and beam pass, before peak search or acquisition. Default: **5 minutes**; 0 skips this extra wait.
- **Lock-in controls:** each SR830 has **Auto Zero** for its X-channel auto offset, plus an editable decimal Phase field. Phase arrows apply **1-degree steps immediately**; typed decimals commit on Enter or focus loss with 0.01-degree precision. Connection reads **sensitivity, time constant and phase** without writing defaults, and preserves the current acquisition waits and multipliers. Failed readbacks show unknown settings. Auto Zero refreshes the actual X reading. Both controls are disabled during a scan; front-panel versus X-readback behavior after Auto Zero remains a hardware verification item.
- **Scan configurations:** OPTP recipes also include peak tracking, repeat peak search and beam-settle timing. Export uses current UI values, including positions updated by re-peaking.
- **Scan handling:** scan plans are validated before startup and compensated travel is checked after searching. Movement/Lock-in communication errors and temperature-start failures abort through file cleanup. Unacquired samples are NaN. Lock-in Realtime buttons switch off for scanning and remain off afterwards; scan charts still update, and active-instrument checkboxes retain their settings.

### MO — v3.6

Magneto-optical measurements using a Thorlabs linear Stage1 and Newport PM500 Stage2, with polarization control and temperature sequences.

- **v2.8:** Scan devices offers the Mercury iTC Ethernet address. Conn. Instr. now connects the iTC: v2.0-v2.7 called a heater-limit method the iTC driver does not have and failed after opening the iTC, over USB as well.
- **v2.9:** Live Process box below ScanLog, also saved to a daily `LiveProcess_YYYY-MM-DD.txt` (see Shared capabilities); the Realtime lock-in display no longer prints every update, and its missing-lock-in warning appears once per switch-on.
- **v3.0:** scan-point speed and fixes from THz Emission v1.9 (see Shared capabilities); a failed move now skips the point (before, the Lock-ins were read at the wrong position); the Stage2 peak search voids the cached Stage2 target; new Clear Display button.
- **v3.1:** Realtime lock-in display in a background thread, interval following the time constant, real intervals in Live Process (see Shared capabilities).
- **v3.2:** main window layout (see Shared capabilities).
- **v3.3:** Lock-in LEDs, alignment and display (see Shared capabilities).
- **v3.4:** notification e-mail (see Shared capabilities).
- **v3.5:** Queue Conf., Ref. Block (at both of MO's Pass points), beam history, Scan Queue box, status bar strip, read-only save boxes, set-once settings on Inst. Config., dimmed inactive instruments and negative rotary steps, with the review fixes (see Shared capabilities).
- **v3.6:** the review follow-ups (see Shared capabilities). Stop ends the 1D_THz Stage2 peak search at once (the beam passes during it), and a Ref. Block scan runs no Stage2 peak search. The folder chosen with "..." is where the data, ScanLog and Live Process files go (before, it was only shown).

- **Scan modes:** `1D_POL`, `POL_2D`, `THz_Scan`, `1D_THz` and `2D_THz`.
- Independent or coupled rotary motion, including calibration-file-based polarization settings.
- Temperature stabilization followed by a configurable sample-soak wait. Routine MO scans retain their existing behavior; this version adds no new peak-search workflow.
- Integrated PM100D display, configuration, Zero and pump-power Record alongside AutoBlock and ScanLog. Acquisition supports operation without Lock-in 2; disconnected Lock-in channels retain zero placeholders in this system's data.

### OPTP Imaging — v2.6

Spatial THz/OPTP acquisition with an XY raster and a live image display.

- **v1.9:** Scan devices offers the Mercury iTC Ethernet address.
- **v2.0:** Live Process box below ScanLog, also saved to a daily `LiveProcess_YYYY-MM-DD.txt` (see Shared capabilities); the Realtime lock-in display no longer prints every update, and its missing-lock-in warning appears once per switch-on.
- **v2.1:** scan-point speed and fixes from THz Emission v1.9 (see Shared capabilities); a failed move now skips the point (before, the Lock-ins were read at the wrong position), and the image pixel is still completed with its NaN; new Clear Display button.
- **v2.2:** Realtime lock-in display in a background thread, interval following the time constant, real intervals in Live Process (see Shared capabilities).
- **v2.3:** main window layout (see Shared capabilities); the live image is at most 135 px high (v2.2: 150-163 px), so that Live Process gets 8 lines without lowering the six plots.
- **v2.4:** Lock-in LEDs, alignment and display (see Shared capabilities). The window opens at 1667 x 993. The image point box (metric "At point") now also takes typing during a scan; before, only its arrows worked.
- **v2.5:** notification e-mail (see Shared capabilities).
- **v2.6:** Queue Conf., Ref. Block, beam history, Scan Queue box, status bar strip, read-only save boxes, set-once settings on Inst. Config., dimmed inactive instruments and negative rotary steps (an image can run in either direction), with the review fixes and follow-ups (see Shared capabilities), as in MO v3.6. The Block/Pass button now shows the beam state (pressed = Pass; the beam LED is gone). An unticked X or Y stage with states left in its boxes no longer repeats every pixel. Manu. Cali. loads its file again (up to v2.5 it failed with an AttributeError). The folder chosen with "..." is where the data, ScanLog and Live Process files go (before, it was only shown).

- **Scan modes:** `THz_Scan`, `1D_THz`, `POL_2D`, `2D_THz` and `2D_IMG`.
- In the imaging setup, X/Y linear stages use the **Rotary1/Rotary2** control slots. Independent mode forms an XY grid with X slow and Y fast; coupled mode follows paired positions. `THz_Scan` records a THz waveform at each grid point, while `1D_THz` records a pump-delay trace.
- **Live image:** select Lock-in 1/2 X, Y or R, and display Peak-Peak, Max, Min, Mean or a chosen trace point. Changing these selectors redraws acquired pixels without another measurement.
- PM100D controls, pump-power Record, AutoBlock, temperature sequences and ScanLog are integrated. Automatic temperature peak search is currently disabled in this system.

### THz Emission — v3.0

THz emission measurements using a **PI N-565.360 / E-861** Stage1 and a Thorlabs Stage2.

- **Scan modes:** `THz_Scan`, `2D_THz` and `THz_pol`.
- Stage1 arrival is checked before Lock-in acquisition. For waveform scans, Stage1 is the innermost sweep, acquiring a complete trace at each Stage2 position.
- **Stage1 arrival (since v1.61, shared PI driver):** a move is complete when the E-861 reports on-target within 50 nm, or when the position has stayed within 50 nm of the target for 200 ms while the controller is still hunting at the nm level. This removes the occasional multi-second stalls seen with 1 µm steps; the 50 nm tolerance stays well below the 1 µm step.
- **v1.7:** Live Process console view below ScanLog (see Shared capabilities); **Clear Display** in the Scan-tab action row clears the four Lock-in X/Y traces, also during a scan; the Realtime lock-in display no longer prints every update, and its missing-lock-in warning appears once per switch-on.
- **v1.8:** Scan devices offers the Mercury iTC Ethernet address. Live Process output is also saved to a daily `LiveProcess_YYYY-MM-DD.txt`.
- **v1.9:** shorter scan points: Stage2 and the rotaries move only when their target changes (Stage1 still moves at every point), each Lock-in is read with one `SNAP? 1,2` (X and Y at the same instant, no 50 ms gap), and Stage1's position comes from its move instead of a second query. The Jog buttons are disabled during a scan, and both Lock-in Realtime displays are switched off when a scan starts (as in OPTP). Points not acquired (failed move or read, scan stopped early) are stored as NaN, as in OPTP, and a trace with missing points shows no FFT spectrum. Exit stops a running scan and closes the instruments only after the scan has really ended; controls come back only when the scan thread has ended. A Lock-in not used is stored as NaN, and a failed point no longer hides the end of its trace; Clear Display also clears the Realtime traces.
- **v2.0:** Realtime lock-in display in a background thread, interval following the time constant, real intervals in Live Process (see Shared capabilities).
- **v2.1 (Thorlabs Stage1 v1.1):** main window layout (see Shared capabilities).
- **v2.2 (Thorlabs Stage1 v1.3):** Lock-in LEDs, alignment and display (see Shared capabilities).
- **v2.3 (Thorlabs Stage1 v1.4):** notification e-mail (see Shared capabilities).
- **v2.4:** **Queue Conf.** (after Exp. Conf.) runs several saved recipes one after another, one data file each, without a person. Pick the files; they run in file-name order (set2 before set10), listed in one confirmation. Before the first scan starts, all are validated, their instruments must be connected, and they must agree on AutoBlock and the Pass channel; the travel and plan of each scan are checked when it starts, as for any Run. The next recipe is applied and started 1.1 s after a scan has ended normally; until then only Stop, Exit and the other controls usable during a scan can be used, and a dialog open then (for example the Stop question) holds the next scan back. The queue stops at the first scan that was stopped, failed, aborted (for example a failed Pass), could not start, or holds a NaN point (failed move or read), and the ScanLog names that scan (`Queue stopped at scan 5/16 (set05.json): ...`); that scan's Notify mail carries the line, and a stop between scans gets a mail of its own. To go on, queue the files from that scan on. AutoBlock works per scan as before (Pass before each data file, Block at its end). Queued scans after the first keep the save folder of the first one, also after midnight. The rotary step boxes take negative steps: -99.99 to 99.99 (before 0 to 99.99), still with 3 decimals; the three boxes are 4 px wider so that "-22.500" fits. Coupled rotary mode needs the same number of states on every active rotary, so a filter on Rotary1 (1 state) with a half-wave plate at several angles runs with Rot. couple unticked. Every Pass and Block of the flip mount during a scan, and every failed move, is a ScanLog line with the date (manual moves are not); a Block that fails at the end of a scan is logged, stops a queue, and the scan's result and Notify subject say "beam NOT blocked".
- **v2.5:** **Ref. Block** (Flip Mount row, after AutoBlock) is saved in each recipe. With AutoBlock on, such a scan blocks the beam where AutoBlock would pass it, checks that it arrived and is measured with the beam blocked (a background reference): `beam_blocked` = 1 in its data files (0 in normal scans with AutoBlock on; no `beam_blocked` without AutoBlock), a note in the ScanLog header, and an abort if the Block fails. So one queue can mix normal and reference scans. Ref. Block needs AutoBlock; a Run with Ref. Block on asks for confirmation first, because Ref. Block stays on after a queue or after loading a background recipe. Recipes with Ref. Block off are written without the field, so PIStage v2.4 and Thorlabs Stage1 v1.4 still load them; recipes saved before v2.5 load with it off. After the files are picked, an **order window** lists them, first in file-name order: drag a file or use Up / Down, and OK starts the queue in that order. The **Scan Queue** box below the ScanLog (Inst. Config. & Log) lists the queued scans: the running one green and bold, finished ones ✓, the one that stopped the queue ✗. The beam state LED is gone: the **Block/Pass** button is pressed (orange) while the beam passes and released when it is blocked or unknown; pressing it lets the beam pass. The minimum window width is 1607 px (1551 before); the window still opens at 1661 x 994.
- **v2.6:** a status bar strip (bottom right) shows during a scan the queue position (`Queue 3/16 set03.json`), each scanning axis's point out of its total (`Stage1 412/820 | Rot2 2/4`; several rotaries stepping together as one `Pol k/N`), the beam state (`Beam PASS`) and the scan time, updated with every point and every second; afterwards the beam state and `last scan m:ss`. Its text never widens the window. Save Name and the save path are read-only grey readouts, like the scan progress boxes: the program fills them, and the folder is chosen with "..."; they keep the height of the line edit beside them.
- **v2.7:** settings that are set once moved off the Scan tab: the flip mount Pass channel and Record's settle time and averages (now labelled) to Inst. Config. > PM config. The Flip Mount and Power Meter rows keep their switches; the Mercury iTC box is unchanged. The minimum window width drops from 1607 to 1509 px; at the opening size (1661 x 994) the left columns are 399 px wide (442 px before) and the plots wider. An instrument box whose 'active' box is unticked shows its title and labels in grey (Temperature Scan follows ScanT); everything stays usable and nothing moves. At start-up, before any 'active' box is ticked, all instrument boxes are grey.
- **v2.8 (Thorlabs Stage1 v1.6):** the review fixes and follow-ups of the queue features and the darker inactive grey (see Shared capabilities).
- **v2.9:** Queue Conf. no longer starts at once: the queue is listed in the Scan Queue box as waiting for Run, and **Run** starts it, after validating its files and checking the instruments of all its scans again. **Del. Queue** (Scan Queue box) deletes a waiting queue, or clears the list of an ended one; it is disabled during a scan and between queued scans (Stop ends a running queue), and Stop with a queue waiting only deletes it. **Soak after pass (s)** (Inst. Config. > PM config, default 0 s): with AutoBlock on, the scan waits this long after the beam pass before the data file and the first point, so the sample settles under the pump; it is written to the ScanLog (also in the header), ends at once on Stop, is skipped for a Ref. Block scan, and is saved in recipes only when not 0, so recipes with 0 s still load in v2.8 (v2.8 refuses one with a soak). Recipes also carry the **lock-in settings** (sensitivity, time constant, phase) of each connected lock-in, in a `lockin_settings` block outside the parameters (v2.8 ignores it). Imp. Conf. and each queued scan send them, after the other parameters, to the lock-ins the recipe marks active, read them back (also after a failed command) and stop on a difference (the phase to 0.01°); a disconnected lock-in is reported, and the Wait boxes keep the recipe's values. The **Phase** boxes have arrows (±1°, applied and read back at once, as OPTP v5.0); the Auto Zero / Realtime buttons are a little narrower (72 / 62 px), so the left half is not wider than in v2.8. The PM config and Notify tabs sit in a **Settings** group box.
- **v3.0:** beam-safety fixes for unattended queues. A queue whose first scan cannot start blocks the beam with the AutoBlock and Pass channel of its files (the window takes that Pass channel, and the warning says so), not with the window's settings. The window's X goes through Exit: the Exit question, then the queue stops, the scan stops and blocks the beam and the instruments close (a second X while Exit waits is ignored). The scan plan and the travel are checked before the beam pass and the soak, so a rejected plan no longer lets the beam through or soaks the sample, and leaves no data file; its error is reported after the end Block, so the ScanLog and the mail say when that Block failed. Stop or Exit confirmed while the flip mount opens ends the scan before the data file and any stage move. A queue that stops before any scan of the session still writes its stop line to the day's ScanLog file. One timer starts the next queued scan, so a stopped queue's timer cannot start a later queue's next scan early.
- **Thorlabs Stage1 v1.2:** Lock-in 1/2 connection LEDs (on when the lock-in is connected, as for the other instruments); the 'active' boxes sit on the line of the Sensitivity boxes, the LEDs below them; the Lock-in boxes and Live Process take their height limits from their contents, so the Scan tab also fits with PySide6 6.11; Live Process shows text on all 8 lines (before, its bottom line stayed empty after every print).
- **Thorlabs Stage1 v1.3:** F. Min / F. Max (display range of the spectrum) stay usable during a scan; Rot3's Step NO., Curr.NO and Curr. Pos. on one line (Rot3 has no repeat scan) and its three buttons higher with a larger font; the "..." button of the save path square, on the line of the path box and as high; the Mercury iTC box narrower (temperature display and heater bar at most 120 px), so that it and the Temperature Scan box line up with the two plot columns below them; with the Windows 11 style, the buttons have a darker grey outline; Rot3's Step NO. line and its buttons as wide as the Cali. file box, Run / Stop / Exit level with Close Instr., and the jog arrows of the five stages narrower, each jog row as wide as its Move to row.
- **Thorlabs Stage1 v1.4:** notification e-mail (see Shared capabilities).
- **Thorlabs Stage1 v1.5:** the changes of v2.4 - v2.7 with the review fixes (see Shared capabilities).
- **Thorlabs Stage1 variant (`THz_emission_system_ThorlabsStage_v1.6`; v1.0 corresponds to v2.0, v1.1 to v2.1, v1.2 is v1.1 with the Lock-in LEDs, v1.3 is v1.2 with the changes above, v1.4 is v1.3 with the notification e-mail, v1.5 corresponds to v2.7 with the review fixes, v1.6 to v2.8):** THz Emission with Stage1 on the Thorlabs Kinesis stage and controller that OPTP uses (default controller SN 73854033, channel 1; Lock-in 1 at GPIB0::3::INSTR). Stage1's position is read back after each move, the Stage1 boxes cover that stage (0-220 mm; the controller's travel still limits a scan), Scan devices lists Kinesis serials for Stage1, and the connection settings are kept apart from v2.0. The PI-specific Stage1 arrival rule above does not apply to it.
- Polarization scans, independent/coupled rotary motion, temperature stabilization and sample-soak waits.
- PM100D display and configuration, Zero, pump-power Record, AutoBlock and daily ScanLog.

## Environment and startup

The instrument integrations target **64-bit Windows**. The lab environment documented in the development logs is the `opto_test` Conda environment with Python 3.13.13.

| Component | Dependency |
| --- | --- |
| GUI and plots | `PySide6`, `pyqtgraph` |
| Numerical processing and files | `numpy`, `scipy`, `h5py` |
| VISA instruments | `pyvisa` and a working VISA runtime, such as NI-VISA |
| Thorlabs motion controllers | `pythonnet` and Thorlabs Kinesis; drivers currently expect `C:\Program Files\Thorlabs\Kinesis` |
| PI Stage1 in THz Emission | `pipython` and the PI GCS driver/DLL (not needed by the Thorlabs Stage1 variant) |
| Auxiliary polarization fitting tool | `pandas`, in addition to the common numerical/GUI packages |

Python packages for the four applications can be installed in the selected environment with:

```powershell
python -m pip install PySide6 pyqtgraph numpy scipy h5py pyvisa pythonnet pipython
```

Vendor runtimes and USB/GPIB drivers are separate installations. The PM100D driver in this repository uses VISA/SCPI; the meter must be available through its VISA driver. Keep the system folders, `inst_libs/` and `func_cores/` together when deploying the applications.

From the repository root, run the command for the desired system:

**OPTP**

```powershell
python OPTP_System/OPTP_system_iTC_v5.0.py
```

**MO**

```powershell
python MO_System/MO_system_iTC_v3.6.py
```

**OPTP Imaging** — run from its own folder because this entry point loads its UI relative to the working directory.

```powershell
Push-Location OPTP_image_System
python OPTP_iTC_image_v2.6.py
Pop-Location
```

**THz Emission**

```powershell
python THz_emission_system/THz_emission_system_PIStage_v3.0.py
python THz_emission_system/THz_emission_system_ThorlabsStage_v1.6.py   # Stage1 on a Thorlabs Kinesis stage
```

Before a measurement, set the addresses/channels for the actual setup in **Inst. Config.**, select the required instruments, connect them, and configure the scan mode, positions, repeats and save directory. For the Mercury iTC over Ethernet, the PC's instrument port must be on the iTC's subnet (lab PC: `Ethernet 2` at 192.168.50.10/24, iTC at 192.168.50.100, port 7020); press **Scan devices** and pick `TCPIP0::192.168.50.100::7020::SOCKET` in the MercuryiTC list. Conn. Instr. saves the choice for the next start. OPTP peak tracking requires a valid **TDS Ppos** and active, connected Stage1 and Lock-in 1, even with ScanT off. For repeat tracking, use **`1D_THz`** and the conditions listed above.

## Measurement files

The four measurement applications save **`.h5` HDF5 files**, readable with Python `h5py` or MATLAB `h5read`/`h5info`. Lock-in datasets are `lockin1_X`, `lockin1_Y`, `lockin2_X` and `lockin2_Y`, accompanied by scan positions, step arrays and repetition settings. Successfully recorded pump power is stored in `pump_power_*` datasets; power values use watts in the file.

| System | Default data root |
| --- | --- |
| OPTP | `OPTP_Data/` |
| MO | `TPOP_Data/` |
| OPTP Imaging | `TPOP_Data/` |
| THz Emission | `THz_emission_Data/` |

The save directory can be selected in the GUI. ScanLog is appended in the selected data folder.

For OPTP `1D_THz` scans with repeat or angle-change peak tracking, **`repeat_scan_positions_mm`** stores each sweep's commanded Stage1 position, Stage2 start and TDS peak, including the first sweep at each angle. Use this dataset when reconstructing absolute coordinates of later angles/repeats: the original `iPos1`/`iPos2` scalars describe the first sweep. Dataset attributes document the axes and columns.

## Auxiliary tools and shared code

- [Polarization calibration v1.3](Polarization_cali/Polarization_cali_v1.3.py): automated angle/power calibration and `.mat`, `.csv`, `.h5` export. Each reading waits after the move, runs a stability check, then averages a set number of new power readings. Details in [Polarization_cali_dev_log.md](Polarization_cali/Polarization_cali_dev_log.md).
- [Polarization fitting](Polarization_cali/Polarization_fit_v1.0.py): curve fitting, raw-data interpolation, angle/power prediction and dense calibration-table export.
- [inst_libs/](inst_libs/): shared SR830, Mercury iTC, Thorlabs, Newport, PI and New Focus Picomotor (`NewFocus_stage.py`: 8752 controller over Telnet or RS-232; no GUI uses it yet) drivers, device discovery and custom widgets.
- [inst_docs/](inst_docs/): notes on the lab instruments, one file each, with an index: manual facts, front panels, links to a PC and open points. So far: the Gentec-EO TUNER power meter (no driver) and the New Focus Picomotor 8752 / 8753 / 8754. Vendor manuals (PDF) stay in the local, git-ignored `manuals/`.
- [func_cores/](func_cores/): scan planning, FFT/data calculations, calibration parsing and reusable HDF5 storage helpers; `sys_com_core.py` holds the channels for notifications (Windows): e-mail sender accounts (`python func_cores/sys_com_core.py --setup-mail` sets up an account, `--list` lists them), Telegram messages through the user's own bot (`--setup-telegram`; `--telegram-chats BOT` shows the chat ids) and Telegram calls through the free third-party service CallMeBot (`--setup-call`; kept but not used: in a test it accepted the call and none came); `--list-telegram` lists the bots and call users. The GUIs use e-mail only so far. Applications retain their own hardware sequencing.
- [OPTP_System/tests/](OPTP_System/tests/): simulated-instrument regression checks for scan behavior and UI controls.
- [UI/](UI/): additional UI resources. Local lab copies may also contain `ui_users/` resources and instrument documentation in `manuals/`.

## Development and verification

Edit the matching `.ui` in Qt Designer and keep it alongside its Python entry point. Current system details are recorded in the corresponding development logs:

| System | Development log |
| --- | --- |
| OPTP | [OPTP_dev_log.md](OPTP_System/OPTP_dev_log.md) |
| MO | [MO_dev_log.md](MO_System/MO_dev_log.md) |
| OPTP Imaging | [OPTP_image_dev_log.md](OPTP_image_System/OPTP_image_dev_log.md) |
| THz Emission | [THz_emission_dev_log.md](THz_emission_system/THz_emission_dev_log.md) |

The following checks use simulated instruments or instrument-free UI rendering and temporary files:

```powershell
python OPTP_System/tests/test_lockin_controls.py
python OPTP_System/tests/test_scan_config.py --native-preview
python OPTP_System/tests/test_scan_config.py mo --native-preview
python OPTP_System/tests/test_scan_config.py img --native-preview
python OPTP_System/tests/test_scan_config.py thz --native-preview
python OPTP_System/tests/test_scan_failures.py 4.4
python OPTP_System/tests/test_drift_comp.py 3.9
python OPTP_System/tests/test_v39_refactor.py
python OPTP_System/tests/test_rotary_coupling.py optp
python OPTP_System/tests/test_rotary_coupling.py mo
python OPTP_System/tests/test_rotary_coupling.py img
python OPTP_System/tests/test_rotary_coupling.py thz
python OPTP_System/tests/test_ui_screenshot.py optp --native-preview
python OPTP_System/tests/test_ui_screenshot.py mo --native-preview
python OPTP_System/tests/test_ui_screenshot.py img --native-preview
python OPTP_System/tests/test_ui_screenshot.py thz --native-preview
```

The Lock-in control checks also accept `mo`, `img` or `thz` to select the corresponding system, for example `python OPTP_System/tests/test_lockin_controls.py mo`. Add `--native-preview` to check the Windows layout.

The v3.9 refactor check compares UI update order, zero/missing/None handling, unit conversion, exceptions, UI defaults and acquisition structure against the preserved v3.8 source without operating instruments.

They cover Lock-in connection readback and Auto Zero/Phase, JSON scan recipes, scan failure cleanup, peak tracking with and without temperature scanning, beam timing, repeat peak search, selected-axis coupling and PNG capture/naming/replacement. The Lock-in, configuration, rotary and screenshot checks run against the versions named in each script (OPTP v3.9, MO v2.7, OPTP Imaging v1.8, THz Emission v1.6), not the current versions; `test_scan_failures.py` takes the OPTP version as an argument. Instrument libraries still require the environment described above.

Checks for the current versions:

```powershell
python OPTP_System/tests/test_v42_live_process.py
python OPTP_System/tests/test_v43_live_process_file.py
python OPTP_System/tests/test_v43_live_process_file.py OPTP_System/OPTP_system_iTC_v4.5.py
python OPTP_System/tests/test_v43_live_process_file.py THz_emission_system/THz_emission_system_PIStage_v2.0.py
python OPTP_System/tests/test_v43_live_process_file.py MO_System/MO_system_iTC_v3.1.py
python OPTP_System/tests/test_v43_live_process_file.py OPTP_image_System/OPTP_iTC_image_v2.2.py
python OPTP_System/tests/test_v43_itc_ethernet.py
python OPTP_System/tests/test_v43_itc_ethernet.py MO_System/MO_system_iTC_v2.8.py
python OPTP_System/tests/test_v43_itc_ethernet.py OPTP_image_System/OPTP_iTC_image_v1.9.py
python OPTP_System/tests/test_v43_itc_ethernet.py THz_emission_system/THz_emission_system_iTC_v1.8.py
python OPTP_System/tests/test_realtime_reader.py thz
python OPTP_System/tests/test_realtime_reader.py optp
python OPTP_System/tests/test_realtime_reader.py mo
python OPTP_System/tests/test_realtime_reader.py img
python OPTP_System/tests/test_thz_v19_point_io.py THz_emission_system/THz_emission_system_PIStage_v2.0.py
python OPTP_System/tests/test_thz_v19_point_io.py THz_emission_system/THz_emission_system_ThorlabsStage_v1.0.py
python OPTP_System/tests/test_thz_thorlabs_stage1.py
python OPTP_System/tests/test_v19_port_point_io.py optp OPTP_System/OPTP_system_iTC_v4.5.py
python OPTP_System/tests/test_v19_port_point_io.py mo MO_System/MO_system_iTC_v3.1.py
python OPTP_System/tests/test_v19_port_point_io.py img OPTP_image_System/OPTP_iTC_image_v2.2.py
python OPTP_System/tests/test_scan_failures.py 4.5
python OPTP_System/tests/test_drift_comp.py 4.5
python OPTP_System/tests/test_rotary_coupling.py optp OPTP_System/OPTP_system_iTC_v4.5.py
python OPTP_System/tests/test_rotary_coupling.py mo MO_System/MO_system_iTC_v3.1.py
python OPTP_System/tests/test_rotary_coupling.py img OPTP_image_System/OPTP_iTC_image_v2.2.py
python OPTP_System/tests/test_rotary_coupling.py thz THz_emission_system/THz_emission_system_PIStage_v2.0.py
python OPTP_System/tests/test_thz_main_live_process.py
python OPTP_System/tests/test_thz_main_live_process.py THz_emission_system/THz_emission_system_PIStage_v2.2.py
python OPTP_System/tests/test_thz_lockin_leds.py
python OPTP_System/tests/test_thz_v13_layout.py
python OPTP_System/tests/test_thz_notify.py
python OPTP_System/tests/test_thz_notify.py THz_emission_system/THz_emission_system_PIStage_v2.7.py
python OPTP_System/tests/test_thz_notify.py OPTP_System/OPTP_system_iTC_v4.8.py
python OPTP_System/tests/test_thz_notify.py MO_System/MO_system_iTC_v3.4.py
python OPTP_System/tests/test_thz_notify.py OPTP_image_System/OPTP_iTC_image_v2.5.py
python OPTP_System/tests/test_thz_queue.py
python OPTP_System/tests/test_thz_queue.py THz_emission_system/THz_emission_system_PIStage_v3.0.py
python OPTP_System/tests/test_thz_v29.py
python OPTP_System/tests/test_thz_v30.py
python OPTP_System/tests/test_thz_thorlabs_queue.py
python OPTP_System/tests/test_optp_queue.py
python OPTP_System/tests/test_mo_queue.py
python OPTP_System/tests/test_img_queue.py
python func_cores/sys_com_core.py --selftest
```

OPTP v4.6, MO v3.2, OPTP Imaging v2.3, THz Emission v2.1 and Thorlabs Stage1 v1.1 differ from the versions in these commands only in the main window layout (.ui) and the version strings; no widget name changed. OPTP v4.7, MO v3.3, OPTP Imaging v2.4 and THz Emission v2.2 add the UI and display changes of Thorlabs Stage1 v1.2 / v1.3. OPTP v4.8, MO v3.4, OPTP Imaging v2.5 and THz Emission v2.3 add the Notify tab of Thorlabs Stage1 v1.4. THz Emission v2.4 adds Queue Conf. and negative rotary steps, and v2.5 Ref. Block, the queue order window, the Scan Queue box and the reversed Block/Pass button, and v2.6 the status bar strip and read-only save boxes, and v2.7 the set-once settings on Inst. Config. and the dimmed inactive instruments. OPTP v4.9, MO v3.5 and Thorlabs Stage1 v1.5 add those features with the review fixes, THz Emission v2.8, Thorlabs Stage1 v1.6, OPTP v5.0 and MO v3.6 add the review follow-ups, and OPTP Imaging v2.6 adds all of it. THz Emission v2.9 adds the queue that waits for Run, Del. Queue, the soak after pass, the lock-in settings in recipes, the phase arrows and the Settings box, and v3.0 the beam-safety fixes for unattended queues. The tests in these commands pass on them as on their previous versions (results in the development logs). `test_thz_main_live_process.py` checks that layout in THz Emission Thorlabs Stage1 v1.3 (default), v1.2, v1.1 or PIStage v2.1 / v2.2 (path given): Live Process below the six plots, its 8 lines, the newest printed lines down to its bottom line without an empty line, chart heights, the realtime charts reaching 126 px and the even gaps, level bottom edges, and the read-only readouts (Thorlabs Stage1 v1.1 and PIStage v2.1 leave the bottom line of Live Process empty, and with PySide6 6.11, the opto_test environment, also fail three layout checks; see the THz Emission dev log). `test_thz_lockin_leds.py` checks the Lock-in 1/2 connection LEDs of Thorlabs Stage1 v1.2 (default, or the path given; it also runs on THz Emission v2.2, OPTP v4.7, MO v3.3 and OPTP Imaging v2.4, the last from its folder): the 'active' box on the line of the Sensitivity box with the LED below it, both Lock-in boxes laid out alike, the tooltips, and the LEDs at start, on connect, after a failed connect, on Close Instr. and on exit (stand-in SR830, no hardware). `test_thz_v13_layout.py` checks Thorlabs Stage1 v1.3 (default, or the path given; it also runs on THz Emission v2.2 and MO v3.3; OPTP rejects its scan plan and OPTP Imaging lacks two of its widgets): F. Min / F. Max usable during a running scan (typed value sets the spectrum range) while the other inputs are disabled; the square "..." button on the line of the save path box; Rot3's one-line Step NO. row and its higher buttons, both as wide as the Cali. file box; Run / Stop / Exit level with Close Instr.; the 30 px jog arrows and the jog rows as wide as the Move to rows; the Mercury iTC and Temperature Scan boxes on the two plot columns below them, and the temperature display showing "500.000 K" in full; with the Windows 11 style, the darker button outlines and the unchanged orange pressed look. `test_thz_notify.py` checks the Notify tab of Thorlabs Stage1 v1.4 (default, or the path given; it also runs on THz Emission v2.3 to v2.8, Thorlabs Stage1 v1.5 / v1.6, OPTP v4.8 to v5.0, MO v3.4 to v3.6 and OPTP Imaging v2.5) with fake mail functions (no network, no real account): its layout, the sender list, the LED (login check, failed login, invalid recipient, a stale check ignored), the kept settings, Update, Config. Mail, and the mail at the end of a scan (that scan's ScanLog block, the result in the subject, the ScanLog note; nothing while unticked). `test_thz_queue.py` checks Queue Conf. and the negative rotary steps of THz Emission v2.4 to v2.8 (default v2.8, or the path given) with the real scan worker and fake stages, lock-in and flip mount: the step boxes (-99.99 to 99.99 with 3 decimals, every value shown in full), the file order and the confirmation, each recipe's positions in its own data file and at the stages, AutoBlock per scan, one save folder across a date change, two short scans with the same extra info keeping two files, the controls between two queued scans, a dialog holding the next scan back, Stop between two scans, a second queue refused, the ScanLog lines (also every Pass and Block with the date, none for a manual move), and the queue stopping with the beam blocked on a NaN point (failed move or read), Stop, a scan error, an exception in the scan, a failed Pass, a scan that cannot start (with its mail), a Block that fails at the end of a scan, and Exit; an invalid file, files that differ in AutoBlock or the Pass channel, a file whose instruments are not connected and Cancel in the order window start nothing. For v2.5 it also checks Ref. Block in a queue (every read with the beam blocked, `beam_blocked` in the files, an abort when the Block fails, AutoBlock required, old recipes still loading, the field left out when off), the Run confirmation and refusal for Ref. Block, the order window (Up, OK, Cancel on the real dialog), the Scan Queue box marks, the reversed Block/Pass button (also after a failed move and read) and the Flip Mount row's text fit; for v2.6 the status bar strip (queue position, points out of their totals, `Pol k/N` for several rotaries, beam state, time, "last scan", never widening the window) and the read-only save boxes with the square "..." button; for v2.7 the moved settings (their tabs, still recipe fields, disabled during a scan, the lower minimum width) and the dimming (at start-up, on ticking, after Imp. Conf., label colour, nothing moving); for v2.8 the review fixes (the beam state unknown after a failed move and after a failed end Block, a data file name that exists getting `_2` with the old file kept, the polarization total with an unticked rotary, the tooltip) and the follow-ups (a Block that fails before a temperature change or for Record aborting the scan, an unticked rotary adding no points, the reading boxes during a scan). v2.7 fails only the v2.8 checks, v2.6 also the v2.7 checks, v2.5 also the v2.6 checks, v2.4 also the v2.5 checks; v2.3 fails it (no negative steps, no Queue Conf.). From v2.9 a queue waits for Run: the test presses Run after Queue Conf. when the program has that state, and its fake lock-in answers the SR830 settings commands that v2.9 sends. `test_thz_v29.py` checks THz Emission v2.9 (default, or the path given) with the real scan worker and fake instruments: the widgets (Del. Queue, Soak after pass, the Settings box, the phase arrows) and that the left half is not wider than in v2.8 with the readings, the phase and the Auto Zero / Realtime texts shown in full at the opening and the minimum width; the queue waiting for Run, refused twice, deleted, started by Run and run to its end, Del. Queue disabled during a queued scan and Stop deleting a waiting queue; the soak (its order before the data file and the first read, 0 s, no soak for Ref. Block, Stop during it, the ScanLog header, the 5 s steps); recipes (the soak left out at 0 s, a recipe as v2.8 saves it loading with 0 s, PIStage v2.8's own validator accepting a v2.9 recipe); the lock-in settings (export, import with readback, an inactive or disconnected lock-in, an invalid block, a readback that differs, each queued file's settings at its scan); the phase arrows (a step sends and reads back at once; typing waits for Enter); and the review fixes (Run validating the waiting files and checking their instruments again, a stopped queue's timer not starting a new queue, the beam blocked before the warning when the lock-in settings fail at the first queued scan, a failed lock-in command still read back, the phase compared to 0.01°). v2.8 fails it. `test_thz_v30.py` checks the beam-safety fixes of THz Emission v3.0 (default, or the path given) with the real scan worker and fake instruments: a queue whose first scan cannot start blocking with its files' AutoBlock and Pass channel (the window then on that channel), the window's X asking the Exit question once and exiting like Exit in a real event loop (also an X while Exit waits), a plan outside the travel rejected before the Pass and the soak without a data file, its error after a failed end Block, Stop while the mount opens, the stop line of a queue that never ran in the day's ScanLog (also after a folder change), Stop and Exit during the Pass also with a slow ScanLog write, and the queue timer (a stopped queue's timer, Run's pending start after Del. Queue or a failed second Run). v2.9 passes only its static checks. For v3.0, `test_thz_queue.py` expects no data file for a rejected plan, `test_thz_v19_point_io.py` waits for the end Block instead of the error, and `test_thz_notify.py` replaces its window without the Exit question; they give the same results on earlier versions. `test_thz_thorlabs_queue.py`, `test_optp_queue.py` and `test_mo_queue.py` do the same for Thorlabs Stage1 v1.6, OPTP v5.0 and MO v3.6 (default, or the path given) with each system's own fakes and adaptations (Thorlabs: a Kinesis Stage1 and its targets per recipe; OPTP: drift comp., the plan check, Ref. Block at its Pass points without drift comp. or beam settle, Record's Block right after the stabilization; MO: Ref. Block at both Pass points, the PM500 Stage2, the strip's point numbers of segmented scans, Stop during the Stage2 peak search and no search under Ref. Block, the folder chosen with "..."). `test_img_queue.py` does the same for OPTP Imaging v2.6 (default, or the path given; it changes to `OPTP_image_System` itself): 2D_IMG queues, unticked image axes, image pixel values with negative steps and changing grids, a real v2.5 recipe both ways, Manu. Cali. with a real file, no peak search, and the folder chosen with "...". `python func_cores/sys_com_core.py --selftest` checks the account files (private, decrypting, one per address), login and sending with a fake mail server, and that the mail-send skill's account format is read; and, with a local fake Telegram / CallMeBot server, the bot files, the bot check, the chat list, messages (long texts split at line ends, refused chats reported), calls (the phone number's + and a username's @ sent as written, the 256-character cut, an ERROR or `not authorized` reply as a failure, the reply's own authorization link), the call users and the setup commands and messages of the three channels. `test_newfocus_stage.py` checks `inst_libs/NewFocus_stage.py` against a fake New Focus 8752 on 127.0.0.1 (no instrument): queries, moves (REL then GO, waiting on the status byte, STO on a timeout), error answers, split and late replies, two threads, close and reopen, and the RS-232 code path. `test_v42_live_process.py` checks the always-on Live Process box of OPTP v4.2. `test_v43_live_process_file.py` checks the daily `LiveProcess_YYYY-MM-DD.txt` of OPTP v4.3 and later, THz Emission v1.8 and later, MO v2.9 and later or OPTP Imaging v2.0 and later (the path of the version to test; startup text, threads, a failed scan, folder and date changes, an unwritable folder, closing on quit). `test_realtime_reader.py thz|optp|mo|img` checks the Realtime reader of THz Emission v2.0, OPTP v4.5, MO v3.1 and OPTP Imaging v2.2 (interval following the Wait box, reads outside the GUI thread, timing with a busy GUI thread, the interval log, failing and missing lock-ins, switch-off, GUI commands and Close Instr. during back-to-back reads, exit and window close, and the SR830 driver lock); it also runs on the earlier versions, where those checks fail. `test_v19_port_point_io.py optp|mo|img` does the same for OPTP v4.4, MO v3.0 and OPTP Imaging v2.1 (default) or the path given, with each system's failure policy. `test_rotary_coupling.py` takes an optional path of the version to test. `test_thz_v19_point_io.py` runs THz Emission scans (default PIStage v2.0, or the path given) with fake instruments that count every driver call: Stage2/rotary moves only at target changes, one `SNAP? 1,2` per Lock-in and point, Stage1 position from its move, Jog and Realtime off during a scan, controls back once per scan, Exit waiting for the scan, NaN for points not acquired and the FFT display of incomplete traces. `test_v43_itc_ethernet.py` checks the Ethernet address in Scan devices with local stand-in ports; when the Mercury iTC answers at 192.168.50.100, it also connects to it (reads only) through Scan devices, Conn. Instr., the realtime display and Close Instr. Hardware verification status and pending work are tracked in [OPTP_handoff.md](OPTP_System/OPTP_handoff.md).
