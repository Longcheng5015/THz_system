# MO System Development Change Log

This document records the overall development and debugging history for the MO_System project, including version updates, bug fixes, and major functional changes.

## Version history

### v1.8
- Date: 2026-08-08
- Main change: Initialized v1.8 version copies (`MO_system_iTC_v1.8.py` and `MO_system_iTC_v18.ui`) from previous v1.7.
- Details:
  - Duplicated the main executable script and Qt UI layout file to establish the v1.8 baseline.
  - Linked `MO_system_iTC_v1.8.py` to load `MO_system_iTC_v18.ui`.
  - Removed the redundant `get_TDS_peak_pos` logic for `1D_THz` mode. Since the MO system (THz pump, Optical probe) uses Stage2 (PM500) to map out the entire THz waveform over the delay time, the fixed-point peak tracking logic inherited from OPTP is unnecessary and would only waste testing time.
  *(Note: This logic deletion was manually reverted by the user shortly after, in order to preserve the function for potential future OPTP integration testing. The v1.8 file was reverted to its pre-deletion state.)*

### v1.9
- Date: 2026-08-08
- Main change: Patched multiple stability and hardware control bugs inherited from OPTP v1.3-v1.7.
- Details:
  - Fixed MercuryiTC connection exception catching (v1.3 bug): Now safely handles generalized exceptions during connection, calls `.close()`, and properly resets tracking variables (`self.mercuryiTC`, `uid_HTR`, `uid_TEMP`) so subsequent connections don't hang.
  - Fixed QThread lifecycle leak in `iTC_goto_targetT()` (v1.4 bug): Prevents blind overwriting of the temperature stabilization thread by gracefully `.quit()` and `.wait()`ing on any active instance before creating a new one.
  - Resolved instrument shutdown race condition (v1.6 bug): `closeInstruments()` now actively checks for and waits on the temperature stabilization thread to finish before closing the MercuryiTC port, preventing background polling crashes.
  - Patched Stage1 BBD202 (LinearStage) dead-lock vulnerability (v1.7 bug): Changed `connectInstruments()` to use a temporary stage variable during initial homing. If an exception occurs, the temporary handle is safely closed, preventing the COM port from becoming permanently locked.

### v2.0
- Date: 2026-08-08
- Main change: Upgraded polarization calibration file parser to support `.csv` format.
- Details:
  - Rewrote `import_calibration_file()` to safely read standard comma-separated `.csv` files natively using Python's `csv` module.
  - Implemented dynamic handling for empty trailing columns (e.g., missing Stage3_deg) by replacing them with `0.0` to prevent `ValueError` parsing crashes.
  - Preserved fallback logic to read legacy whitespace-separated `.txt` calibration files for backwards compatibility.

### v2.1
- Date: 2026-08-10
- Main change: Initialized v2.1 version copies (`MO_system_iTC_v2.1.py` and `MO_system_iTC_v2.1.ui`) from v2.0, and ported the `ext_info` filename suffix and the `WaitSamStable` sample-soak wait across from OPTP v2.4/v2.5.
- Details:
  - Duplicated main executable script and Qt UI layout file for v2.1 development.
  - Linked `MO_system_iTC_v2.1.py` to load `MO_system_iTC_v2.1.ui`.
  - **UI: added `ext_info` (`QLineEdit`)** beside the existing "Save Directory" label, matching the OPTP layout. The label was wrapped in a new `QHBoxLayout` so the label and the input sit side by side, with `dataSavePath` still below.
  - **UI: added `WaitSamStable` (`QSpinBox`, unit minutes, default 10, max 999)** above the `Clear T` button. `Clear_T` was wrapped in a new `QVBoxLayout` for this, again mirroring the OPTP arrangement.
  - **Code: `ext_info` wired into the data file name.** New `get_ext_info()` reads the box, strips whitespace, replaces the Windows-illegal characters `\ / : * ? " < > |` with underscores and trims trailing spaces/dots, logging any substitution. `setup_dataFile_Name()` appends it as `..._{ext_info}`. Sanitizing is required rather than cosmetic: an entry such as `50%/2` would otherwise make `h5py.File()` fail and abort the scan. `import re` was added.
  - **Code: placeholder hint.** `setPlaceholderText("Please input extra info.")` is set during UI initialisation. `text()` does not return placeholder content, so an untouched box yields no suffix.
  - **Code: `wait_sample_stable()`** holds after the iTC reports the sensor stable and before the scan starts, since the sample lags the sensor and scanning too early leaves residual thermal drift. Duration comes from `WaitSamStable`; it counts down in 5 s steps and checks the stop flag on every tick, so Stop is honoured within 5 s instead of blocking for the full soak. Returns False on stop and the temperature loop breaks. A value of 0 min short-circuits immediately.
    - Written against MO's own stop convention (`self.stop_flag or thread.stop_flag`) rather than OPTP's `_check_scan_stop()` helper, which does not exist in this file.
  - **Not ported: peak tracking.** The OPTP coarse-to-fine peak search was deliberately left out - the MO system maps the whole THz waveform with Stage2, so fixed-point peak tracking is unnecessary here. The pre-existing MO `get_TDS_peak_pos` call was left untouched.
- Verification: `python -m py_compile` passes. The modified `.ui` was loaded through `QUiLoader` (offscreen) to confirm it renders and that `ext_info` / `WaitSamStable` resolve with the expected types and default value 10. `get_ext_info()` and `wait_sample_stable()` were extracted from the source and executed directly: sanitization removed every illegal character across six inputs, and the soak wait was checked for a normal countdown (correct duration and 5 s tick spacing), a mid-wait stop (early exit, returned False), and a 0 min setting (immediate return). Not yet exercised against real hardware.

### v2.1 (stability fixes back-ported from OPTP)
- Date: 2026-08-10
- Main change: Back-ported the outstanding stability and usability fixes from OPTP v1.9 / v1.91 / v2.3 / v2.4 that had not yet reached this system. Peak-tracking work was deliberately excluded, and the `TPOP_Data` directory name was left unchanged (TPOP is the correct name for this setup).
- Details:
  - **Removed `QApplication.processEvents()` from the high-frequency scan slots** (`update_curr_repeat`, `update_curr_pos`, `update_curr_step`, `update_curr_stepNOs`, `update_lockin_charts`, `update_pol_chart` x2, `update_TDS_FDS_chart`). Those slots already run on the GUI thread via queued connections, so `processEvents()` re-entered the event loop and dispatched the next queued scan signal from inside the current slot. When the scan loop emits faster than the GUI drains - most easily with instruments missing, where there is no hardware latency - the nesting grew without bound until the stack overflowed and the process was killed with no Python traceback. Kept the calls in `connectInstruments()`, `closeInstruments()`, `iTC_goto_targetT()` (button path), `update_temp_hightlight()`, `on_temp_done()` and `set_ControlsEnabledDuringScan()`: those are main-thread user actions or fire only once per temperature point, so they cannot produce unbounded nesting.
  - **Fixed the "Goto T" UI freeze.** `iTC_goto_targetT()` called `self.itc_stab_thread.quit()` followed by an unbounded `wait()`. `quit()` only exits a Qt event loop, and `iTCstabilizeThread.run()` is a plain `while not stop_flag` + `time.sleep()` poll loop with no event loop, so `quit()` did nothing and `wait()` blocked the GUI thread until the old thread happened to stabilize on its own. Now sets the stale thread's own `stop_flag` (not `self.stop_flag`, which would also abort a running scan) and waits with a 2 s timeout. The same dead `quit()` + unbounded `wait()` pair in `closeInstruments()` was replaced with `request_stop()` plus a 10 s bounded wait - that one had been able to hang application shutdown. The 10 s budget is deliberately longer than the 2 s used elsewhere because the worker can take up to one full poll interval to notice the flag.
  - **Hardened the `itc_stab_thread` lifecycle.** It is now initialised to `None` in `__init__` (previously the attribute did not exist until the first `iTC_goto_targetT()` call, hence the scattered `hasattr()` guards, all now replaced with `is not None` checks). `iTC_goto_targetT()` returns a bool indicating whether a thread was really started, and the temperature loop only builds the `QEventLoop` and waits when that is true. Previously, with `ScanT` ticked but the iTC disconnected, the caller still touched `self.itc_stab_thread`, raising `AttributeError` on the first run or blocking the scan thread forever on a stale thread whose `finished` signal had already fired.
  - **Converted `MercuryiTC_Updater` from a `QTimer` helper class into a `QThread`.** It previously ran the blocking VISA reads directly on the GUI thread on every timer tick, stalling the UI while real-time temperature display was enabled. Polling now happens in `run()`, and readings reach the UI through a `display_updated` signal handled by an `@Slot(dict) update_ui_display()`. The old `iTC_timer` / `update_disp_oneshot()` members were removed with no orphaned references left. `closeInstruments()` now also stops and waits for this thread before closing the MercuryiTC handle, so it cannot keep polling a closed instrument.
  - **Added a pre-scan instrument check.** New `check_instruments_ready()` returns the display names of devices ticked "active" but not connected (and flags the case where nothing is active at all). `runScan()` refuses to start, prints the list and shows a `QMessageBox` warning, instead of running the whole loop against `None` devices and writing a file full of zeros.
  - **Guarded the single-point FFT crash.** `update_TDS_FDS_chart()` only checked for *empty* data, so a one-point trace passed the guard, plotted, then crashed in `thz_fft_calc()` with `ValueError: zero-size array to reduction operation minimum` (`np.diff` of a 1-element array is empty). Added a `len(x) < 2` guard: the TDS curve is still drawn, the FDS/FFT update is skipped, and a warning naming the likely step-size/step-NO misconfiguration is printed.
  - **Wait-time multipliers now accept decimals.** `wait1multip` and `wait2multip` were changed from `QSpinBox` to `QDoubleSpinBox` (2 decimals, range 0.1-10.0, step 0.1, default 2.0), and `apply_lockin_parameter()` now does `int(round(timeConst_ms * multiplier))` so the float result is rounded rather than truncated.
  - **Deliberately not changed:** the `TPOP_Data` save directory (correct for this system, per user), and all peak-tracking work from OPTP. The single `processEvents()` inside `update_iPos2_from_tds_peak()` was also left in place - it belongs to MO's own pre-existing peak-tracking path and fires at most once per sweep, so it is not a flood source.
- Verification: `python -m py_compile` passes. The `.ui` was re-loaded through `QUiLoader` (offscreen) to confirm it still renders and that both multiplier boxes are now `QDoubleSpinBox` accepting 1.2 and reading it back exactly. A source-level audit then confirmed each fix landed: 0 `processEvents()` left in the high-frequency slots, 0 `itc_stab_thread.quit()` calls, 0 legacy `hasattr()` guards, `itc_stab_thread` initialised to `None`, `iTC_goto_targetT()` declared `-> bool`, the `stab_started` guard present in the temperature loop, `MercuryiTC_Updater` deriving from `QThread` with `run()`/`update_ui_display()` and 0 `iTC_timer` references, and the `check_instruments_ready()`, `len(x) < 2` and `int(round(...))` changes all present. Not yet exercised against real hardware - in particular the chart refresh rate after removing `processEvents()`, and the real-time temperature display now that it polls off-thread, both need a live run.

### v2.1 (abort scan on failed temperature stabilization)
- Date: 2026-08-10
- Main change: Ported the OPTP v2.5 fix so the scan no longer continues after temperature stabilization has failed, and corrected the placement of the sample-soak wait.
- Details:
  - Problem (same as OPTP): `iTCstabilizeThread.finished` is a `Signal(bool)` emitted with `False` on failure paths (iTC not connected, an exception inside the poll loop such as a failed `read_temperature()`, and a user stop) and `True` only on a genuine settle. The temperature loop connected it as `finished.connect(loop_for_Tstab.quit)`, and `quit()` takes no arguments, so the bool was silently discarded: the wait ended immediately, the temperature-done LED went green unconditionally, and the scan proceeded at an uncontrolled temperature under a `..._{target_T}K` file name.
  - Fix: `iTCstabilizeThread` now records its outcome as plain state (`self.stab_success`, reset at the top of `run()`, set True only immediately before `finished.emit(True)`). The temperature loop reads it after the wait, emits `temp_done_led` with the real result instead of a hardcoded `True`, and `break`s out of the temperature loop with an explicit message when stabilization failed.
  - State is used rather than the signal payload deliberately: the caller connects to `finished` only after `iTC_goto_targetT()` has already started the thread, so a thread that fails immediately can emit `finished` before the connection exists - the payload would never arrive and `loop_for_Tstab.exec()` would block forever. The event loop is now entered only `if self.itc_stab_thread.isRunning()`, closing that deadlock.
  - Also fixed a placement bug introduced when the soak wait was first added to this file: `wait_sample_stable()` sat outside the `if stab_started ...` / `else` pair, so with the iTC disconnected the else-branch still fell through into the wait and burned the full soak time (10 min by default) for a temperature point that was never stabilized at all. It now lives inside the success branch, matching OPTP.
  - Not changed: no temperature re-check after the soak. The MercuryiTC regulates in hardware (`enable_auto_pid_table` / `enable_pid_control` are one-shot writes; the stabilization thread only observes), and `MercuryiTC_Updater` - now a `QThread` - keeps polling with `realtimeDispT` whitelisted during scans, so the temperature stays controlled and visibly displayed throughout the soak.
- Verification: `python -m py_compile` passes. All `run()` exit paths were simulated against the caller's decision logic: only a genuine settle proceeds to the soak and the scan; iTC-not-connected, a read exception and a user stop all abort.

### v2.2
- Date: 2026-08-15
- Main change: Initialized v2.2 version copies (`MO_system_iTC_v2.2.py` and `MO_system_iTC_v2.2.ui`) from v2.1, and ported the two `closeInstruments()` fixes from OPTP v2.6/v2.7. Checked first that this system holds no hidden dependency on the shared-library change made alongside them.
- Details:
  - Duplicated main executable script and Qt UI layout file for v2.2 development; linked `MO_system_iTC_v2.2.py` to load `MO_system_iTC_v2.2.ui`.
  - **Shared-library impact check.** The fix applied in `inst_libs/` (removing `self._rm.close()`, since `pyvisa.ResourceManager()` is a process-wide singleton and closing it invalidated every other instrument's session) affects this system too. Grepped `MO_system_iTC_v2.1.py` and `OPTP_image_System/OPTP_iTC_image_v1.0.py` for `ResourceManager` / `_rm`: no application-level references at all, so neither relies on the old teardown behaviour and both simply benefit from the fix. Originals are backed up in `inst_libs/backup_before_rm_fix/`.
  - **Selective close (ported from OPTP v2.6).** Every block in `closeInstruments()` tested only `if self.<device>:` and never the matching `active*` checkbox, so unticking a box and pressing "Close Instr." still dropped every connected instrument. Added a `should_close()` helper gating each device on its checkbox, mirroring `connectInstruments()`.
  - `closeInstruments()` gained `only_active: bool = True`; `exitApp()` now calls it with `only_active=False` so anything still open is released on exit even if its box was unticked, rather than leaving the port locked.
  - The button connection was rewritten as `clicked.connect(lambda: self.closeInstruments(only_active=True), False)`. Required, not cosmetic: `clicked` emits a `checked` bool which Qt otherwise passes into the slot's first parameter, forcing `only_active=False` and silently defeating the fix (verified empirically in the OPTP work).
  - **Failure isolation (ported from OPTP v2.7).** Each instrument now closes through a `close_one()` helper: a raising `close()` is logged as a warning and the sequence continues, with the reference and LED cleared in a `finally` block since the session is gone either way. The MercuryiTC block got the same treatment plus a message pointing at remote mode. Previously one dead session aborted the whole shutdown and left every remaining instrument open with its port locked - the failure mode reported on OPTP, where taking the iTC controller out of remote/unlock mode raised `VI_ERROR_INV_OBJECT`.
  - The `iTCstabilizeThread` and `MercuryiTC_Updater` shutdowns were moved inside the `closing_itc` branch. `request_stop()` also raises the main `stop_flag`, which aborts a running scan; that must not happen just because an unrelated instrument is being closed.
- Verification: `python -m py_compile` passes. The real `closeInstruments()` was extracted and run against stubs in three scenarios: with only Stage1 and Lock-in 1 ticked exactly those two closed, the other six stayed connected and the stabilization thread was *not* stopped (so a running scan would survive); with `only_active=False` all eight were released and the iTC threads were stopped; and with the MercuryiTC rigged to raise `VI_ERROR_INV_OBJECT` the call did not propagate, the other seven still closed, every reference was cleared and the failure was reported as a warning. Not yet exercised against real hardware.

### v2.2 (rotary connection failure handling)
- Date: 2026-09-15
- Main change: Rotary1/2/3 now follow the same "temp object, release and reset to `None` on failure" connection pattern already used by the linear stages, so a half-initialised rotary can no longer be mistaken for a connected one.
- Details:
  - Found while fixing the same defect in `THz_emission_system/THz_emission_system_iTC_v1.1.py`; this system carries an identical copy of the three rotary blocks.
  - Before: each block did `self.rotaryX = RotaryStage(...)` first and called `home(60000)` afterwards inside the same `try`. If the controller connected but homing failed, the exception was caught and only printed, leaving `self.rotaryX` holding a live but un-referenced object.
  - Consequence: `check_instruments_ready()` saw a non-`None` attribute and reported the rotary as ready and `move_active_stages()` then issued `move_to()` commands to a stage that had never been homed, so every recorded position for that axis was meaningless. The USB handle was also never released, keeping the port locked until the application exited.
  - After: each block builds `rotaryX_temp`, homes it, and assigns `self.rotaryX = rotaryX_temp` only once both steps succeeded. The `except` branch closes the temp object (errors during close are swallowed), sets `self.rotaryX = None`, and prints the same failure message as before.
  - Only the three connection blocks were touched: serials, channels, homing timeout, poll interval, `qwait_time()` calls, LED updates and all print messages are unchanged.
  - This system's rotary blocks have a slightly different layout (a `qwait_time(300)` between construction and homing, and another one after it); the surrounding waits were preserved exactly, only the assignment target moved.
  - Stage1 in this file already used the guarded pattern, so it needed no change.
  - Known issue found but NOT fixed here: the Stage2 (PM500) block has a worse variant of the same defect. `self.stage2 = PM500(RESOURCE)` is assigned *outside* the `try`, then reassigned by `PM500(RESOURCE).connect()` inside it, so a failure anywhere in the block leaves `self.stage2` pointing at a live, unconnected object - and the first assignment's handle is dropped without being closed. It also catches only `PM500Error`, so a VISA-level failure escapes `connectInstruments()` entirely and skips every instrument after it. Left alone because this round was scoped to the rotary stages.
- Verification: `python -m ast` parses the patched file. The patch was applied by a line-based script that locates each `try` / `except Exception as e:` pair by its `✗ RotaryN connection failed` message and rewrites only the lines inside; running the same script against the already-fixed THz v1.2 file correctly reported "already patched" for all three blocks, confirming it does not double-apply. The failure branch itself is not runtime-tested because it needs the real controllers.

### v2.3 (rotation stage coupling button)
- Date: 2026-09-15
- Main change: created MO_system_iTC_v2.3.py / MO_system_iTC_v2.3.ui from MO_system_iTC_v2.2.py / MO_system_iTC_v2.2.ui, and added the `Rot_stages_couple` button that selects whether the three rotation stages move independently or coupled. Ported from THz emission v1.2.
- Details:
  - the new .py loads the new .ui; nothing else was renamed, and the scan-mode list of this system was deliberately left untouched,
  - .ui: a checkable `QPushButton name="Rot_stages_couple"` was inserted as the first item of the layout that already held `pol_cali_mode` inside `rotary3Group`, so the row now reads Rot_stages_couple / pol_cali_mode / load_cali_file. Default caption `Independent`, `checked=false`, same sizePolicy / font / `mytype` as the neighbouring buttons,
  - its tooltip describes the two states: `Independent` - each rotation stage follows its own angle sequence and a stage whose step number is 1 stays at its initial angle and never moves; `Coupled` - Rotary1/2/3 step together, one angle each per polarization point, so all three must be given the same number of steps; plus a line recording that importing a calibration file forces coupled,
  - .py: added `on_rot_stages_couple_toggled()` next to `on_pol_cali_mode_toggled()` (it only flips the caption between `Coupled` and `Independent`), connected it next to the calibration-mode button and called it once at startup so the caption is right before the user touches anything,
  - .py: before the `build_pol_states()` call, `manu_cali_active = pol_cali_mode.isChecked() and self.cali_table` and `rot_stages_coupled = Rot_stages_couple.isChecked() or manu_cali_active`. Manual calibration overrides the button because `build_pol_states()` only consults the calibration table on the coupled path, so an imported table would otherwise be silently ignored; when the override actually changes the outcome a note is printed,
  - no behaviour change by default: v2.2 already chose the policy per scan mode (`'coupled' if scan_mode in ('1D_POL', 'POL_2D') else 'independent'`). That rule was kept and the button was added as an extra force-coupled condition: `pol_policy = 'coupled' if (rot_stages_coupled or scan_mode in ('1D_POL', 'POL_2D')) else 'independent'`. So `1D_POL` and `POL_2D` stay coupled exactly as before whatever the button shows, and the button can only add coupling to the other modes. Making the button the sole authority - which would let those two modes run independent - is a one-line change, deliberately not made here because that rule looked intentional,
  - `func_cores/scan_func_core.py` was NOT touched - the `'independent'` branch already existed there and simply had never been selected from this system,
  - verified: the .py parses, the .ui loads through QUiLoader, the button comes up checkable / unchecked / captioned `Independent` with the new tooltip, it shares its parent with `pol_cali_mode` inside `rotary3Group`, the .py points at the new .ui, and `rot_stages_coupled` is assigned before every use. Not yet exercised against real hardware.

### v2.3 - Thorlabs stages skip homing when already homed
- Date: 2026-09-15
- Main change: the Thorlabs drivers now skip the homing move when the controller already reports the axis as homed, matching what the PI E-861 driver has always done. Connecting instruments after a Python restart no longer re-runs the full homing travel.
- Details:
  - `physik_E861.LinearStage.home()` has always checked `qFRF()` and returned early, but the three Thorlabs drivers called `Home(timeout_ms)` unconditionally, so every connect cost a full homing move per axis,
  - all three already exposed `is_homed()`, and nothing in the project had ever called it - the only call sites were two prints in `inst_libs/test_pi_stage.py`,
  - **`is_homed()` was broken and this change was what exposed it.** All three read `bool(<device>.IsHomed)`, but Kinesis does not put that property on the device object: the first real connection attempt failed with `'KCubeDCServo' object has no attribute 'IsHomed'`, and the rotary was correctly left as `None` by the guarded connection pattern,
  - the correct location was then confirmed by reflecting over the installed Kinesis assemblies (no hardware needed): `KCubeDCServo` and `BrushlessMotorChannel` both expose only `CanHome` ("this axis supports homing"), while the motion state lives on their `Status` property of type `GenericMotorCLI.StatusBase`, which carries `IsHomed` alongside `IsHoming`, `IsEnabled`, `IsInMotion`, `IsAtHWLimit` and so on,
  - `is_homed()` was rewritten to read `Status.IsHomed`, with a `not NeedsHoming` fallback for Kinesis builds that expose that instead (the installed version does not), and `False` if neither is reachable - so an unreadable status makes the caller home normally instead of skipping,
  - added the same three-line guard to `thorlabs_LinearStage_BBD202.home()` **and** `home_with_guard()` (that method does not delegate to `home()`, it repeats the homing call, so both needed it), to `thorlabs_LinearStage.home()` and to `thorlabs_RotaryStage.home()`,
  - in the BBD202 methods the guard is placed *after* `ensure_enabled()`, so the motor is still enabled on the skip path; only the homing travel is avoided,
  - the homed flag lives in the controller firmware, not in the Python process, and none of the drivers' `close()` methods call `DisableDevice()` - they only `StopPolling()` and `Disconnect()`. So the flag survives closing and restarting the Python program, and is cleared by a controller power cycle or a limit/error condition, where the guard falls through and homes normally,
  - this is a change to the shared `inst_libs/` drivers, so it affects every system. No main program was modified: they all call `home()` / `home_with_guard()` exactly as before,
  - affected on this setup: Stage1 (`thorlabs_LinearStage`) and Rotary1/2/3 (KDC101). Stage2 is the Newport PM500, a different driver that is untouched by this change,
  - verified by extracting the patched methods with `ast` and running them against stubs: with `is_homed()` True, `Home()` is called 0 times and the skip message is printed; with False, `Home()` is called exactly once; the BBD202 enable guard runs in both branches. The rewritten `is_homed()` was then driven with four backing shapes per driver - a device with no `IsHomed` anywhere (the shape that crashed on hardware), `Status.IsHomed` True and False, and `NeedsHoming` - 12 checks, all returning the expected value with no exception,
  - the skip path itself is still not confirmed on hardware: connect once, close the program, reconnect without power-cycling the controllers, and check that each axis prints `[Kinesis] Axis already homed, skipping homing move.` If the status object is not readable at that point the axis will simply home as before, which is the safe direction.

### v2.3 - Rotation angles wrapped into the travel; travel limits exposed
- Date: 2026-09-15
- Main change: a rotation target outside the stage travel is now wrapped into one turn instead of being rejected by the controller mid-scan, and every stage driver can report its configured travel.
- Details:
  - symptom: a THz scan died on every point with `Cannot move to requested position` from `GenericMotorCLI.VerifyDeviceMovement`, at the planned point `(5.135, 110.0, 3.0, 367.0, 4.0)`. The offending value was Rotary2 at **367 deg** on a 360 deg stage,
  - nothing in the chain validated angles: the UI spin boxes allow up to 1000 deg, `generate_position_sequence()` just accumulates `iRot + n*step` with no wrap, and `RotaryStage.move_to()` passed the value straight to `MoveTo()`. Only the Kinesis firmware refused it, with a .NET stack trace that does not name the axis,
  - it also wasted the whole run: the rotation stages sit in the outer loop, so the bad angle stayed put while the inner axis kept stepping, and every point of that sweep was skipped. Rotary3 never moved either, because the exception aborts `move_active_stages()` before it,
  - `thorlabs_RotaryStage`: the constructor now reads `AdvancedMotorLimits.LengthMinimum/LengthMaximum` into `min_pos` / `max_pos` (printed on connect). New `resolve_target()` maps a requested angle onto that travel - inside the travel it is returned unchanged; outside a full-turn travel it is wrapped (`lo + (target - lo) % span`) and the wrap is printed; on an axis whose travel is not a full turn there is nothing sensible to wrap to, so it raises `ValueError` naming the limits. `move_to()` now goes through it. Wrapping is lossless: 367 deg and 7 deg are the same optical configuration,
  - `thorlabs_LinearStage_BBD202`, `thorlabs_LinearStage` and `physik_E861` gained a read-only `travel_limits()` so the scan code can treat every axis alike. The linear `move_to()` calls were deliberately NOT given a new guard: Kinesis already rejects an out-of-range target, and narrowing it here could refuse moves the controller would accept,
  - known side effect of wrapping: crossing the seam (350 deg -> 370 deg) becomes an absolute move to 10 deg, so the stage turns the long way back rather than 20 deg forward. Harmless, once per revolution, and avoidable by planning the sweep inside 0..360,
  - verified with the real `resolve_target()` against stub stages: on a 0..360 axis 7/360/350 pass through unchanged, 367 and 727 wrap to 7, -30 wraps to 330; with unreadable limits everything falls back to modulo 360; on a 0..180 axis 90 passes and 200 raises `ValueError` naming the range. Not yet exercised against real hardware.

### v2.3 - Pre-scan travel check and per-axis movement errors
- Date: 2026-09-15
- Main change: ported the pre-scan travel check and the per-axis movement error message from THz emission v1.2, so a position that does not fit an axis stops the run before anything moves instead of failing mid-scan.
- Details:
  - the check was lifted verbatim from `THz_emission_system_iTC_v1.2.py` and inserted right after the polarization states are built, so the three copies cannot drift apart,
  - for each active and connected axis it asks the driver for `travel_limits()`; for an axis that also offers `resolve_target()` (the rotaries) it asks the driver to resolve each planned target instead of comparing against the raw limits, so a wrappable angle such as 367 deg on a full-turn stage is not reported as an error,
  - if anything is unreachable the scan stops before the first move and reports the axis, how many of the planned positions fail, the travel and the first few offending values; the HDF5 file is closed on that path like the other early-exit errors,
  - an axis that is unticked, not connected, or whose controller reports no travel is skipped - the move itself still guards those,
  - `move_active_stages()` now records which axis it is commanding, so a driver exception reads `Error moving Rotary2 to 367.0 deg: ...` instead of the anonymous `Error moving active stages: ...`. The five moves still share one `try`; only the message changed,
  - Stage2 on this system is the Newport PM500, driven through `go_and_wait_abs()` rather than `move_to()`: it is labelled for the error message, but it has no `travel_limits()`, so the pre-scan check skips it and only Stage1 and Rotary1/2/3 are validated,
  - this file also skips a move when the axis is already within `move_tol` of the target; that behaviour is untouched,
  - verified: the file parses, the check block matches the THz original, and all five axis labels are in place with the error line rewired. Not yet exercised against real hardware.

### v2.3 - rotary3 panel synced with THz emission v1.2
- Date: 2026-09-15
- Main change: the whole `rotary3Group` panel was replaced with the one from THz emission v1.2, so the four systems now share an identical rotary3 / calibration panel.
- Details:
  - the earlier port only inserted the `Rot_stages_couple` button next to `pol_cali_mode`; the rest of the panel was still the older layout. Three differences remained: the `Cali. file` caption was still a separate `label_57` above the path box, the button row sat above the path box instead of below it, and `rotary3Step` with its `label_53` was still on the second row rather than beside `iRot3` on the first,
  - the group's own container also differed - `QFormLayout formLayout_5` here against the `QVBoxLayout` pair THz was restructured to,
  - fix: the single child `<layout>` of `rotary3Group` was replaced wholesale with the corresponding block from `THz_emission_system_iTC_v1.2.ui`. The group box's own properties (`sizePolicy`, `title`) were left untouched, and the panel only ever contained widget names shared by all four systems, so nothing system-specific was lost. `label_57` disappears with the old block,
  - two layout names in the incoming block (`horizontalLayout_38`, `verticalLayout_96`) were already used elsewhere in this file and were renamed to `horizontalLayout_201` / `verticalLayout_201`; layout names are not referenced from the Python side,
  - note: this .ui carries a pre-existing duplicate object name `verticalLayout_72` (already present in v2.2, outside `rotary3Group`); it was left alone,
  - `.py`: added `self.ui.cali_file_path.setPlaceholderText("Cali. file")` so the caption now shows greyed-out inside the path box, the way the THz system does it. Placeholder text is not returned by `text()`, so an untouched box still counts as "no calibration file",
  - verified by loading all four .ui through QUiLoader and comparing the `rotary3Group` widget tree (layout names excluded): the three ported panels are now structurally identical to THz v1.2, `label_57` is gone everywhere, every key widget (`Rot_stages_couple`, `pol_cali_mode`, `load_cali_file`, `cali_file_path`, `rotary3Step`, `rotary3StepNO`, `rot3CurrPos`, `iRot3`, `activeRot3`) resolves, the coupling button reads `Independent` with the coupling tooltip, and the calibration box shows the `Cali. file` placeholder while `text()` stays empty. Not yet exercised against real hardware.

### v2.4 - OPTP v3.0/v3.1 sync: tabbed layout, flip mount (AutoBlock), Inst. Config. panel, ScanLog
- Date: 2026-09-26
- Main change: `MO_system_iTC_v2.4.py` + `MO_system_iTC_v2.4.ui` created from v2.3 with the layout, new instruments / controls and flip-mount scan logic of OPTP v3.0-v3.1. MO's own instruments, addresses, scan modes and stage order are unchanged.
- Details:
  - UI: built from `OPTP_iTC_main_v3.1.ui` so widget names and layout match OPTP exactly (`Scan` / `Inst. Config. && Log` tabs, `FlipMount` group with `activeFlipMount`, `FM_connect`, `AutoBlock`, `fmManual`, `fmPassCh`, `FM_Indicate`, power meter group, Stage1/Stage2 step-row alignment, `connGroup`, `ScanLog`). MO's own values re-applied: title `Magneto-Optic Measurement System`, `WaitSamStable` maximum 999. The remaining old differences of the v2.3 .ui were cosmetic leftovers of an older OPTP layout and were dropped. Side effect: the `*CurrStepNO` displays now go up to 10000 like OPTP (v2.3 capped them at the Qt default 99),
  - Inst. Config. panel defaults are MO's former hard-coded values: Lock-in1 `GPIB0::3::INSTR`, Lock-in2 `GPIB0::6::INSTR`, Stage1 `73877174` ch 1, Stage2 `GPIB0::4::INSTR`, Rot1 `27256338`, Rot2 `27004364`, Rot3 `27255894`, iTC `ASRL3::INSTR`. Stage2 is the Newport PM500 on GPIB, so its row is labelled `Stage2 (PM500)`, it is filled from the VISA scan (not Kinesis), and its channel box is disabled. Flip mount default `37872830` (the OPTP mount, not confirmed for this setup - edit it in the panel if needed),
  - settings are saved under `QSettings("MO_System", "InstrumentConnections")` (registry `HKCU\Software\MO_System`), separate from OPTP,
  - `connectInstruments()`: every address/serial now comes from the panel; the connection code of each instrument (thorlabs_LinearStage for Stage1, PM500 init for Stage2, rotaries, iTC) is otherwise unchanged. The dead `chan` lines of Rotary2/3 were removed (the rotary driver is single-channel). Flip mount connect / close as in OPTP (no homing on connect),
  - AutoBlock per temperature point: block -> go to T -> stabilisation -> sample soak -> pass -> (existing 1D_THz Stage2 peak calibration) -> measurement. The pass is placed before MO's per-temperature peak calibration, because that search reads the lock-in and needs the beam; without a temperature scan it passes right before the data file is created. A failed pass aborts; end of scan (finished / stopped / error) blocks again,
  - ScanLog: same format and file as OPTP (`ScanLog_<date>.txt` in the data folder). MO's existing Stage2 peak calibration runs once per temperature point, so it logs one line per point (`Stage2 peak tracking: peak at ... mm` / `found no peak`). The peak calibration itself is untouched,
  - not ported (MO does not have them, and they are outside this sync): OPTP's `_disconnect_scan_signals`, `is_custom_save_path` and the per-sweep peak summary,
  - verified headless (27/27, `OPTP_System/tests/test_system_sync.py mo`, stand-in instruments, temp ini file and temp data folder): title and new widgets present; panel defaults are MO's addresses; edited values reach SR830 / RotaryStage / FilterFlipper / MercuryiTC; settings saved under `MO_System` and restored by a new window; manual Block/Pass moves the mount and the LED is lit only on pass; plain scan logs header / data file / finished; AutoBlock without a mount and flip mount alone are refused; 2-point temperature scan with AutoBlock moves the mount block, pass, block, pass, block and ends blocked; stabilisation failure aborts and ends blocked; Stop ends blocked; 1D_THz + temperature: every lock-in read, the 201-point peak search included, happens with the beam passing, and each T point logs one Stage2 peak line; the real registry is not touched. Not yet run on the lab PC.

### v2.5 - Power meter from OPTP v3.3: live pump power, PM config tab, Zero, Realtime, Record into the data files
- Date: 2026-09-29
- Main change: `MO_system_iTC_v2.5.py` + `MO_system_iTC_v2.5.ui` created from v2.4 with the power meter features of OPTP v3.3 (same widget names, layout and behaviour).
- Details:
  - UI, copied from `OPTP_iTC_main_v3.3.ui` so widget names, sizes and tooltips are the same (the replaced blocks were first checked to be identical to OPTP v3.2 / v3.1): Power Meter box on the Scan tab = `activePowerMeter`, `PMLed`, `pmSettle` (s, 28 px), `pmAvgNO` (N, 28 px), `pmZero`, `pmRecord`, `PM_realDisp` (Realtime), `PowerMeterDisp` (plain mW, 80 .. 110 px); the Flip Mount / Power Meter row is split 1:1 (`gridLayout_4`) like the Lock-in / Stage rows. Inst. Config.: new sub-tabs `configTabs` under the connection panel, in place of `connVSpacer`: `configTab1` "Tab 1" left empty for later functions (OPTP has Peak search there), `configTab2` "PM config" with `pmWavelength` (default 800 nm), `pmRange` (Auto + the meter's ranges), `pmRefresh` (ms),
  - code: the OPTP v3.2 -> v3.3 changes applied as a patch and checked hunk by hunk: import `PM100D`, `PMLed`, the signals, `powermeter` / `pm_lock` / `_fm_blocked_since`, connect / close, the block time stamp in `set_flipmount_blocked()`, the whole power meter region (live display, `PM_realDisp`, PM config with the meter's real ranges, Zero, Record, `save_pump_power()`), the pre-scan check (`Power meter (Record is on)`), the HDF5 datasets `pump_power_*`, and `PM_realDisp` kept enabled during a scan. The power meter region is now the same text as in OPTP v3.3,
  - by hand, where MO's code differs from OPTP: the `Pump power` line in the ScanLog header; `pump_power = None` at each temperature point; Record right before both AutoBlock passes (after the temperature point's soak, and before a scan without temperature); `_check_scan_stop()` added in the power meter region, identical to OPTP's (MO had none; Record's waits use it),
  - behaviour as in OPTP v3.3 (see `OPTP_System/OPTP_dev_log.md`, the v3.3 entries): Realtime off by default; wavelength box sent to the meter on connect; Record only with AutoBlock, measured at every temperature point right before the beam is let through (or once before a scan without temperature points), after the settle time, N readings averaged, saved into that point's data file and the ScanLog; a failed reading does not stop the scan. There is no 'Pass -> Soak' beam order here,
  - found, NOT changed: with Lock-in 2 not connected (`self.lockin2` is None) `_execute_scan_logic()` stores `l2x` / `l2y` that were never assigned, so the scan stops at its first point with `UnboundLocalError`. OPTP, THz and OPTP image set `l1x, l1y, l2x, l2y = 0.0, 0.0, 0.0, 0.0` before reading the lock-ins; MO v2.4 does not (unchanged in v2.5). `test_system_sync.py mo` misses it because its lock-in 2 object stays assigned after the box is unticked; `test_pump_power.py` connects both lock-ins for that reason,
  - verified (`opto_test`): `OPTP_System/tests/test_pump_power.py mo` 57/57 (every OPTP check except Pass -> Soak); `tests/test_system_sync.py mo` 28/28 (its FILES now point at MO v2.5 / image v1.6 / THz v1.4); real Windows rendering at 1920 and 1661 px: the Power Meter row lines up with the Lock-in / Stage rows and has the same widths as OPTP, PM config page shown, Tab 1 empty. Real PM100D P0020951 through this version's code: connect (800 nm sent to the meter), Realtime off / on / off, range list at 800 nm = the meter's ranges, 34.99 mW chosen -> meter exactly on it, 1030 nm -> list read again and the range kept, Auto; meter left on 525 nm / auto. The .py and .ui stay CRLF. Not yet run in a real scan.

### v2.5 - Lock-in readings default to 0 (scan no longer stops without Lock-in 2)
- Date: 2026-09-29
- Main change: `_execute_scan_logic()` sets `l1x, l1y, l2x, l2y = 0.0, 0.0, 0.0, 0.0` before reading the lock-ins, the same line OPTP, THz and OPTP image have. Fixes the issue noted in the previous entry.
- Details:
  - before: with Lock-in 2 (or Lock-in 1) not connected, its values were never assigned and storing them raised `UnboundLocalError`, so the scan stopped at its first point; an unconnected lock-in now stores 0.0, as in the other systems,
  - `OPTP_System/tests/test_pump_power.py` now runs every system with Lock-in 2 not connected (it had connected both only to get past this), so the path is covered: `mo` 57/57, `optp` 65/65, `img` / `thz` 57/57; `tests/test_system_sync.py mo` 28/28. Changed in the working copy `C:\GUI_pyqt`.

### v2.6 - Lock-in X Auto Zero and editable reference phase
- Date: 2026-10-04
- Main change: created MO_system_iTC_v2.6.py and MO_system_iTC_v2.6.ui from v2.5; the new Python entry point loads the matching UI and its window title identifies v2.6. The v2.5 files remain byte-for-byte unchanged.
- Details:
  - Both Auto Phase buttons become Auto Zero. Each sends the existing SR830 X Auto Offset command (AOFF 1), then refreshes the actual X readout and chart. No software subtraction or fabricated zero is added; Y/R offset and reference phase are unchanged.
  - Each X display is narrowed to approximately 3/5 of its former width; the adjacent Phase QDoubleSpinBox accepts decimal values, displays an automatic degree suffix, reads the current phase on connection, and writes/reads back on Enter or focus loss. Numeric input alone is sufficient. Untouched fields and programmatic readbacks never write a default phase.
  - Both new controls are enabled only for a connected Lock-in outside scanning. Closing one instrument clears/disables only its controls; failed connection candidates are closed and discarded. Unknown phase readbacks are blank; failed Auto Zero readbacks display --.
  - Phase, Auto Zero and X-readout tooltips have explicit line breaks. Widget names, layout proportions and behavior match OPTP v3.6. Existing active-checkbox defaults, system-specific instruments, connection addresses and scan modes are preserved.
  - Scope confirmed by the user: routine MO measurements do not need peak search. No new peak-search panel, repeat re-peaking, Beam settle or two-axis compensation is added. The existing exceptional 1D_THz peak path and every scan/temperature method are unchanged from v2.5.
- Verification: test_lockin_controls.py mo --native-preview: 31/31 with fake VISA sessions, including a formal acquisition after Auto Zero and numeric-only Phase input. Hidden Windows layout checked at 1920 and 1661 px. AST comparison confirms scan and peak methods unchanged. Shared drivers unchanged; real-instrument Auto Offset/phase checks remain outstanding.

### v2.6 - Sample-soak minute suffix and rich Lock-in tooltip headings
- Date: 2026-10-04
- Main change: Phase, Auto Zero and X-readout tooltips now use a bold control-name heading, a separate explanatory paragraph and explicit short line breaks, matching the other rich-text help in the UI.
- Details:
  - Both Lock-in rows use the same rich-text formatting across all four current systems. Phase still accepts numbers alone and adds its degree suffix automatically.
  - WaitSamStable now has the QSpinBox suffix " min". Typing 17 displays "17 min" while value() remains the integer 17 used by the existing minute-based scan wait. Its tooltip uses the same heading/body format and explains the automatic unit and zero-wait setting. Existing defaults and numeric limits are unchanged.
- Verification: loaded all four current UIs with their real controller initialization in a hidden native Windows window, with temporary QSettings and without connecting instruments. Confirmed bold title formatting, visible paragraph separation and short body lines; inspected rendered tooltip images. Where present, typed a bare numeric wait value and checked the automatic min display, unchanged numeric value, and maximum-value fit at 1661 px window width. Updated the existing tooltip-format assertion for rich text. Application Python files and previous UI versions are unchanged; no acquisition or real-hardware test was needed for this presentation-only change.

### v2.6 - Beam-order alignment with OPTP Soak -> Pass default
- Date: 2026-10-04
- Main change: verified that the existing AutoBlock temperature-scan sequence is already fixed at Block -> temperature stable -> sample soak -> Pass. No passOrder toggle or default change is needed. Updated AutoBlock help to state this order explicitly and identify WaitSamStable as the soak duration.
- Verification: exercised the current pre-acquisition temperature/beam code with fake controller, thread and signal objects, stopping before data-file creation. Confirmed the normal order and no Pass after failed stabilization or interrupted soak. UI comparison confirms only the AutoBlock tooltip changed; application Python and all control defaults are unchanged. No real instruments were operated.

### v2.7 - Save the current interface as PNG beside scan data
- Date: 2026-10-04
- Main change: copied the current v2.6 Python/UI pair to `MO_system_iTC_v2.7.py` and `MO_system_iTC_v2.7.ui`, updated the loaded UI filename/window title, and added Screenshot above the plots, in the existing top spacer area (this system has no Clear Display button). Previous-version files are preserved byte for byte.
- Details:
  - Captures the entire application client area, including visible controls, current tabs and plots, using Qt widget rendering. The button remains available during scans and after completion, with a standard save icon and a multiline tooltip with a bold heading.
  - If a scan file has been assigned in this session, use its exact folder and basename, changing only `.h5` to `.png`. Temperature, mode, extra-info text and dots in the basename are retained. Editing settings for the next scan does not rename or relocate the previous scan's PNG. Repeated clicks replace the same screenshot.
  - Before the first scan file, save in the selected data folder using time, scan mode and the existing sanitized extra-info suffix. Screenshot naming does not change the displayed data filename, data path, HDF5 file or acquisition state.
  - Save through QSaveFile so an encoding/write failure does not destroy an existing PNG. Success reports the path in the status bar and console; failure shows a warning. No instrument reads or commands are issued by the screenshot action.
- Verification: `tests/test_ui_screenshot.py` with this system and `--native-preview`: 12/12 passed, using hidden native Windows Qt windows, temporary settings/files and no instrument connections. Covers actual button wiring, rendered PNG dimensions, pre-scan naming, scan-time availability, exact temperature/dotted filenames, Unicode paths, replacement after editing next-run settings, preservation of data/scan state, partial-write failure and invalid output paths. Across all four systems: 50/50. AST comparison confirms acquisition, temperature, peak search, movement and Lock-in methods are unchanged; all eight prior Python/UI files retain their original hashes. Python syntax and UI XML checks passed.

### v2.7 - Coupled scans use only checked rotary axes
- Date: 2026-10-04
- Main change: synced the selected-axis rotary coupling rule from OPTP v3.7 into the current MO Python/UI pair.
- Details:
  - Ordinary coupled scans pair checked axes with equal point counts while preserving each axis's starting angle and step. Rot1 and Rot2 can scan together with Rot3 unchecked, regardless of Rot3 Step NO. A checked Rot3 participates and must have a matching count. Unchecked axes receive no movement commands; one checked axis scans alone and none checked produces one fixed state.
  - Independent Cartesian planning retains its existing behavior. Calibration still uses Rot2 as master; an unchecked Rot3 no longer requires a Rot3 calibration column. Updated the Coupled tooltip with a bold title, separate explanatory paragraph and short lines.
  - The current entry point passes active_rotaries to the shared planner. Older entry points omit this optional argument and keep their original three-axis rules. Previous Python/UI versions are unchanged.
  - The existing forced coupled policy in 1D_POL and POL_2D is retained. Per the earlier user request, no new Drift comp. or repeat peak workflow is added; the exceptional legacy 1D_THz search stays unchanged.
- Verification: test_rotary_coupling.py mo: 20/20 using the real controller/scan worker with fake instruments and temporary data/settings. Covers unequal inactive-axis counts, checked-axis mismatch rejection, paired acquisition coordinates, no unchecked-axis movements, all eight activation combinations, independent mode, calibration and old-caller compatibility. All four systems total 80/80. No real instruments were operated.

### v2.7 - JSON scan configurations and Lock-in connection readback
- Date: 2026-10-04
- Main change: synchronized the OPTP v3.8 configuration and readback features into the current `MO_system_iTC_v2.7.py` / `MO_system_iTC_v2.7.ui` pair, without creating another version.
- Details:
  - Added **Imp. Conf.** and **Exp. Conf.** beside Screenshot, with standard icons and multiline help using a bold heading and separate body paragraph. Export writes a formatted UTF-8 JSON file; import restores the saved scan inputs and associated software state.
  - Recipes use `MO.scan_config`, schema version 1 and application version 2.7. Other systems' identifiers are rejected. The explicit field list covers instrument-active choices, mode, stage/rotary starts, steps and repeats, coupling/calibration, temperature inputs and the full ordered temperature list, acquisition Wait(ms)/multipliers, beam controls and power-record options. Repeated and fractional temperature points are retained.
  - Hardware addresses, sensitivity/time constant/phase, power-meter wavelength/range, live readings, realtime toggles, manual instrument actions, data folders and filenames are excluded. Import never moves stages, changes temperature or beam state, or sends instrument settings. A changed Pass-channel selection clears the displayed beam-state indicator to unknown without moving or querying the mount.
  - Validate the complete recipe, numeric types/ranges/precision and finite values before applying it with control signals blocked. Calibration files remain external: export stores their absolute path, import also accepts paths relative to the JSON file, and a missing/invalid referenced file rejects the import. Software calibration tables, button captions, temperature list and timer intervals are restored explicitly. Invalid files and canceled dialogs leave settings unchanged.
  - Import is disabled and guarded during a scan; export remains available and uses the current UI values. QSaveFile replaces a JSON file only after a complete successful write. The .json suffix is added automatically.
  - Connecting either SR830 now reads sensitivity, time constant and phase, including when refreshing an existing selected connection. Signal-blocked display updates do not write defaults back to the instrument. Current/imported Wait(ms) and multipliers stay unchanged. Before connection, existing defaults remain; individual failed queries show unknown values while other successful readings remain available.
  - Includes the existing sample-soak and extra-info inputs. MO axis assignments and its existing scan/peak behavior are retained; no OPTP peak-search controls are added.
  - Existing Auto Zero and Phase editing behavior is retained. OPTP's separate Phase-arrow change is outside this sync. All older Python/UI versions, OPTP v3.8 and shared instrument/scan modules are unchanged.
- Verification: `test_scan_config.py mo --native-preview`: 37/37; `test_lockin_controls.py mo --native-preview`: 38/38, in opto_test with temporary files/settings and simulated instruments. Covers full recipe round-trip, calibration restoration, malformed/cross-system recipes, cancel/write failures, scan-time import/export availability, no instrument calls on import, connection readback without parameter writes, preserved acquisition waits, query failures, Auto Zero/Phase and a simulated acquisition. Native Windows rendering confirms the new buttons fit. Across these three systems: 228/228. Python/UI syntax checks passed; AST comparison confines changes to initialization, connection and scan-control enablement plus the new methods. No real instruments were operated.

### v2.7 - Review of OPTP v3.8 angle-change peak tracking applicability
- Date: 2026-10-04
- Review: OPTP now searches before the first 1D_THz sweep at a changed rotary angle, and performs later repeat searches at the current angle.
- Scope decision: MO retains its older per-temperature Stage2 peak-calibration branch for its uncommon 1D_THz use. It does not have OPTP's Drift comp./Re-peak controls, and the stage roles are reversed. The user's earlier instruction explicitly excludes new MO peak-search functionality, so this change is not ported and no new workflow is enabled.
- Verification: inspected the current available modes and peak-call conditions. The MO v2.7 Python/UI files and older versions remain byte-for-byte unchanged in this update.

### v2.7 - Screenshot camera icon
- Date: 2026-10-04
- Change: replaced the Screenshot button's standard save icon with a camera SVG in the latest Python/UI pair. The local `camera.svg` is referenced by the UI for Qt Designer and loaded relative to the Python file at runtime. Keep this asset beside the Python/UI files when copying the system.
- Scope: button text, tooltip, size, click handler, PNG folder/naming/replacement behavior and scan availability are unchanged. No instrument or acquisition logic changed; older versions retain their original icons.
- Verification: native Windows screenshot checks plus temporary camera-rendering and button-width checks passed 14/14; all four systems total 58/58. Python syntax, UI/SVG XML and a comparison against the pre-change files confirm only the icon assignment/property changed in application code/UI. No real instruments were operated.

### v2.8 - New version copied from v2.7
- Date: 2026-11-16
- Change: copied MO_system_iTC_v2.7.py / .ui to MO_system_iTC_v2.8.py / .ui. Only the version strings differ: the .ui file the program loads, the window title "MO System v2.8", and application_version "2.8" in exported scan configurations. v2.7 is unchanged.

### v2.8 - Mercury iTC over Ethernet in Scan devices; iTC connection fix
- Date: 2026-11-16
- Change: Scan devices also offers the Mercury iTC Ethernet address, so it can be picked from the drop-down list instead of typed (VISA cannot list raw SOCKET resources). Conn. Instr. can now connect the iTC at all: it called a method the iTC library does not have.
- Details:
  - `ITC_SOCKETS = ('TCPIP0::192.168.50.100::7020::SOCKET',)` class constant next to `VISA_BOXES`; new `reachable_sockets()` opens the TCP port (0.5 s timeout) of `ITC_SOCKETS` and of any `...::SOCKET` text in a VISA box, and returns the ones that accept. Nothing is sent; an open iTC session is not disturbed; no other network address is probed.
  - `scan_devices()`: the answering SOCKET addresses are appended to the VISA list, so they appear in every VISA drop-down after the VISA resources; entered values are kept. A missing iTC adds at most 0.5 s.
  - Import added: `socket`. Same code as OPTP v4.3 and THz Emission v1.8.
  - The shared `inst_libs/Oxford_mercuryiTC_Thread.py` (updated 2026-11-16 with OPTP v4.3 / THz v1.8) reconnects when the iTC drops a freshly opened Ethernet session (about 2-12 % of new sessions) and skips `viClear` on SOCKET sessions; USB / serial resources are unchanged. This applies to every version of this system that opens an Ethernet resource; the library is not changed in this entry. Ethernet test results: see the OPTP v4.3 / THz Emission v1.8 dev logs (iTC at 192.168.50.100, port 7020, on the PC's direct link 192.168.50.10/24).
  - MO's `VISA_BOXES` also contains `Stage2_res` (PM500 on GPIB), so the Ethernet address is offered there too, like every VISA resource.
  - UI tooltips: `iTC_res` names both forms (`ASRL3::INSTR` for USB/serial, `TCPIP0::192.168.50.100::7020::SOCKET` for Ethernet); Scan devices mentions the Ethernet address check. If this setup's iTC uses another IP, enter it once; an entered SOCKET address is checked and offered by later scans.
  - iTC connection fix: `connectInstruments()` read the heater limit with `get_heater_limit()`, which `Oxford_mercuryiTC_Thread.MercuryiTC` has never had (the method is `get_heater_voltage_limit()`, used by MO's own updater and by OPTP / OPTP Imaging / THz at the same place). In MO v2.0-v2.7 Conn. Instr. therefore always failed with "'MercuryiTC' object has no attribute 'get_heater_limit'" after opening the iTC, over USB as well as Ethernet. v2.8 calls `get_heater_voltage_limit()`; v2.7 and older are unchanged.
- Verification: `OPTP_System/tests/test_v43_itc_ethernet.py MO_System/MO_system_iTC_v2.8.py` passes twice: tooltips; with local TCP listeners and fixed VISA/Kinesis lists, Scan devices lists the answering SOCKET addresses after the VISA list in every VISA box, skips a refused and a malformed one, keeps the entered values (0.5 s), and drops an address whose port stopped answering; live on the real iTC: Scan devices offers the Ethernet address, it is picked from the list, Conn. Instr. reads MB1.T1/MB0.H1, the realtime display shows the temperature, Close Instr. disconnects. Before the connection fix the live part failed with the AttributeError above. Python compile and UI XML checks pass; CRLF kept. Only reads were sent to the iTC.

### v2.9 - New version copied from v2.8
- Date: 2026-11-18
- Change: copied MO_system_iTC_v2.8.py / .ui to MO_system_iTC_v2.9.py / .ui as the base for the Live Process change below. Version strings: the .ui file the program loads, the window title "MO System v2.9", and application_version "2.9" in exported scan configurations (import does not check it, so older recipes still load). v2.8 is unchanged.

### v2.9 - Live Process box below ScanLog, saved to a daily `LiveProcess_YYYY-MM-DD.txt` (as OPTP v4.3 / THz Emission v1.8)
- Date: 2026-11-18
- Change: the Inst. Config. & Log tab gets the Live Process box under ScanLog. It shows the program's console output (print messages and errors) from program start until it quits, and the same text is appended at once to `LiveProcess_YYYY-MM-DD.txt` in the data folder. The Realtime lock-in display no longer prints every update, and its missing-lock-in warning is printed once per switch-on, so the box and file are not flooded. The code is copied from THz Emission v1.8 (the Clear Display button and the other v1.7/v1.8 changes are not part of this).
- UI:
  - the ScanLog QGroupBox (row 0, column 1, rowspan 2 of `tab2Layout`) is wrapped in a QVBoxLayout `scanLogsColumn` (stretch 1,1, zero margins) with the new `scanProgressGroup` "Live Process" / `scanProgressText` below it; both boxes keep equal height when the window is resized. The ScanLog subtree text itself is unchanged (only indented two more spaces).
  - `scanProgressText`: Consolas 9, read-only, undo off, `maximumBlockCount` 1000; tooltip "Console output of the program (print messages and errors) since it started, shown live; the terminal still gets the same text. Also appended to LiveProcess_YYYY-MM-DD.txt in the data folder (one file per day, everything kept). The box keeps the latest 1000 lines." Layout and widget XML are identical to THz Emission v1.8.
- Python (same code as THz Emission v1.8):
  - imports: `sys`, `QObject`, `QTextCursor`; new module classes `ConsoleSignal` and `ConsoleMirrorStream`.
  - `moSys.__init__` calls `start_console_mirror()` right after loading the .ui: `sys.stdout` / `sys.stderr` are replaced by mirror streams that write to the terminal, append to the file (`write_console_file()`) and send the text to the box through a queued signal (`append_console_text()` on the GUI thread). `stop_console_mirror()` on `aboutToQuit` hands the streams back and closes the file.
  - File: `<dataSave_path>/LiveProcess_<date of writing>.txt`, append mode, flushed on every write; text printed before the data folder is set is written first; a header (`Session started ... - MO System v2.9`) each time the file is opened in a session; the file follows the data folder (custom folder, or the new day folder set by a scan) and the date; if it cannot be written, one warning goes to the terminal and the box and printing carries on. While the program runs, the day's file can be read but not deleted or renamed.
  - MO and OPTP Imaging both save to `TPOP_Data/<Month>/<Month_DD>`, so on a day both are used they append to the same `LiveProcess_YYYY-MM-DD.txt` (as they already share `ScanLog_YYYY-MM-DD.txt`); each session header names the program.
  - `ChartUpdater`: removed the per-update `print(f"Updating number box: ...")` (the number box is still filled); `_warned_missing` makes `Warning: Lockin device '...' is not connected for ...` print once per Realtime switch-on (reset in `toggle(True)`) instead of on every timer tick. Single-shot updates from the scan are unchanged.
  - ScanLog code and file are unchanged and separate from Live Process.
- Verification:
  - `OPTP_System/tests/test_v43_live_process_file.py MO_System/MO_system_iTC_v2.9.py` passes (startup text before the data folder, file equals terminal output and box, threads, 1000-line box cap, failed scan traceback, folder and date changes, unwritable folder, close on quit).
  - OPTP `tests/test_v42_live_process.py` run on v2.9 (temporary copy with the path changed; native Windows rendering) passes: ScanLog subtree unchanged; ScanLog and Live Process 426x412 each at 1661x973 and 451x463 at 1800x1100; title, read-only, 1000-line cap; startup, idle, helper-thread and stderr output; Realtime updates print nothing and the number box shows 2.5000e-06; the missing lock-in warning appears twice for 8 updates in 2 switch-ons; success/stop/error scans; all box updates on the GUI thread; streams restored on quit. Screenshot inspected.
  - `tests/test_rotary_coupling.py mo` run on v2.8 and v2.9 (temporary copy with the path changed): 20/20 on both.
  - Python compile and UI XML checks pass; CRLF kept. No real instruments were operated.

### v3.0 - New version copied from v2.9
- Date: 2026-11-18
- Change: copied MO_system_iTC_v2.9.py / .ui to MO_system_iTC_v3.0.py / .ui. Only the version strings differ: the .ui file the program loads, the window title "MO System v3.0", and application_version "3.0" in exported scan configurations. v2.9 is unchanged.

### v3.0 - Scan-point speed, v1.9 fixes and Clear Display ported from THz Emission v1.9
- Date: 2026-11-18
- Change: the scan-point changes and fixes of THz Emission v1.9 (see `THz_emission_system/THz_emission_dev_log.md`), adapted to this system after a read-only Codex audit, plus the Clear Display button.
- Details:
  - Stage2 and the rotaries: `move_active_stages()` calls the new `_move_unless_there(name, device, target, move, read)`. A target the same device object already reached in this scan is not read or moved again; the earlier read-back is reported. For a new target the system's existing check is kept: read, move only if more than 1e-4 away, read again. `_execute_scan_logic()` clears `_scan_axis_cache` at the start; a failed move or read leaves no entry; a reconnected device is checked again. Stage1 is unchanged (read, move if needed, read at every point). The initial positioning and the repeat-block return go through `move_active_stages()`. Stage2 is the Newport PM500: the helper gets `go_and_wait_abs('X', mm*1000, 10)` and `read_pos('X')/1000`. The Stage2 peak search at each temperature point (`get_TDS_peak_pos()`) moves Stage2 directly, so it first voids the cached Stage2 target.
  - Not ported: "Stage1 position from `move_to()`" - the Thorlabs drivers' `move_to()` returns None.
  - Lock-ins (block identical to THz v1.9): one `snap(1, 2)` per lock-in and point instead of `get_x()`, 50 ms, `get_y()`; a lock-in is read only when its 'active' box is ticked (before, a connected but unticked lock-in was read); with Lock-in 1 not active, Lock-in 2 waits its full `wait2` (before, it was read right after the move). A failed read stores NaN for that lock-in and the scan goes on.
  - Points not acquired are NaN: the four lock-in datasets are created with `fillvalue=np.nan`, and the four readings start as NaN at each point, so a lock-in not used, a failed read, and the points not reached after a stop are NaN instead of 0. A failed move now skips the acquisition of that point: the `continue` after "Skipping data acquisition ... due to movement error" had been commented out since the first committed version, so the lock-ins were read at a wrong position and stored under the planned one. Instead of a `continue` (which would also skip the end-of-trace TDS update), the acquisition region (lock-in reads, HDF5 writes, per-point signals, flush) is guarded by the move-success condition, and the end-of-trace display code after it runs for every point, so a trace whose last point failed is still shown, with the NaN. The failure branch checks the stop flag first, as THz.
  - Realtime off during a scan: `runScan()` unchecks both Realtime switches and stops their timers after the instrument check and before the worker starts (as OPTP and THz v1.9); they stay off after the scan.
  - Jog buttons off during a scan: `set_ControlsEnabledDuringScan()` also disables `QToolButton` widgets (the ten Jog buttons). Before, a jog was possible during a scan; with the target check above it would leave Stage2/a rotary away from the position the data assume.
  - Controls after a scan are enabled again only in the new slot `on_scan_thread_finished()`, connected to the worker's `QThread.finished` in `runScan()`; `on_scan_finished()` and `on_handle_scan_error()` no longer enable them, so Run, Jog and Realtime stay locked until the worker (including its end-of-scan AutoBlock) has ended.
  - Exit: after the exit confirmation the whole window is disabled; the new `stop_workers_for_exit(timeout_s=30)` requests stop on the scan thread and the temperature-stabilization thread (collected again on every pass, so one created after the exit began is stopped too) and processes events until both have ended; only then are the instruments closed and the program quits. After 30 s a dialog asks whether to keep waiting; No cancels the exit (the scan still stops at its next checkpoint). `exitApp()` no longer calls `stopscan()`; the Stop button is unchanged. Not covered: the title-bar close button, and the iTC display thread in `closeInstruments()` keeps its own wait.
  - FFT display (`update_TDS_FDS_chart()`): no spectrum for a trace with a NaN point (no interpolation across the gap) or with fewer than 3 points (1 point used to leave the old spectra, a complete 2-point trace made the FFT raise IndexError). The previous blue spectrum always moves to red; a trace without a spectrum leaves blue empty and prints why; red is emptied when the previous trace had none.
  - Clear Display: new `clearLockinDisplay` button first in the Scan-tab action row ([Clear Display][Screenshot][Imp. Conf.][Exp. Conf.], stretch 0,0,0,0,1; widget copied from THz v1.9), reset icon, enabled during scans. `clear_lockin_display()` clears the four lock-in X/Y scan traces and both Realtime traces; number boxes, the polar chart, TDS/FDS, HDF5 data and acquisition are not touched.
- Verification:
  - `OPTP_System/tests/test_v19_port_point_io.py mo` 42/42: all five modes acquire every point with Stage2/Rotary2 read (and moved) only at target changes, one SNAP? per point and lock-in, no 50 ms gap, controls back once on the GUI thread; stored X/Y equal the snapshot; constant targets are checked once per scan; repeat blocks with three coupled rotaries and a calibration table; a failed Rotary2 move gives NaN in all four datasets and the next point moves it again; a failed read-back leaves no cache entry; a Lock-in 1 read error gives NaN for its X/Y only; only Lock-in 2 used gives NaN for Lock-in 1 and full 30 ms waits; an unticked connected Lock-in 2 is not read; Realtime off and Jog disabled during a scan; a worker exception with a slow AutoBlock keeps the controls locked until the worker ended; exit during a 2.5 s move with a late stabilization thread closes the instruments only after both ended; cancelled exit; FFT and Clear Display rules; a replaced device is checked again; a scan plan rejected by the travel check inside the worker keeps Run and Jog locked while its slow AutoBlock still runs; the last point failing to move still gives as many trace updates as a clean scan, the last one containing the NaN (with a `continue` the last one was missing); the first point failing gives no error and the first trace contains the NaN. The Stage2 peak search voids the cached Stage2 target. Before the skip fix, the failed-move check found a reading stored at the failed point (the audit had missed that MO, like OPTP Imaging, had the `continue` commented out).
  - `tests/test_rotary_coupling.py mo <v3.0 path>` 20/20 (its fake lock-in gained `snap()`). `tests/test_v43_live_process_file.py` and `tests/test_v42_live_process.py` (temporary copy) pass on v3.0. Clear Display row rendered with the Windows platform: one row, in order, text and icon fit, no overlap.
  - Codex review of the finished port: Codex review of the finished port found one defect: a failed move ended the loop with `continue`, so a trace whose last point failed was never sent to the display (the fix described above, made in this version, THz Emission v1.9 and the other port); its test remarks (a plan rejected inside the worker, the last and the first point failing, SNAP? arguments) were added to the test. A further Codex round on the loop change found no defect.
  - Python compile and UI XML checks pass; CRLF kept. No real instruments were operated.

### v3.1 - Realtime lock-in display read in a background thread at the wait time; its interval follows the wait box; real intervals logged
- Date: 2026-11-19
- Main change: new version copied from v3.0 (`MO_system_iTC_v3.1.py` / `MO_system_iTC_v3.1.ui`, title and recipe version 3.1), with the Realtime change of THz Emission v2.0 (see THz_emission_dev_log.md for the cause and the details): the Realtime display (`realtimeDisp1/2`) reads its lock-in in a `RealtimeReader` thread at the wait time instead of a QTimer on the GUI thread, so other GUI work no longer delays or bunches the reads; the Realtime interval follows every change of the wait box, including the time constant and multiplier (before, only typing in the box did); every 50 intervals (at most every 10 s), at an interval change and at switch-off, Live Process shows the real intervals and read times (`Realtime realDisChart1 (lockin1): 50 intervals, min / median / max ... ms (set ... ms); read time ...`).
- Details:
  - `ChartUpdater` has no QTimer; `toggle()` starts/stops the reader; `update()` only adds a given reading (scan traces, Auto Zero, Realtime readings). The reader pauses at least 2 ms after every read (a GUI command waiting for the lock-in gets it), retries a failing lock-in 1 s after the end of the failed read, keeps at most 100 readings waiting for the GUI thread, and prints one warning per missing-lock-in or failing-read streak. Readings of an earlier switch-on, or taken before Auto Zero, are not shown (generation per reading); report medians use `statistics.median()`.
  - Wait boxes: `valueChanged` sets the Realtime interval, keyboard tracking off (typed value when the edit is finished; wheel, arrow keys and time constant / multiplier at once); the printed "Updated wait time" is the box value after its limit.
  - `runScan()` waits for a Realtime read in progress before the worker starts; `exitApp()` stops both readers before closing the instruments, and `aboutToQuit` (window close button) stops them before the Live Process mirror stops, so their last report reaches the LiveProcess file; `close_one()` clears the instrument reference before closing it (no read-failure warning when Close Instr. is pressed while the display runs).
  - The shared SR830 driver serializes `write()`, `query()` and `close()` with a lock per instrument address, shared by SR830 objects opened on the same address and also held by `open()` (also used by the earlier versions).
- Verification: `OPTP_System/tests/test_realtime_reader.py mo` 27/27 (on v3.0 the same test fails 15 of 27); `test_v19_port_point_io.py mo` with the path of 3.1 42/42 (its Realtime-before-a-scan scenario now uses 300 ms Realtime reads and requires the readers to have ended when `runScan()` returns); `test_rotary_coupling.py mo` (path of 3.1) 20/20; `test_v43_live_process_file.py` (path of 3.1) passes. The adapted tests still pass on v3.0. Agent reviews and a Codex review of the port found no high or medium defect in it; the findings in the shared reader and driver were fixed as listed in the THz Emission v2.0 entry. Python compile passes; CRLF kept. No real instruments were operated.

### Scan devices button: pressed effect like Run (MO v3.1, in place)
- Date: 2026-12-03
- Main change: the Scan devices button (`scanDevices`, Inst. Config. tab) of `MO_system_iTC_v3.1.ui` gets the property `mytype = clickable_button`, so the window style sheet's `*[mytype=clickable_button]:pressed` rule (orange background, inset border) shows while it is pressed, as for Run, Stop and Conn. Instr. The rule only styles the pressed state; the button looks and sizes as before otherwise. No code change.
- Verification: the GUI loaded offscreen (temporary settings and data); pressed, Scan devices shows the same colour as Run (RGB 245, 212, 145); not pressed, the same grey as before.

### v3.2 - Live Process on the main measurement page; tidier Scan tab (layout of THz Emission ThorlabsStage v1.1 / PIStage v2.1)
- Date: 2026-12-03
- Main change: new version copied from v3.1 (`MO_system_iTC_v3.2.py` / `MO_system_iTC_v3.2.ui`) with the main-window layout of THz Emission ThorlabsStage v1.1 / PIStage v2.1 (see `THz_emission_system/THz_emission_dev_log.md` for the reasons and the revisions). Only the .ui changes; the program code differs from v3.1 in the .ui file it loads and the recipe's application version "3.2" (only written, never compared, so recipes are still exchanged with v3.1). Window title "MO System v3.2". Settings and data folder are unchanged; v3.1 is unchanged.
- Details (the same .ui changes as THz Emission v1.1 / v2.1, written by the same script):
  - Live Process (`scanProgressGroup` with `scanProgressText`) moved from below ScanLog on the Inst. Config. & Log tab to below the six plots of the right-hand column, in a vertical splitter (`rightSplitter`: `plotsArea` with the six plots above, Live Process below; the divider can be dragged and Live Process collapsed), so it is visible on both tabs; 8 lines high (box at most 158 px, text 122 px). ScanLog alone fills its column on the second tab. The box itself (read-only, 1000-line limit, daily LiveProcess file) is unchanged.
  - Upper part of the right-hand column lowered so that Live Process gets 8 lines: polarisation chart (`polChart`) at most 150 px, Mercury iTC box (`groupBox`) at most 178 px, Temperature Scan box (`groupBox_2`, titled "Temperature Scan", was "GroupBox") at most 334 px (`T_list` 233 px).
  - Scan tab: Lockin 1/2 realtime charts (`realDisChart1/2`) 96 to 126 px high, Lockin 1/2 boxes at most 236 px; four blanks (`scanTabGap_1` ... `scanTabGap_4`) between the five rows of the Scan tab, row stretch `100,1,0,1,0,1,0,1,0`: a taller window gives its extra height to the Lockin row first, until the realtime charts reach 126 px, and the rest evenly to the four gaps; the other boxes keep their height.
  - Bottom edges of Rot3, General Config and Live Process level: bottom margin of the Scan tab page layout (`gridLayout_25`) 0 px, of the right-hand column (`verticalLayout_49`) 4 px (the tab frame below the page); Rot3 (`rotary3Group`) vertical size policy Maximum -> Preferred, so it fills its row like General Config.
  - Title 30 -> 18 pt, its layout margins removed. Scan progress readouts of Stage1, Stage2 and Rot1-3 (16 boxes, `stage1CurrScan` ... `rot3CurrPos`) read-only without arrow buttons, grey with a light border (new window style sheet rule `*[mytype="readout"]`, property `mytype = readout`), label above the box as before; the program still sets them, typing and the wheel no longer change them. The empty, unused "Tab 1" (`configTab1`) of the configuration tabs removed; "PM config" remains.
  - Minimum window size 1561 x 960 (v3.1: 1561 x 964); the size stored in the .ui 1661 x 973 -> 1661 x 993, so the window opens at 1661 x 993 (v3.1: 1661 x 973).
  - Heights in px when the window opens / at 1920 x 1032 (maximised on a 1920 x 1080 screen), v3.1 in brackets: realtime 117 / 126 (64 / 118); polarisation 150 / 150 (165 / 178); Lock-in X and Y 99 / 110-111 (129-130 / 139-140); time and frequency domain 149 / 165 (195 / 209); gaps between the Scan tab rows 8-9 / 15-16. At the minimum size the realtime charts are 96 px. Live Process 8 lines of about 105 / 130 characters on both tabs (v3.1: on the second tab).
  - `MO_system_iTC_v3.1.ui` has the widget names and structure of THz Emission ThorlabsStage v1.0, so the script ran unchanged; the same script writing an unchanged file reproduces it byte for byte. Diff to v3.1: 532 lines added, 250 removed, most of them re-indented blocks (Live Process and the six plots moved one level). CRLF kept.
- Verification: the real program with fake instruments (native Qt platform with the window kept off screen, so the sizes use the real fonts; temporary settings and data), loading its own `MO_system_iTC_v3.2.ui`: the heights above, and the bottom edges of Rot3, General Config and Live Process level when the window opens, at its minimum size and at 1920 x 1032. All 146 `self.ui` widget names the program uses exist in the new .ui (the other three, `findChildren`, `grab`, `setEnabled`, are window methods). `OPTP_System/tests/test_thz_main_live_process.py` checks the THz Emission layout only and was not run on this version; the existing tests were not run again, as only the layout changed and no widget name (user decision 2026-12-03). The test environment note of the THz Emission v1.1 / v2.1 entry (`PYQTGRAPH_QT_LIB=PySide6`) applies. No real instruments were operated.

### v3.3 - Lock-in LEDs, Rot3 on one line, square "..." button, Mercury iTC box on the plot columns, darker button outlines, Live Process without an empty line, F. Min / F. Max during a scan (from THz Emission ThorlabsStage v1.2 / v1.3)
- Date: 2026-12-05
- Main change: new version `MO_system_iTC_v3.3.py` / `MO_system_iTC_v3.3.ui`, copied from v3.2, with the user interface and display changes made on 2026-12-05 in THz Emission ThorlabsStage v1.2 and v1.3 (reasons, alternatives and measurements: `THz_emission_system/THz_emission_dev_log.md`, entries ThorlabsStage v1.2 and v1.3). No scan, instrument, data or file code changed. The window title is "MO System v3.3" and the recipe application version is "3.3" (only written, never compared). Settings and data folder are unchanged; v3.2 is unchanged.
- Details:
  - .ui. The ThorlabsStage v1.1 -> v1.3 changes were applied by a 3-way merge (`git merge-file`: this system's v3.2 .ui, ThorlabsStage v1.1 as the base, v1.3 as the other side). The conflicts were resolved by hand, and the result was then checked element by element. For every named widget, layout and spacer and each of its properties, position and parent:
    - where ThorlabsStage changed the value, the new .ui has ThorlabsStage's new value;
    - where ThorlabsStage left it alone, the new .ui keeps this system's own value.

    All 234 changes are in, and nothing else changed except what is listed below for this system. The changes:
    - Lock-in 1/2:
      - connection LEDs `Lockin1_connect` / `Lockin2_connect` (25 x 25 px) where the 'active' boxes were;
      - the 'active' boxes in the first column of the settings row, on the line of the Sensitivity box, under a spacer of the label height;
      - maximum widths: Sensitivity 99, TimeConst 76, Wait 50, readout 99, Auto Zero 80, Realtime 88 px;
      - both boxes with the same layout;
      - the height limits of the Lock-in boxes and of Live Process taken from their contents (`SetMaximumSize`), so the Scan tab also fits with PySide6 6.11;
      - Scan tab row stretch `1000,1,0,1,...`.
    - Mercury iTC box:
      - temperature display and heater bar at most 120 px wide; the display column and the settings share the width 3:5;
      - HeaterLim, HeaterSetPercent and Tolerance at most 60 px;
      - the fixed left margins of Auto PID and Go to T replaced by stretchable blanks.

      The box's minimum width falls from 408 to 355 px, so the iTC box and the Temperature Scan box can take the widths of the two plot columns below them.
    - General Config:
      - the "..." button is square, in the row of the save path box and as high as it;
      - Run / Stop / Exit sit at the bottom of their row, 36 px high, with their bottom edge level with Close Instr.
    - Rot3:
      - Step NO., Curr.NO and Curr. Pos. on one line, from the left to the right edge of the Cali. file box, with even gaps;
      - the three buttons 36 px high, 11 pt, of equal width across the same span.
    - Jog arrows of Stage1, Stage2 and Rot1-3 are 30 px wide, and the step box between them takes the rest of the row. Each jog row starts and ends with its Move to row (Rot1's jog row gets the Move to row's 12 px left margin).
  - .py: the same hunks as ThorlabsStage v1.1 -> v1.3, 68-71 changed lines, applied by a script in which every anchor had to match exactly once:
    - `ButtonEdgeStyle` (QProxyStyle): with the Windows 11 style, push and tool buttons get a darker grey outline (#A0A0A0; disabled #D0D0D0) drawn over the style's faint one. Sizes, hover and the style sheet's orange pressed / checked look are unchanged. It is installed in `moSys.__init__()` only when the style is `windows11`.
    - Lock-in LEDs: off at start; on in `connect_lockin()` once the lock-in has answered *IDN?; off in `closeInstruments()` through `close_one(..., 'LockinN_connect')`.
    - "..." button: width = height of the path box (`setFixedWidth(dataSavePath.sizeHint().height())`), so it is square with PySide6 6.10 too.
    - Live Process: `append_console_text()` holds the last line break back until more text comes, so the box no longer ends in an empty line. The terminal and the LiveProcess file get the text as before.
    - F. Min / F. Max stay enabled during a scan.
      - They only set the x range of the spectrum plot (`update_fds_chart_dispRange()`, GUI thread); the scan never reads them (checked in this file).
      - They are added to the controls `set_ControlsEnabledDuringScan()` keeps enabled.
      - The children of those controls are skipped by the disabling loop. Otherwise a spin box's own QLineEdit is disabled and the box takes no typing.
  - Merge, MO only:
    - MO's Rot2 readout block lists its properties in another order (from the 2026-12-03 layout script), so one merge hunk landed on the wrong widget: the grey read-only readout style on `rotary2StepNO`, an input box.
    - A format-only change (`QAbstractSpinBox::ButtonSymbols::NoButtons` on `Rot2CurrScan`) was also missed.
    - The element check found both, and both were fixed.
  - Sizes (PySide6 6.11):
    - Stored and opened at 1661 x 994. ThorlabsStage's 993 -> 994 is MO's minimum height too.
    - Minimum 1557 x 994 (v3.2: 1610 x 994). With PySide6 6.10, the minimum is 1508 x 960.
- Verification (opto_test, PySide6 6.11; native Qt platform with the window off screen; no hardware; temporary settings and data):
  - With the path of v3.3, v3.2 in brackets:
    - `test_thz_v13_layout.py` 25/25 (4/25)
    - `test_thz_lockin_leds.py` 19/19 (0/1)
    - `test_thz_main_live_process.py` 17/18 (14/18). The remaining check is the one-line Rot3 row, which this THz test only knows for THz versions; not changed.
    - `test_realtime_reader.py mo` 27/27 (27/27). One run gave 26/27 while five tests ran at once: the timing check of a GUI lock-in command during back-to-back reads waited 343 ms. Alone it gave 27/27 twice.
    - `test_rotary_coupling.py mo` 20/20 (20/20)
    - `test_v19_port_point_io.py mo` 42/42 (42/42)
    - `test_v43_live_process_file.py` passes (passes)
  - A scratch probe passes 21/21, the same checks as for OPTP v4.7.
  - Python compile passes; CRLF kept; the .ui parses and loads.
  - Not checked: real instruments (the LEDs still have to be seen with the SR830s connected), opening and saving the .ui in Designer.

### v3.4 - Notification e-mail at the end of each scan (Notify tab, from THz Emission ThorlabsStage v1.4)
- Date: 2026-12-20
- Main change: `MO_system_iTC_v3.4.py` and `MO_system_iTC_v3.4.ui` were copied from `MO_system_iTC_v3.3.py` and `MO_system_iTC_v3.3.ui`. The window title is "MO System v3.4" and the recipe application version is "3.4".
- Details:
  - Inst. Config. & Log now has these configuration tabs in order — PM config, Notify. Tick the box above the LED, select a Sender and enter the Recipient. The LED lights when the recipient is valid and a real background login succeeds without sending mail. Config. Mail copies the setup command. Update refreshes the account list and checks the selection again.
  - While enabled, each scan sends its own ScanLog block once in the background when it finishes, stops, aborts or ends in error. The subject gives the result, mode and start time. Live Process and the ScanLog record the outcome.
  - QSettings remembers the tick, sender and recipient under `MO_System/Notification`. Only the organization in `NOTIFY_SETTINGS` differs in the copied Notification code. This version has no `scan_storage_core` import, so the mail import follows `scan_data_core` before `inst_tools`.
  - The shared `func_cores/sys_com_core.py` is unchanged. See the ThorlabsStage v1.4 notification entry in `THz_emission_system/THz_emission_dev_log.md` for the mail implementation.
  - The 224-line page is identical to v1.4, including `configTab3`, `notifyGrid`, `activeNotify`, `notifyLed`, `notifyLabel_from`, `notifySender`, `notifyLabel_to`, `notifyRecipient`, `notifyButtons`, `notifyConfigNew`, `notifyUpdate` and `notifyVSpacer`.
- Checked (opto_test, PySide6 6.11.0, temporary INI settings and data, v3.3 rerun in parentheses):
  - `python OPTP_System/tests/test_thz_notify.py MO_System/MO_system_iTC_v3.4.py` 29/29 on the native Windows platform (real fonts) and 29/29 with `QT_QPA_PLATFORM=offscreen`. A first native run while the workstation was locked gave 28/29, as did ThorlabsStage v1.4 then: Windows refuses clipboard access to every program in a locked session, so only the Config. Mail clipboard check failed; run this test with the session unlocked (v3.3 has no Notify tab).
  - `python func_cores/sys_com_core.py --selftest` 21/21.
  - `python OPTP_System/tests/test_thz_lockin_leds.py MO_System/MO_system_iTC_v3.4.py` 19/19 (19/19)
  - `python OPTP_System/tests/test_thz_main_live_process.py MO_System/MO_system_iTC_v3.4.py` 17/18 (17/18). The THz test recognizes the one-line Rot3 labels only for THz versions.
  - `python OPTP_System/tests/test_thz_v13_layout.py MO_System/MO_system_iTC_v3.4.py` 25/25 (25/25)
  - `python OPTP_System/tests/test_realtime_reader.py mo MO_System/MO_system_iTC_v3.4.py` 27/27 (27/27)
  - `python OPTP_System/tests/test_rotary_coupling.py mo MO_System/MO_system_iTC_v3.4.py` 20/20 (20/20)
  - `python OPTP_System/tests/test_v19_port_point_io.py mo MO_System/MO_system_iTC_v3.4.py` 42/42 (42/42)
  - `python OPTP_System/tests/test_v43_live_process_file.py MO_System/MO_system_iTC_v3.4.py` 10/10 (10/10)
  - A temporary probe script (not kept) repeated the 21 layout checks from the earlier entries and passed 21/21 (v3.3 also passed 21/21).
  - A native Windows screenshot of the Notify tab matched ThorlabsStage v1.4's layout, with the tick box above the LED, the Sender and Recipient rows aligned and both buttons fully visible.
  - `python -m py_compile MO_System/MO_system_iTC_v3.4.py` passed as part of the four-file run (passed). Both UIs loaded.
  - A script confirmed that the changes match the ThorlabsStage v1.3 to v1.4 changes with the adaptations above, the Notify page XML is byte-identical to v1.4's, both UI files parse and CRLF line endings are preserved.
- Not checked: a real login or a real mail from this version. The notification tests used fakes with no network. No real instruments were operated. The live Ethernet test was skipped.

### v3.5 - Queue Conf., Ref. Block, Scan Queue box, status bar strip, Pass channel and Record settings on Inst. Config., inactive instruments greyed, negative rotary steps (from THz Emission PIStage v2.4 - v2.7)
- Date: 2026-12-25
- Main change: `MO_system_iTC_v3.5.py` and `MO_system_iTC_v3.5.ui`, copied from v3.4, with the changes THz Emission PIStage made in v2.4 - v2.7 on 2026-12-24/25, adapted to this system (user request 2026-12-25). Reasons, alternatives and review rounds: `THz_emission_system/THz_emission_dev_log.md`, entries "PIStage v2.4" to "PIStage v2.7". The window title is "MO System v3.5" and the recipe application version "3.5". Settings (`MO_System`) and the data folder (`TPOP_Data/`) are unchanged; v3.4 is unchanged.
  - **Queue Conf.** runs several saved scan configurations one after another, without a person: every file is validated first, an order window sets the order, and the queue stops at the first scan that does not end cleanly.
  - **Ref. Block**, saved in a recipe, measures a scan with the beam blocked (background reference); one queue can mix such scans with normal ones.
  - A **Scan Queue** box below the ScanLog; the **Block/Pass** button without the beam LED (pressed = Pass); a **status bar strip** with the queue position, each scanning axis's point of its total, the beam state and the time; Save Name and the save path as read-only readouts.
  - The flip mount Pass channel and Record's settle time and averages are on Inst. Config. > PM config; an instrument box whose 'active' box is unticked is greyed; the rotary step boxes take negative steps.
- Details:
  - .ui by a 3-way merge (`git merge-file`: the v3.5 copy, PIStage v2.3 as the base, PIStage v2.7 as the other side). The one conflict, the window title, kept MO's.
    - Element check of the result, for each of the 496 named widgets, layouts and spacers (class, parent, grid position, every property): all 136 facts that PIStage changed have PIStage's new value; every other fact keeps MO's own value.
    - The new elements (`queueScanConfig`, `fmRefBlock`, `queueGroup`, `queueList`, `pmLabel_settle`, `pmLabel_avg`, `fmLabel_pass`) equal PIStage v2.7's; `FM_Indicate` is gone. 312 lines added and 166 removed, as in PIStage without its title line.
  - .py: the PIStage v2.3 -> v2.7 hunks applied by a script, 41 exact replacements, each anchor found once. The new methods are copied from PIStage v2.7: `queue_scan_configs`, `ask_queue_order`, `_queue_order_dialog`, `_move_queue_entry`, `show_scan_queue`, `mark_scan_queue`, `refresh_scan_status`, `update_inactive_dimming`, `scan_elapsed_text`, `scan_status_totals` (MO version), `start_next_queued_scan`, `stop_scan_queue`, `count_nan_points`, `on_run_clicked`. A line comparison with PIStage's change set (difflib, as multisets, system strings aside) shows only the adaptations below.
  - MO adaptations (deviations from PIStage v2.7):
    1. Ref. Block at both of MO's Pass points. MO passes the beam after each temperature point's soak (before the 1D_THz Stage2 peak search) and, without a temperature scan, right before the data file; PIStage has one Pass point. Ref. Block blocks instead at both, and a failure aborts the scan at either.
    2. No folder rule in `runScan`. MO's `runScan` never calls `setup_data_folder`; the folder is set once at start-up. So all queued scans already write into one folder, also after midnight, and PIStage's hunk (queued scans 2..N skip `setup_data_folder`) was left out. The queue docstring says so.
    3. Status bar totals by MO's planner. Stage totals as `generate_position_sequence` makes them (segments with step 0 or NO 0 skipped, one point when none is left). The rotaries combine as `build_pol_states` combines them in `_execute_scan_logic`:
       - 1D_POL and POL_2D always pair the angles (`pol_policy`), even when Rot. couple reads Independent, so "Pol k/N" uses the common count; PIStage's rule would show the product (4 instead of 2 for 2 x 2);
       - with a calibration table, Rot2's count (Rot1 / Rot3 follow the table, whatever their own boxes say);
       - Independent multiplies every rotary with more than one state, ticked or not, as the planner does.
       The strip names Stage1, Stage2 (MO's THz delay line), Rot1-3 and Pol.
    4. Comments that name versions: a recipe without `fmRefBlock` is one "saved before v3.5"; leaving the field out when off keeps v3.4 loading the file. `check_instruments_ready` keeps MO's return annotation.
  - Unchanged MO logic: the scan steps and loop order, the beam order (Block before each temperature point, Pass after its soak), the 1D_THz Stage2 peak search, the failure policy (a failed point is skipped and stays NaN), the data layout (`lockin1_X` ... with shape Stage1 x rep x Stage2 x rep x pol x rep) and the file names. With no queue and Ref. Block off, a Run behaves as in v3.4 (checked: flip mount moves, datasets, folder). New in each data file, only with AutoBlock on: `beam_blocked` (int8 scalar, 1 = Ref. Block, 0 = the beam passed).
  - The NaN stop rule fits MO's layout: `build_scan_iterator` covers every Stage1 x Stage2 x pol index in all five modes and `decode_scan_indices` maps them one to one onto the datasets. A clean scan therefore leaves no NaN in an active lock-in's X, and a NaN means a failed move or read.
  - Readers of MO data files in the repo: only tests (`test_rotary_coupling`, `test_v19_port_point_io`), which read datasets by name. `beam_blocked` is additive, and MO files already hold scalar datasets (`iPos1`, `pump_power_W`). `Polarization_fit` reads its own calibration files.
  - Negative steps: MO's own `generate_position_sequence` skips only step 0 or NO 0, and the travel check resolves every planned rotary target (`resolve_target`: a full turn wraps, other travels refuse targets outside). `rotary1Step` / `rotary2Step` / `rotary3Step` take -99.99 .. 99.99 with 3 decimals and are 52 px wide (48 before).
  - Window (PySide6 6.11, native platform, window off screen):
    - opening size 1661 x 994, unchanged; minimum 1557 x 994 -> 1515 x 994 (PIStage v2.7: 1509);
    - the Flip Mount and Power Meter rows are pixel-identical to PIStage v2.7 at the opening size, the minimum size and 1920 x 1032;
    - at the opening size the left columns are 399 px wide (414 in v3.4) and the right column 30 px wider (plots 775 -> 805 px), as in PIStage v2.7. At 1920 x 1032 only the Flip Mount and Power Meter row items and the three step boxes moved (9 named widgets);
    - no label or button text is clipped on either tab at the three sizes. Every spin box and line edit of the Scan tab at its longest value: nothing fits worse than in v3.4; Record settle / average (28 px in v3.4, 600 and 1000 cut) are 268 px wide.
  - Found, NOT changed:
    1. Browse ("...") shows the chosen folder, but the data still go to the start-up folder: `customize_data_save_path` does not set `dataSave_path` (PIStage also sets it and `is_custom_save_path`). Older than v3.5.
    2. With Ref. Block in 1D_THz with a temperature scan, the Stage2 TDS peak search runs with the beam blocked, as PIStage's Stage1 peak tracking does under Ref. Block. If the peak cannot be found without the beam, `iPos2` moves to the maximum of the blocked-beam signal (within +/-0.1 mm) and keeps that value after the scan.
    3. In Independent mode an unticked rotary with a step and Step NO > 1 still multiplies the polarization points: the shared `build_pol_states` uses the 'active' boxes only when coupled. Each point is then measured that many times without a move. The strip counts these points too.
    4. 1D_POL and POL_2D pair the ticked rotaries, which then need the same number of states: a filter (1 state) with a plate (4 states) runs only with the filter unticked, or in THz_Scan / 1D_THz / 2D_THz with Independent.
    5. `iRot1` and `iRot2` stop at 99.99 deg (Qt's default maximum; PIStage 1000), so a start angle of 135 deg cannot be entered.
    6. Power Meter row: the 'active' box's column takes the width that `pmSettle` / `pmAvgNO` left, so the blank between the box and the LED is about 39 px at the opening size (15 px in v3.4) and 97 px at 1920 x 1032 (33 px in v3.4); the LED no longer sits under the Flip Mount row's LED. The same pixels as PIStage v2.7.
    7. The Block/Pass button passes on press in MO v3.5 (and PIStage from v2.5), while OPTP, OPTP Imaging and ThorlabsStage up to v1.4 block on press.
    8. As in PIStage v2.4 - v2.6: a failed Block before a temperature change only warns; the Curr.NO boxes of Rot1 / Rot3 show `pol_idx % len` when several rotaries step independently; `setup_dataFile_Name` sets the Save Name box from the scan thread; closing the window with X between queued scans ends the queue without a line or a mail; the queue-stop mail on Exit can be cut off; a scan's "Notification mail sent" note can land in the next queued scan's block; Manu. Cali. clamps Rotary2 targets outside the table (`np.interp`).
    9. Tests: `test_scan_config.py` (pinned to MO v2.7) imports a recipe with the other Pass channel and patches only `QMessageBox.warning`, so on v3.5 it waits for ever on the new Pass channel message. `test_thz_queue.py` reads the strip during queued scan 1 right after the fourth recorded move; under load the queued Pass signal can still be pending (11 of 67 variant runs of the MO copy; `test_mo_queue.py` waits for it).
- Verification (opto_test, PySide6 6.11; native Qt platform with the window off screen; no hardware; temporary settings and data; the mail functions stubbed, no account file read, no mail sent):
  - New `OPTP_System/tests/test_mo_queue.py`, adapted from `test_thz_queue.py`. It runs the real scan worker with fakes of MO's instruments: a Thorlabs Stage1, a Newport PM500 Stage2 in um as the swept THz delay line, the rotaries, a lock-in, the flip mount and a Mercury iTC. 104/104 on v3.5.
    - On v3.4: 5/61. Every new check fails; the five passes are behaviour v3.4 already has (a Run without AutoBlock, the square "...", the title, settings disabled during a scan, a same-channel import).
    - MO-specific checks: Ref. Block at the temperature Pass point (flip mount 2,1,2,1,2 for a normal two-point temperature scan, 2,2,2,2,2 for a Ref. Block one; `beam_blocked` 0,0,1,1); Stage2 sweeping each file from its own `iPos2`; a plain Run as in v3.4 (datasets, flip mount, folder); "Pol k/N" against the pol numbers of real scans: 4 (Independent 2 x 2), 2 (1D_POL with Independent), 3 (a calibration table with Rot2 at 3 states and Rot1's own boxes at 5), 12 (Independent with an unticked Rot3 of 3 states).
  - 67 line-removal variants of v3.5, one new line or condition each; every one fails its own check:
    - queue: data file list 102/104, stop at a scan's end 99/104, stop on a scan error 102/104, Stop 101/104, Exit 103/104, timer for the next scan 56/103, 1.1 s gap 103/104, natural sort 96/104, AutoBlock agreement 100/104, Pass channel agreement 101/104;
    - readiness of every file 102/104, readiness from the file 102/104, readiness before `runScan` 95/104, mail of a stop between scans 102/104, end-of-queue line 103/104, controls kept between scans 103/104, next scan held during a dialog 103/104, second queue refused 103/104, "after" 102/104, controls back after a stop between scans 78/104;
    - a `setup_data_folder` call added to `runScan` (the folder guard) 102/104;
    - beam history: confirmed move 103/104, move that does not arrive 103/104, flag of a failed end Block 103/104, queue stop on it 103/104, "beam NOT blocked" 103/104;
    - Ref. Block at the Pass point without temperature 100/104, at the temperature Pass point 102/104, `beam_blocked` 99/104, old recipes 36/61, field left out when off 103/104, AutoBlock rule in the queue 102/104, Run handler 100/104, Run confirmation 102/104, Run refusal 103/104, no question before a refusal 103/104, ScanLog header 103/104;
    - order window: chosen order 103/104, Up/Down 102/104; Scan Queue filled 99/104, running mark 103/104; Block/Pass: pressed = Pass (move) 103/104, (display) 103/104, unknown after a failed read 103/104, unknown between positions 103/104;
    - strip: point numbers 99/104, totals 99/104, points reset per scan 103/104, one-second timer 103/104, beam state 99/104, last scan time 103/104, refresh with the queue marks 103/104, pol number from the scan 100/104, Pol instead of rotary numbers 99/104, 1D_POL / POL_2D pairing 103/104, calibration Rot2 count 103/104, Independent counting unticked rotaries 103/104;
    - save boxes as high as the line edit 103/104, refresh at start-up 103/104, timer stop 103/104;
    - dimming after a configuration 103/104, on a box change 102/104, at start-up 103/104, re-polish 103/104, the style rule removed from a copy of the .ui 103/104, Pass channel message 103/104, Temperature Scan mapped to ScanT 103/104.
    - 14 of them were run again after two test fixes (a bounded wait for the queued Pass signal; Rot1's own boxes at 5 states in the calibration case, without which the calibration variant failed nothing); the numbers above are from the final test, except "timer for the next scan" (first run).
  - Existing tests, v3.4 and then v3.5. Tests pinned to an older MO version ran through a temporary wrapper that substitutes the path in memory and stubs the mail functions; the test files are unchanged:
    - `test_rotary_coupling mo` 20/20 and 20/20; `test_realtime_reader mo` 27/27 and 27/27; `test_v19_port_point_io mo` 42/42 and 42/42;
    - `test_thz_lockin_leds` 19/19 and 19/19; `test_thz_v13_layout` 25/25 and 25/25; `test_thz_main_live_process` 17/18 and 17/18 (the one-line Rot3 check knows only THz versions, as for v3.4); `test_v43_live_process_file` 10/10 and 10/10;
    - `test_thz_notify` 28/29 and 28/29: only the Config. Mail clipboard check, because the workstation was locked (Windows then refuses clipboard access to every program, see the v3.4 entry); not re-run unlocked;
    - `test_pump_power mo` (pinned to v2.5; data folder redirected before the GUI is built) 57/57 and 57/57; `test_ui_screenshot mo` (v2.7) 12/12 and 12/12; `test_lockin_controls mo` (v2.7) 33/34 and 33/34, the same check failing ("formal scan saves both post-offset X channels and unmodified Y");
    - `test_scan_config mo` (v2.7): 5 checks pass on both, then both stop at the test's line 128 (`ChartUpdater.timer`, removed in MO v3.1). On v3.5 only with `QMessageBox.information` answered by the wrapper (Found, NOT changed 9);
    - `test_system_sync mo` (v2.5): 28/28 on v3.4. On v3.5, 3 checks pass, "widget FM_Indicate present" fails, and the test stops at its line 138 (`ui.FM_Indicate`): the beam LED was removed and the Block/Pass button reversed on purpose (PIStage v2.5);
    - not run: `test_scan_failures` and `test_scanlog` (they load only OPTP); `test_v43_itc_ethernet` (it connects to the real Mercury iTC address and lists the VISA resources).
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader; all 161 `self.ui` names the program uses exist in the .ui.
  - Not checked: real instruments (a queue with the real flip mount, Ref. Block with real temperature points, the PM500 during a queue, the 1D_THz peak search under Ref. Block); opening and saving the .ui in Designer; a second Qt version; an independent review of the port.

### MO v3.5 - review fixes (in place)
- Date: 2026-12-25
- Main change: a read-only Codex review of the v3.5 port (and of the THz Emission ThorlabsStage port) found the points below. They were fixed in place in `MO_system_iTC_v3.5.py` and `MO_system_iTC_v3.5.ui`; the version is unchanged.
- Details:
  - F1, a failed flip mount move shows the beam state as unknown. Before, the Block/Pass button and the strip kept the last confirmed state, for example "Pass" after a Block at the end of a scan that did not arrive. `set_flipmount_blocked` now calls a nested `unknown()` after a failed move or a move that does not arrive:
    - `_fm_blocked_since = None`, so Record waits its full settle time;
    - from the scan thread `fm_block_led(None)` (`ScanThread.fm_block_led` is now `Signal(object)`), without a thread `show_flipmount_state(None)`: the button shows "Block / Pass" and the strip "Beam ?".
  - F2, a data file never overwrites an existing one: when `<name>.h5` exists, `_2`, `_3` ... are added. A queue keeps its folder after midnight, where the time of day can repeat.
  - F7, the Queue Conf. tooltip says one scan per file (with temperature points, one data file per point) and that the order is chosen in the order window.
  - Status strip numbering of multi-segment stage scans. MO's step numbers restart in every segment, so the strip showed 1/5 2/5 3/5 1/5 2/5 for Stage2 1 um x 3 then 2 um x 2. The worker now also sends `stage1_point` and `stage2_point` (index + 1), and `update_curr_stepNOs` uses them for the strip's Stage1 / Stage2 and the `_NO` keys for the rest. The Curr.NO boxes are unchanged.
  - Not applied to MO: F3, the strip's polarization total of PIStage; the MO strip already follows MO's planner (v3.5 entry, adaptation 3).
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail):
  - `test_mo_queue.py` 110/110 on v3.5 (six new checks), 5/64 on v3.4. New checks, on the real code paths:
    - a failed move without a scan (the position cannot be read back) shows unknown, not the last confirmed BLOCKED;
    - a real scan whose Block at the end does not arrive: the scan thread sends False then None, and the button and the strip show unknown instead of PASS;
    - a data file name that exists already goes to `_2`; the old file is kept and the ScanLog names `fixed_name_2.h5`;
    - the tooltip text;
    - a real two-segment Stage2 scan read after every point: the strip counts 1/5 .. 5/5, Curr.NO shows 1, 2, 3, 1, 2.
  - The 1.1 s gap is checked on its own. "Two short scans with the same extra info keep two files" no longer proves it, because F2 alone keeps the names apart. The new check measures the time from the end of scan 1's thread to the start of scan 2 (1.12 s) and requires the two file names to differ in their seconds, without `_2`.
  - Variants (`__file__` kept, source changed in memory):
    - v3.5 as reported before the review, .py and .ui: 105/110, only the five fix checks fail;
    - the two `stage*_point` lines removed: 109/110 (the strip shows 1/5 2/5 3/5 1/5 2/5);
    - F1's two `unknown()` calls removed 108/110; F2's loop removed 109/110; the .ui from before the tooltip fix 109/110;
    - the 1.1 s gap set to 0: 109/110. The gap check fails (0.07 s) while F2 still keeps both files.
  - With the path of v3.5 after the fixes: `test_v19_port_point_io mo` 42/42, `test_rotary_coupling mo` 20/20, `test_pump_power mo` 57/57.
  - Not checked: real instruments; the other existing tests after these fixes.
- Found, NOT changed (Codex review):
  - Stop does not interrupt the Stage2 TDS peak search (inherited from v3.4); the beam can stay open for the rest of the search.
  - A queue that fails before its first worker starts does not block the beam.
  - A failed PM500 connection can pass the readiness check (older than v3.5).
  - Queue validation accepts ScanT on with activeiTC off; the worker then runs one scan at the current temperature.
  - Failed moves are not counted as NaN points when no lock-in is active.
  - The ScanLog header can name Independent for 1D_POL / POL_2D, which always pair the angles (inherited).
  - `Stage2_ch` is enabled again after a scan (older than v3.5).
  - The Power Meter row gap; to be fixed in the next version's layout round.

### MO v3.5 - second review fixes (in place)
- Date: 2026-12-25
- Main change: two more fixes from the Codex review of THz Emission PIStage v2.8, whose v2.4-v2.7 code MO v3.5 shares (R1 and R5 of the PIStage v2.8 entry in `THz_emission_system/THz_emission_dev_log.md`).
- Details:
  - R1: the data file is created with h5py mode 'x' and gets `_2`, `_3` ... while the name exists; it is printed and logged after it was created. The check-then-'w' of the first fix could still truncate a file another program instance wrote in between.
  - R5: the beam state and Record's settle timestamp are reset when the flip mount is closed, when a connect fails (its LED also goes off; it stayed lit when the read after a good connect failed), and when a move is asked without a mount.
- Verification (opto_test; native platform, window off screen; no hardware; temporary settings and data; no mail): `test_mo_queue.py` 110/110 on v3.5 after these fixes.

### v3.6 - review follow-ups: a failed Block aborts the scan, Stop ends the Stage2 peak search, no peak search with Ref. Block, an unticked rotary adds no points, the Lock-in readings during a scan; darker inactive grey
- Date: 2026-12-25
- Main change: created from v3.5 (the port with its review fixes).
  - The user found the left half of the Scan tab crowded. Two layout variants of it were made for review in Qt Designer: A, compact tables; B, Setup | Live tabs. The user kept the original layout, so the variants, their command-line switch and their dimming were removed again before any commit.
  - The user then asked for the remaining review findings to be fixed as suggested. As in THz Emission PIStage v2.8 / ThorlabsStage v1.6 (their dev log, "review follow-ups"):
    1. A Block that fails before a temperature change, or for Record, aborts the scan. The end Block still runs, and a queue stops. MO calls Record at two places, after a temperature point's soak and before the data file of a scan without temperature points; both abort.
    2. Independent rotaries: an unticked rotary keeps its start angle and adds no points. Before, the states left in its boxes repeated every point at the same angle.
    3. During a scan the Lock-in reading boxes show the scan's readings.
  - MO's own:
    4. Stop ends the 1D_THz Stage2 peak search at once (Codex finding 1 of the v3.5 review, not changed there). The search moves Stage2 over 201 points with the beam passing; at 1 s per point Stop waited about 200 s.
    5. A Ref. Block scan runs no Stage2 peak search (item 2 of the v3.5 entry's "Found").
  - As PIStage v2.8, the inactive grey is #808080 (was #A0A0A0). The Flip Mount / Power Meter rows leave no empty patch at wide windows: the check box and LED keep their width and the buttons share the rest (the 97 px gap at 1920 x 1032 found by the v3.5 port).
- Details:
  - The aborts and the reading boxes work as in PIStage v2.8.
  - The unticked rotary:
    - MO's planner call in `_execute_scan_logic` gets NO = 0 for an unticked rotary;
    - MO's own `scan_status_totals` multiplies, in Independent, only the ticked rotaries with more than one state;
    - 1D_POL / POL_2D, coupled mode and the calibration table are unchanged;
    - `func_cores/scan_func_core.py` was not changed.
  - Stop during the search: `get_TDS_peak_pos(thread)` checks `_check_scan_stop` before every move and every read, and returns `{'stopped': True}`.
    - The caller leaves the temperature loop, so the end Block follows at once.
    - No data file is written for that point.
    - The search voided the cached Stage2 target at its start, as before.
  - Ref. Block in 1D_THz with a temperature list: the search is skipped, and iPos2 keeps the recipe's value. A ScanLog line "Stage2 peak tracking: off (Ref. Block: the beam is blocked)" is written at the first temperature point. Before, the search ran under the blocked beam and moved iPos2 to the maximum of that signal (within ±0.1 mm), which stayed after the scan.
  - From the Codex review of these follow-ups:
    - a Stop pressed while the mount moves to Block before a temperature change ends the scan before the ramp;
    - the search's settle wait (Lock-in 1 Wait, up to seconds per point) is `_sleep_unless_stopped`, so a Stop during a move ends it at once;
    - a Stop during the last of the 201 reads discards the result. Before, the found peak was applied, the data file created and the stages moved before the Stop was seen;
    - the reading boxes take the scan's readings only while a scan runs (`_scanning`), so `test_v19_port_point_io`'s Clear Display check, which calls the slot outside a scan, still holds.
  - This reverses an older choice inherited from OPTP v3.x: "AutoBlock block failure still warns and continues, as requested", for the Block before a temperature change. The user's answer for TEST 3 now asks for the abort.
  - The variants removed: `UI_FILE`, the switch and the `dimWith` dimming; `update_inactive_dimming` is as in v3.5. `MO_system_iTC_v3.6_A.ui` / `_B.ui` and `OPTP_System/tests/test_layout_variants.py` were deleted. They had been made the same night and never committed.
  - Against v3.5, the `.py` differs in the follow-ups and the version strings only. The `.ui` differs in the title, the grey and the two rows (10 lines).
- Verification (opto_test; native platform, window off screen; no hardware; temporary settings and data; no mail; `SYS_COM_MAIL_DIR` pointed at an empty folder):
  - `test_mo_queue.py` 121/121 on v3.6, now its default.
  - New section 9, 11 checks:
    - a temperature Run whose Block before the change does not arrive: no setpoint sent to the iTC, no file, flip mount 2, 2;
    - a queue of two Record recipes whose Record Block does not arrive: no file, the queue stops at 1/2 with the reason;
    - a temperature point after which the mount is found passing and Record's Block does not arrive: no Pass, no file, flip mount 2, 2, 2;
    - Stop pressed at the 5th read of the peak search: 5 of 201 reads, all with the beam passing, flip mount 2, 1, 2, no file, "Scan stopped by user";
    - Ref. Block in 1D_THz: no search, logged (201 reads without Ref. Block);
    - an unticked Rotary3 with 2 states: 2 polarization states in the data file, 10 reads, the strip Rot2 k/2;
    - the reading boxes;
    - Stop pressed while the mount moves to Block before a temperature change: no setpoint, no file;
    - Stop at the last of the 201 reads: no peak applied or logged, no file;
    - Stop during a search move with a 3 s settle wait: the end Block follows in under 1.5 s (3.0 s before);
    - both lock-ins used and Lock-in 1's last read failing: 'nan' and '1.0000e+00'; the slot called outside a scan leaves both boxes.
  - Changed: `pol_status` now expects 4 polarization states, not 12, for an unticked Rotary3 with 3 states.
  - Each fix reverted on its own in memory (nothing written) fails its own checks:
    - the abort before a temperature change;
    - Record's abort, at both call sites together and at each alone;
    - the planner call;
    - the strip;
    - the peak-search caller (the stop is ignored and a file written, and the Ref. Block scan searches);
    - the search's stop checks (201 reads);
    - the reading boxes;
    - the Stop check after the Block before a temperature change (the setpoint is sent);
    - the interruptible settle wait (3.0 s);
    - the check after the last read (the peak applied, a file written);
    - the `_scanning` condition.
  - With the path of v3.6: `test_rotary_coupling mo` 20/20, `test_realtime_reader mo` 27/27, `test_v19_port_point_io mo` 42/42 (41/42 before the `_scanning` condition), `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_v43_live_process_file` all checks passed, `test_thz_notify` 29/29.
  - Python compile passes; CRLF kept.
  - Codex review of the follow-ups in the four systems (read-only, single engine by the user's order), 8 findings:
    - fixed: the Stop check after the Block before a temperature change; the search's interruptible settle wait and its check after the last read;
    - NOT changed (for the user):
      1. An unticked rotary's repeat box (Rot1 / Rot2 Rep.) still multiplies the polarization repeats. An unticked stage's repeat box does the same for its sweeps, and may be used on purpose; the follow-up concerned the step boxes.
      2. A data file saves every rotary's step array, but neither the active rotaries nor the rotation mode. The file alone does not say which rotary moved. It never did: coupled mode and the calibration table differ from the step arrays too. The ScanLog header lists the active rotaries and the mode.
      3. After a stopped search, Stage2's Curr. Pos. box keeps the value from before the search. The search's moves never updated it, also when the search ran to its end.
      4. MO's search does not show its readings (charts and reading box); it never did.
- Not checked: real instruments (the PM500 during a stopped search); `test_pump_power` and `test_ui_screenshot` on v3.6; opening and saving the `.ui` in Designer.

### MO v3.5 / v3.6 - fixes from the OPTP review (in place)
- Date: 2026-12-25
- Main change: the read-only Codex review of OPTP v4.9 found two more defects in code MO shares (the same fixes as THz Emission PIStage v2.8, ThorlabsStage v1.5 / v1.6 and OPTP v4.9 / v5.0); fixed in place in v3.5 and v3.6.
- Details:
  - The data file creation retried after any `OSError` whose path existed, which could loop without end on a file HDF5 created but could not initialize, so that the scan never reached its end Block. Now only `FileExistsError` is retried, at most 999 times; any other error ends the scan as before.
  - A queue that stops before its first scan ran left the beam as the alignment left it. This was Codex finding 2 of the MO v3.5 review, listed above as not changed. With AutoBlock on, `block_if_queue_never_ran()` now blocks it there, confirmed by reading back, and the queue's stop line (ScanLog and mail) ends with "; the beam was blocked" or "; the beam could NOT be blocked".
  - The `queue_scan_configs` docstring: one scan per configuration, one data file per temperature point.
- Verification (opto_test; native platform, window off screen; no hardware; temporary settings and data; no mail): `test_mo_queue.py` 110/110 on v3.5 and on v3.6 (before the follow-ups above). The first-scan Block is checked in `test_thz_queue.py` (PIStage, ThorlabsStage); `test_mo_queue.py` has no check of it yet.

### MO v3.6 - the folder chosen with "..." is used (in place)
- Date: 2026-12-25
- Main change: the save folder chosen with "..." (Browse) is now where the program saves. Before, Browse only showed the folder in the save path box, and the data files, the ScanLog, the Live Process file and the Exp. Conf. suggestion stayed in the date folder set at start-up. This was "Found, NOT changed" 1 of the v3.5 entry and is older than v3.5. Fixed in place in `MO_system_iTC_v3.6.py`; the version is unchanged.
- Details:
  - `customize_data_save_path` now also sets `self.dataSave_path`, as OPTP v5.0, THz Emission PIStage v2.8 and ThorlabsStage v1.6 do. What reads it follows the chosen folder from then on:
    - the data files;
    - the ScanLog file (`ScanLog_<date>.txt`; its path is still fixed when a scan starts);
    - the Live Process file: from the next printed line, a new file with a session header in the chosen folder;
    - the Exp. Conf. suggestion, and the folder where Imp. Conf. and Queue Conf. open.
  - The screenshot still goes beside the latest data file when there is one (unchanged, as in OPTP). A screenshot taken between Browse and the next scan therefore lands in the earlier data file's folder; before the session's first data file it goes to the chosen folder.
  - "..." cannot be pressed during a scan or between queued scans (it is disabled like the other buttons), so a scan or a queue never changes folder midway. Cancel keeps the folder. The choice is not saved: after a restart the date folder is used again.
  - Not ported: OPTP's `is_custom_save_path` and its new date folder at each scan start. MO still sets the date folder once, at start-up, so a session running past midnight keeps writing into the start-up day's folder, as before. (The v2.9 entry's "the new day folder set by a scan" describes OPTP; MO has no such step.)
  - Unchanged: the Browse dialog opens in the home folder; the path keeps the forward slashes the dialog returns (the ScanLog's "Save folder" line shows `C:/...`).
- Verification (opto_test; native platform with the window off screen; no hardware; temporary settings and data; no mail; `SYS_COM_MAIL_DIR` pointed at an empty folder):
  - `test_mo_queue.py`, new scenario `browse` (6 checks, through the real "..." button with the dialog replaced): the box and the save path show the chosen folder; a printed line goes to the Live Process file there; Exp. Conf. suggests a file there; a queue of two scans writes both data files and the ScanLog ("Queue scan 1/2", "Queue scan 2/2", "Save folder") there, nothing in the earlier folder, and no new date folder; the screenshot after the queue lands beside its last data file there; a cancelled Browse keeps the folder and the next Run's file goes there.
  - 127/127 on v3.6 (three runs). With the new line removed in memory: 121/127, exactly the six new checks fail.
  - Existing tests on the fixed v3.6, the same counts as before: `test_realtime_reader mo` 27/27, `test_rotary_coupling mo` 20/20, `test_v19_port_point_io mo` 42/42, `test_v43_live_process_file` 10/10, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_thz_notify` 29/29. Nothing written into `TPOP_Data`.
  - Codex review (read-only): no defect in the fix; the queue docstring, which still said "the save folder set at start-up", was corrected. Found, NOT changed (older than this fix; OPTP shares 2): a screenshot taken during a temperature scan's stabilization after a Browse can replace the previous scan's PNG (OPTP clears `fullFilePath` at scan start); a chosen folder that disappears or becomes unwritable is noticed only when the scan writes; a queue whose first recipe cannot be applied writes its stop line into the previous scan's ScanLog; the new scenarios expect one ScanLog and would fail on a queue across midnight.
- Not checked: choosing a folder on the lab PC (another drive, a network folder) with real instruments.

### MO v3.6 - the Live Process file is no longer held open (in place)
- Date: 2026-12-27
- Main change (as THz Emission PIStage v3.0, same day): `LiveProcess_YYYY-MM-DD.txt` is opened and closed at each write, as the ScanLog file. Before, it stayed open from the first write until the program quit, so Windows refused to move it, and zip tools that refuse other writers (7-Zip without its -ssw switch) could not read it, while the program ran. The user found this on THz Emission PIStage v3.0 after LNO TEST 2.
- Details (the function was byte-identical to PIStage v3.0 and is again after the change):
  - `write_console_file` appends with `with open(path, 'a')`. `close_console_file` and `_console_file` are removed; `stop_console_mirror` no longer closes a file.
  - A session header is written when the data folder or the day changes (as before), and also when the file is new or empty, so after the file was moved away the next write starts a new file there with a header.
  - A failed write (also while another program holds the file) drops that text and gives one warning per file until a write succeeds; the next write tries again. Before, after a failed write the file was not tried again until the folder or the day changed.
  - Cost: 0.38 ms per write, against 0.01 ms with the file kept open (4000 writes on the lab PC).
- Verification (opto_test; no hardware; temporary settings and data; no mail; `SYS_COM_MAIL_DIR` pointed at an empty folder):
  - New `OPTP_System/tests/test_live_process_release.py MO_System/MO_system_iTC_v3.6.py`: all 3 checks pass (the file opens as 7-Zip opens it and can be moved while the program runs; after the move the next print starts a new file with a session header; a print while another handle holds the file gives one warning, and the next print goes in). On v3.5 it fails at the first check with Windows error 32 (sharing violation).
  - `test_v43_live_process_file` (its quit check now reads `_console_file` with `getattr`): all checks pass. `test_mo_queue` 127/127 on the native platform with the window off screen. `test_thz_notify` 29/29 with `QT_QPA_PLATFORM=offscreen`; on the native platform 28/29, only its clipboard check failed, as on the other four systems in the same run (Windows refused clipboard access; see the earlier locked-session notes).
  - Python compile passes; CRLF kept; no whitespace errors.
- Not checked: Explorer's "Compressed (zipped) folder" and 7-Zip themselves (the test opens the file the way 7-Zip does); real instruments.

### v3.7 - the queue waits for Run, Del. Queue, soak after pass, lock-in settings in recipes, phase arrows, Settings box; beam-safety fixes for unattended queues (from THz Emission PIStage v2.9 / v3.0)
- Date: 2026-12-27
- Main change: `MO_system_iTC_v3.7.py` and `MO_system_iTC_v3.7.ui`, copied from v3.6, with the changes THz Emission PIStage made in v2.9 and v3.0, adapted to MO (user request 2026-12-27: port them to the four systems, each as a new version). Reasons, alternatives and review rounds of the reference: `THz_emission_system/THz_emission_dev_log.md`, entries "PIStage v2.9" and "PIStage v3.0". The window title is "MO System v3.7" and the recipe application version "3.7". Settings (`MO_System`) and the data folder (`TPOP_Data/`) are unchanged; v3.6 is unchanged.
  - From PIStage v2.9:
    1. Queue Conf. no longer starts the queue at once: it waits for Run.
    2. Del. Queue in the Scan Queue box deletes a waiting queue, or clears the list of an ended one.
    3. Soak after pass (s) on Inst. Config. > PM config (0 .. 3600 s, default 0): with AutoBlock on, the scan waits this long after the beam pass.
    4. The PM config / Notify tabs sit in a group box titled "Settings".
    5. Recipes carry the lock-in settings (sensitivity, time constant, phase).
    6. The Phase boxes have arrows of 1 deg that apply and read back at once.
  - From PIStage v3.0, the seven beam-safety fixes for unattended queues:
    1. A queue whose first scan cannot start blocks the beam with the AutoBlock and Pass channel of its files, not of the window.
    2. The window's X goes through Exit.
    3. A rejected scan plan is reported after the end Block.
    4. Stop (or Exit) confirmed while the flip mount opens ends the scan before the data file and any stage move.
    5. A queue that stops before any scan of the session writes its stop line to the day's ScanLog file.
    6. One queue timer: the timer between two queued scans can no longer start the next scan of a later queue early.
    7. The scan plan and the travel are checked before the Pass and the soak (MO: also before the 1D_THz Stage2 peak search).
- Details:
  - .ui by a 3-way merge (`git merge-file`: the v3.7 copy, PIStage v2.8 as the base, PIStage v3.0 as the other side). The one conflict, the window title, kept MO's.
    - The change set equals PIStage v2.8 -> v2.9 line by line (26 hunks, difflib), apart from the title: Del. Queue (`queueButtonRow`, `queueButtonGap`, `deleteQueue`), `fmLabel_soak` / `beamSoak`, the group box `configGroup` / `configGroupLayout` around `configTabs`, the phase boxes and the Auto Zero / Realtime widths, the Imp. Conf. / Exp. Conf. tooltips. 144 lines added and 15 removed without whitespace (the tab subtree is indented by one level).
    - The Rotary3 default serial that PIStage v2.8 - v3.0 got in place (27005004) did not come over: MO keeps 27255894.
  - .py by the same 3-way merge (PIStage v2.8 -> v3.0). The Live Process file change of v3.0 merged without a conflict, as MO v3.6 already has it byte for byte. Seven conflicts, resolved by hand:
    - the .ui name; MO's recipe format `MO.scan_config` and version 3.7; MO's comments on old recipes ("so MO v3.6 still loads the file", "saved before v3.7");
    - MO's queue docstring (all queued scans write to the folder in use when the queue starts; MO's `runScan` sets no folder);
    - the scan logic (adaptations 1 - 3 below).
    - A line comparison with PIStage's change set (difflib, net added and removed lines, version tags normalised) shows only the Live Process hunk (already in MO), the per-system strings and the adaptations below. Comments that name a version say v3.7 where PIStage says v2.9 or v3.0.
  - MO adaptations (deviations from PIStage v2.9 / v3.0):
    1. **Item 7 at MO's two Pass points.** MO let the beam through at two places: after a temperature point's sample soak (inside the temperature branch, before the 1D_THz Stage2 peak search), and without a temperature scan right before the data file. PIStage has one. The plan block (read the boxes, check the repetitions, the position sequences, the polarization plan, the travel check) moved from after the data file to right after the temperature change and soak, and the two identical Pass blocks are now one, after the plan. Order per temperature point: Block, ramp, stabilization, sample soak (as before), plan, Record, Pass (or Ref. Block's Block), soak after pass, Stop check, 1D_THz peak search (as before, only with a temperature list), data file, datasets, scan. Without a temperature scan: plan, Record, Pass, soak, Stop check, data file. The beam is switched at the same moments as in v3.6.
    2. **The Stage2 plan follows the peak search.** The search changes iPos2 after the Pass, so the plan made before the Pass has the iPos2 from before the search. When the search finds a peak, the worker now sets iPos2 to it (within the iPos2 box's range, as the box keeps it: `setValue` clamps to 0 .. 220 mm) and makes the Stage2 positions again from it. Only the positions depend on iPos2; the step and count lists do not. The Stage2 travel is not checked again: the PM500 driver has no `travel_limits`, so the travel check has never covered Stage2.
       - Found while testing this: v3.6 read iPos2 from the box right after sending the peak to it through a queued signal (`tds_peak_update`). With the fake instruments (no latency) the scan then ran around the old iPos2 (10.000, 10.001, 10.002 mm, and `iPos2` = 10.0 in the data file) while the box showed the peak (9.949 mm). On the real instruments it depends on thread timing. v3.7 takes the peak from the search result, so the scan and the data file use it.
       - The user confirmed on 2026-12-27 that this stays: after a successful search, Stage2 starts at the peak found.
    3. **The soak comes before the peak search.** At a temperature point in 1D_THz the soak follows the Pass and comes before the Stage2 peak search, so the search finds the peak of the settled sample. `wait_beam_soak`'s docstring says so. The `.ui` tooltip is PIStage's ("before the data file and the first point"), still true.
    4. The `on_handle_scan_error` comment, which said that the worker blocks the beam after this signal (true for a rejected plan up to v3.6), now says that v3.7 sends it after the end-of-scan Block. PIStage v3.0 kept the old comment.
  - Item 7, waits with the beam passing in MO (checked as asked):
    - The 1D_THz Stage2 peak search (201 moves and reads) needs the beam and runs after the Pass, as before. A rejected plan no longer lets the beam through, soaks or searches: it is found before the Pass.
    - The temperature ramp, the stabilization and the sample soak (WaitSamStable) run with the beam blocked (AutoBlock blocks before each temperature change); Record measures with the beam blocked; the soak after pass is the only new wait with the beam passing.
    - As in PIStage (v3.0 round 1, NOT changed 2): the plan is now made before Record's or Ref. Block's Block. Without a temperature scan, a beam left passing after the alignment passes a few ms longer (PIStage measured 4 - 8 ms from Run to the Pass on fakes; MO's plan code is the same and was not timed). With a temperature scan the beam is already blocked before the ramp.
    - A temperature scan still ramps to its first point before the plan is checked (beam blocked during it), as in PIStage.
  - Layout (PySide6 6.11, windows11 style, native platform, window off screen). The phase arrows widened the left half in PIStage v2.9 first; its fix (phase boxes Ignored with a minimum of 94 px, Auto Zero 72 px and Realtime 62 px fixed) is in the merged `.ui`, and MO's numbers are PIStage's:

    | | v3.6 | v3.7 |
    | --- | --- | --- |
    | Scan page size hint | 826 px | 784 px |
    | left half (tab area) / plots at the opening size 1661 x 994 | 832 / 805 px | 819 / 818 px |
    | at the minimum size 1515 x 994 | 790 / 701 px | 790 / 701 px |
    | at 1920 x 1032 | 948 / 948 px | 948 / 948 px |
    | reading box at 1661 / 1515 px (needs 77) | 96 / 79 | 94 (Lock-in 2: 93) / 79 |
    | phase box, its edit field (needs 51) | 64 / 60 | 94 / 52 |
    | Auto Zero / Realtime (their texts need 70 / 62) | 80 / 88 | 72 / 62 |
    | window minimum | 1515 x 994 | 1515 x 994 |

    - Of 257 named visible widgets of the Scan tab, only the six Lock-in row widgets (`phase1/2`, `autoZero1/2`, `realtimeDisp1/2`) changed at the minimum size and at 1920 x 1032. At the opening size 226 moved because the left half is 13 px narrower and the plots 13 px wider, as in PIStage v2.9.
    - Screenshots of the Scan tab's Lock-in rows and of the Inst. Config. & Log tab (Settings box, Soak after pass, Del. Queue) were checked by eye.
  - Shared tests that fail on v3.7 because of the intended changes were not edited (the user's rule for this port); each passes with a minimal, backwards-compatible change, tested on a temporary copy (the coordinating session has the exact text):
    - `test_mo_queue.py`: press Run after Queue Conf. when the program has `queue_waiting` (as `test_thz_queue.py` since PIStage v2.9); its fake lock-in answers the SR830 settings commands that v3.7 sends; the rejected scan 2 of the 'error' scenario leaves no data file when the program has `plan_error` (as `test_thz_queue.py` since v3.0). The copy gives 127/127 on v3.7 and on v3.6.
    - `test_v19_port_point_io.py` (section 7b, rejected plan): wait for the slow end Block (`in_block`) instead of the error, which v3.7 reports after it (as `test_thz_v19_point_io.py` since v3.0). The original gives 41/42 on v3.7 (only that check: the error came after the Block, when the worker had ended) and 42/42 on v3.6; the copy gives 42/42 on both.
- Verification (opto_test, PySide6 6.11; native Qt platform with the window off screen; no hardware; temporary settings and data; `SYS_COM_MAIL_DIR` pointed at an empty folder, no mail):
  - New `OPTP_System/tests/test_mo_v37.py`, from `test_thz_v29.py` and `test_thz_v30.py` with MO's fakes (a Thorlabs Stage1, the PM500 Stage2 in um with its axis recorded, a lock-in with the SR830 settings, the `snap()` arguments the driver takes and the peak search's read, the flip mount, a Mercury iTC): 75/75 on v3.7. On v3.6 it gives 8/54: the passes are behaviour v3.6 already has (title, version, `self.ui` names, no soak line without a soak, the wait box from the recipe, an inactive lock-in untouched, typing a phase without Enter); every new check fails, among them the queue starting at Queue Conf., a plan outside the travel after the Pass with a data file, the temperature plan after the Pass and 201 search reads, Stop during the Pass followed by a data file, a queue that never ran blocking with the window's channel, the X closing the window, and the scan after the peak search at the old iPos2.
    - MO-specific checks: the soak before the Stage2 peak search (Pass, soak, search, data file; the first search read 2 s after the Pass) and Stop during it (no search read, no data file); a plan outside the travel at a temperature point (Block, setpoint, end Block; no Pass, no soak, no search read, no data file); after the search, Stage2 moves to 9.949, 9.950, 9.951 mm and the three points are read there, the box and the data file's `iPos2` say 9.949 (only PM500 axis X).
  - 40 in-memory mutants of v3.7 (`__file__` kept, one fix reverted each), run with the final test, each fail their own checks:
    - v2.9 items: no soak call (5 checks), no lock-in apply (9), no phase arrow apply (1), Stop keeping a waiting queue (1), the soak always written (2), no soak default for old recipes (the exports fail: 32/51), Run ignoring the waiting queue (27), no lock-in export (1), no readback comparison (1), the stopped queue's timer starting a waiting queue (1), Run without the instrument check (2), Run without validating again (2), the readback dialog (1), phase tolerance 0.011 deg (1), phase decimals unchecked (1), the Run status message (1), the disconnected lock-in not named (1), the lock-in settings before the Pass channel note (1);
    - v3.0 items: the window keeping its Pass channel (2), the window's AutoBlock deciding (1), the files' channel not used (2), a mount read before the protective Block (1), no close filter (1), the filter asking in every state (the first check fails, then nested exits recurse until the process ends), no 'asking' state (1), No keeping 'asking' (1), no 'stopping' state (1), no 'quitting' state (1), the plan error emitted before the Block (1), no Stop check after the Pass (3), no ScanLog path without a scan (2), the ScanLog path set only once (1), a new timer per scan as in v3.6 (1), Del. Queue keeping a pending start (2), Run keeping a pending start (1), Stop logging before the stop flag (1), Exit logging before the stop flag (2);
    - MO: no Stage2 plan after the peak search (1), only iPos2 set again (1), the soak after the peak search (2).
  - Existing tests with the path of v3.7: `test_rotary_coupling mo` 20/20, `test_realtime_reader mo` 27/27, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_v43_live_process_file` all checks, `test_live_process_release` all 3 checks; `test_v19_port_point_io mo` 41/42 and the `test_mo_queue.py` copy 127/127 (above).
    - `test_thz_main_live_process` 17/18 on v3.7 and on v3.6: the one-line Rot3 check knows only THz versions, as since v3.4.
    - `test_thz_notify` 28/29 on v3.7 and on v3.6, only its clipboard check: the workstation was locked during the run (LogonUI was running), and Windows then refuses clipboard access to every program. 29/29 on v3.7 with `QT_QPA_PLATFORM=offscreen`.
    - Not run: `test_pump_power` and `test_scanlog` (not to be run here); `test_v43_itc_ethernet` (it connects to the real Mercury iTC address).
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader; all 158 `self.ui` names the program uses exist in the .ui.
- Codex review, round 1 (read-only, static; 16 findings). It found the port complete and the `.ui` identical to PIStage's change apart from the title. Fixed:
  - 10. The peak-search check accepted a scan that went back to the old Stage2 positions after the first move: it now checks every Stage2 move and the position of each read (a mutant setting only iPos2 again passed it before).
  - 11. The temperature rejection check now requires Block, setpoint, end Block in that order.
  - 12. The wait box check started at the recipe's value; it now starts at 300 ms.
  - 13. The queue checks now require no lock-in command before Run, and look at the commands after Run.
  - 14. The fakes: the PM500 records its axis (checked: X), the peak comes from the Stage2 position, `snap()` takes only the driver's arguments, the Mercury fake returns True as the driver.
  - 15. The changes the shared tests need (above).
  - 16 (second half). The `on_handle_scan_error` comment (adaptation 4).
- Codex review, round 1, NOT changed:
  1. With AutoBlock off, a Stop during the plan is seen at the first point, after the data file and the move to the start: the new check sits in the AutoBlock branch, as in PIStage v3.0; v3.6 also created the file and moved first (no beam is switched with AutoBlock off).
  2. The plan before Record's or Ref. Block's Block (PIStage v3.0 round 1, NOT changed 2; above).
  3. The next temperature point's search and plan read iPos2 from the box, which the previous point's search set through a queued signal. The ramp, the stabilization and the sample soak lie between them (seconds to minutes), and changing where the search starts would change MO's own search logic. `wait_beam_soak` and the iPos2 range are read from the scan thread, as the other boxes there.
  4. An exception while a data file's datasets are written leaves the file open until the next scan (inherited; PIStage v3.0 round 1, NOT changed 5).
  5. A screenshot taken during the soak, before the new data file exists, can replace the previous scan's PNG (inherited; v3.6 "folder chosen with ..." entry, Found NOT changed). The soak makes this window longer.
  6. Two lock-ins at the same address with different recipe settings: the second overwrites the first after its readback (the same in PIStage).
  7. Run validates the queued recipes as they were read at Queue Conf.; a recipe edited on disk while the queue waits is not read again (the calibration file is). The same in PIStage.
  8. Exit can go on while the Mercury iTC realtime updater sleeps a long interval (inherited; PIStage v3.0 round 1, NOT changed 3).
  9. A stage connection's nested wait lets the connection go on after a confirmed Exit (inherited; PIStage v3.0 round 1, NOT changed 4).
  16 (first half). The Live Process line "Applied new TDS peak position ... to iPos1" (and its comment) names iPos1 for iPos2; MO's own text from before v3.7.
  - Round 1 changed no program logic (one comment), so no second round was run.
- Found, NOT changed (as in PIStage v2.9 / v3.0, inherited here):
  1. The status strip shows no position for a waiting queue; the Scan Queue box and the status bar message show it.
  2. A recipe's lock-in settings are applied without asking.
  3. After Run's retry (a dialog open at Run) and a failed second Run, the queue title says "started" while the queue waits (display only).
  4. An X followed by the Exit button before the deferred question has run (0 ms) gives two questions; not reachable by hand.
  5. A start angle outside the travel with Manu. Cali. (coupled targets inside it): the positioning move fails and is ignored, as before.
- Not checked: real instruments (SR830 settings commands and readback, the soak and the Stop with the real flip mount, the PM500 during a peak search after the soak, the window's X with the real Windows title bar); opening and saving the `.ui` in Designer; a second Qt version; `test_ui_screenshot mo` and `test_scan_config mo` (pinned to MO v2.7).
