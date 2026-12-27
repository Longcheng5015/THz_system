# THz Emission System Development Change Log

This document records the overall development and debugging history for the THz emission system project, including version updates, bug fixes, and major functional changes.

## Version history

### v1.0
- Date: 2026-09-15
- Main change: created the THz emission system test code as a copy of the OPTP system v2.8 baseline.
- Details:
  - copied `OPTP_System/OPTP_system_iTC_v2.8.py` to `THz_emission_system/THz_emission_system_iTC_v1.0.py`,
  - copied `OPTP_System/OPTP_iTC_main_v2.8.ui` to `THz_emission_system/THz_emission_system_iTC_v1.0.ui`,
  - copied the supporting files needed to run standalone: `proj_tools.py`, `mo_icon.png`, `mo_icon.ico`, `.vscode/settings.json`,
  - updated the UI loading path in the Python file to point to `THz_emission_system_iTC_v1.0.ui`,
  - measurement logic and UI layout are otherwise identical to OPTP v2.8; shared modules under `inst_libs/` and `func_cores/` are still imported from the repository root,
  - changed the data saving folder from `OPTP_Data` to `THz_emission_Data` (created next to the system folder, under the repository root),
  - updated the main window title to the THz emission system name (done manually in the .ui file),
  - pending: replacement of the Stage1 related parameters for the THz emission setup.

### v1.0 - Stage1 replaced by PI N-565.360 / E-861
- Date: 2026-09-15
- Main change: replaced the Thorlabs BBD202 stage1 with the PI N-565.360 high-precision linear stage driven by an E-861 PiezoWalk controller.
- Details:
  - installed PIPython 2.9.0.4 (from the `PI_C-990_CD1\PIPython\PIPython.zip` product CD) plus its `pyusb`/`pyserial` dependencies into the `opto_test` conda environment (`C:\Users\Longch\.conda\envs\opto_test`, Python 3.13.13) used to run the measurement code; it drives the already-installed `C:\ProgramData\PI\GCSTranslator\PI_GCS2_DLL_x64.dll`,
  - added `inst_libs/physik_E861.py` with a `LinearStage` class exposing the same API as `thorlabs_LinearStage_BBD202.LinearStage` (`move_to`, `move_by`, `position`, `home_with_guard`, `stop`, `get_velocity`, `set_velocity`, `is_homed`, `close`), so the scan logic is unchanged,
  - the class connects over USB by controller serial, verifies the GCS axis, reports the loaded stage type and travel limits, switches the servo on, references the axis only when it is not referenced yet, rejects targets outside the travel range, and serializes all GCS I/O with a lock because the GUI thread reads positions while the scan thread moves,
  - in `THz_emission_system_iTC_v1.0.py`: imported the PI class as `PILinearStage` alongside the Thorlabs one (stage2 still uses BBD202), and changed the stage1 connection block to `PILinearStage("0119001337", axis="1", servo_on=True, reference_if_needed=True)`,
  - verified against the real hardware (read-only): E-861 firmware 7.2.0, axis '1' = N-565.360, referenced, travel -26 .. +26 mm, velocity 5 mm/s, acceleration 50 mm/s^2,
  - narrowed the stage1 spin boxes in the .ui to the PI travel range: `stage1SetPos`, `stage1CurrPos` and `stage1JogStep` now run -26 .. +26 mm, and `iPos1` runs -26 .. +26 mm with default 0 (it previously had no minimum and defaulted to 110); `stage1Step1~3` are in um and were left unchanged,
  - verified the edited .ui still loads through QUiLoader with the expected ranges.
  - added `inst_libs/test_pi_stage.py`, a standalone check of the E-861 driver: read-only by default, `--move` also exercises reference + relative/absolute moves + the travel-limit guard, `--force-ref` forces a new FRF reference move.
  - motion test passed on the real stage: relative +0.1 mm, relative -0.2 mm and an absolute move back to the start all read back exactly on target, and a target beyond the travel range is rejected before any GCS command is sent.
  - set the Lock-in1 VISA address to `GPIB0::3::INSTR` (was `GPIB0::2::INSTR` inherited from OPTP); confirmed by a VISA scan that the only GPIB device present is `GPIB0::3::INSTR` = Stanford_Research_Systems,SR830,s/n21725,ver1.01. Lock-in2 is not connected yet; its address was moved to the free `GPIB0::6::INSTR` so it cannot collide with Lock-in1 when it is added later.

### v1.1 - Verified stage1 arrival before lock-in reading
- Date: 2026-09-15
- Main change: created v1.1 from v1.0 and made the Stage1 (PI N-565.360 / E-861) arrival explicit, after stage1 moves during a scan looked suspiciously fast.
- Details:
  - copied `THz_emission_system_iTC_v1.0.py` to `THz_emission_system_iTC_v1.1.py` and `THz_emission_system_iTC_v1.0.ui` to `THz_emission_system_iTC_v1.1.ui`, and pointed the UI loading path in the new file to `THz_emission_system_iTC_v1.1.ui`,
  - investigation result: the scan thread is strictly serial (`move_active_stages()` -> `stage1.move_to()` -> `time.sleep(wait1)` -> `lockin1.get_x()`), so the lock-in can never be read before `move_to()` returns; the weak point was that `move_to()` could return before the axis had actually arrived,
  - root cause 1: `pipython.pitools.waitontarget()` starts polling qONT immediately after MOV, and the controller can still report the *previous* move's on-target flag for a few milliseconds, so the wait loop exits at once and the move looks instantaneous,
  - root cause 2: on-target is judged by the controller's settling-window parameter, which can be wider than the scan step, so ONT alone does not prove the axis is within the step resolution of the target,
  - `inst_libs/physik_E861.py`: `move_to()` now sleeps `move_predelay_s` (default 0.05 s) before `waitontarget()` to skip the stale-ONT window, and afterwards polls qPOS until `|qPOS - target| <= on_target_tolerance_mm` (default 0.001 mm), raising `RuntimeError` if the axis is still off target after `settle_timeout_ms` (default 1000 ms); it returns the verified position. All three values are constructor parameters, and `move_to`/`move_by` accept a per-call `tolerance_mm`,
  - `THz_emission_system_iTC_v1.1.py`: restored the `continue` in the scan loop's movement-error branch (it was commented out), so a failed or unverified move no longer writes a lock-in point at that scan index; a stop-flag check was added to that branch because the loop otherwise only checks the flag at its end, which would make the scan unstoppable if the stage kept failing,
  - verified with a simulated controller that reproduces the stale-ONT race: the patched `move_to()` returns only after the fake axis really arrives (133 ms instead of immediately), and a stuck axis raises `RuntimeError` after ~1.1 s instead of hanging for the full move timeout,
  - verified `THz_emission_system_iTC_v1.1.ui` still loads through QUiLoader with the PI travel range (-26 .. +26 mm),
  - note: `inst_libs/physik_E861.py` is shared, and `THz_emission_system_iTC_v1.0.py` is the only other importer, so v1.0 also gets the stricter arrival check,
  - not yet verified on the real hardware; on the setup, compare the target with the `Move successful! Actual positions:` log line, and lower `on_target_tolerance_mm` if the scan step is smaller than 1 um.

### v1.1 - Rotation stage 27005114 assigned to Rotary2
- Date: 2026-09-15
- Main change: pointed Rotary2 at the rotation stage actually installed on the THz emission setup.
- Details:
  - in `THz_emission_system_iTC_v1.1.py`, the Rotary2 controller serial was changed from `27255894` (inherited from the OPTP setup) to `27005114`,
  - the serial was first put on Rotary1 and then moved to Rotary2: the polarization scan logic treats Rotary2 as the master axis (the polar chart plots `rotary2_pos`, and the manual calibration path interpolates Rotary1/Rotary3 from Rotary2), so the single rotation stage of the THz setup belongs on Rotary2,
  - Rotary1 was set back to its OPTP serial `27004364` and Rotary3 is still `27255894` ch 2; neither stage exists on the THz emission setup, so both are meant to stay unchecked,
  - known limitation, not fixed here: `build_pol_states()` is called with `polarization_policy='coupled'` ([:1791]), which requires Rotary1, Rotary2 and Rotary3 to have the *same* number of states and ignores the active checkboxes. Scanning Rotary2 alone therefore aborts before the first data point unless the manual calibration path is used or the policy is switched to `'independent'` for POL_1D,
  - not yet verified against the hardware: connect with `activeRot2` checked and confirm homing and position readout, and check whether the `rot2SetPos` / `rot2CurrPos` / `rot2JogStep` ranges in the .ui match the travel of the new stage.

### v1.1 - Rotary connections use the guarded temp-object pattern
- Date: 2026-09-15
- Main change: Rotary1/2/3 now follow the same "temp object, release and reset to None on failure" connection pattern as Stage1/Stage2.
- Details:
  - before: the rotary blocks assigned `self.rotaryX = RotaryStage(...)` first and called `home(60000)` afterwards inside the same `try`. If the constructor succeeded but homing failed, the exception was caught and only printed, leaving `self.rotaryX` holding a live but un-homed object,
  - consequence of the old behaviour: `check_instruments_ready()` saw a non-None attribute and reported the stage as ready, and `move_active_stages()` then sent `move_to()` commands to a stage that had never been referenced,
  - after: each block builds `rotaryX_temp`, homes it, and only then assigns `self.rotaryX = rotaryX_temp`; the `except` branch closes the temp object (errors during close are swallowed), sets `self.rotaryX = None` and prints the failure, so a half-initialised rotary can no longer be mistaken for a connected one,
  - this mirrors the Stage1 (PI) and Stage2 (BBD202) blocks, which already used this pattern,
  - only the connection blocks were touched; the serials, homing timeout, poll interval, LED updates and print messages are unchanged,
  - verified by syntax check; the failure branch itself is not runtime-tested because it needs the real controllers.

### v1.2 - Created from v1.1, scan-mode tooltip aligned with the real modes
- Date: 2026-09-15
- Main change: opened v1.2 as the next development version and corrected the `scanMode` combobox tooltip, which still described the OPTP scan modes.
- Details:
  - copied `THz_emission_system_iTC_v1.1.py` / `.ui` to `THz_emission_system_iTC_v1.2.py` / `.ui`, pointed the UI loading path at `THz_emission_system_iTC_v1.2.ui` and added the v1.2 line to the version history block,
  - the tooltip of the `scanMode` `QComboBox` in the .ui (not in the .py) was inherited from OPTP and still used the OPTP naming: `'TDS_Scan'`, `'1D_TDS'`, `'2D_TDS'`, plus a `'1D_POL'` entry that has never existed in this system,
  - renamed all five `TDS` occurrences to `THz`, deleted the `'1D_POL'` entry, and reordered the remaining four to match `_init_scanMode_combobox()`: `THz_Scan`, `1D_THz`, `POL_1D`, `2D_THz`,
  - corrected `'1D_THz'` from "here stage1 beam act as pump" to "here stage2 beam act as pump". Verified against the code rather than the old comment: in `1D_THz` the TDS chart is fed with `stage2_pos_sequence` and stage1 is held at the THz peak by the peak-tracking routine, so stage2 is the swept pump delay line,
  - `'POL_1D'` was likewise rewritten to the description used in the Python docstring ("polarization dependent scan at specific delay point, here stage2 beam act as pump") instead of the OPTP wording "scan polarization at each 1D position",
  - the `_init_scanMode_combobox()` docstring in the .py was already correct and was left untouched; the tooltip now matches it word for word,
  - verified by loading the .ui through QUiLoader and reading `scanMode.toolTip()` back: four modes, correct names, no `TDS` string left anywhere in the file.

### v1.2 - 2D_THz scan order: stage1 made the innermost axis
- Date: 2026-09-15
- Main change: in `2D_THz`, one full stage1 time-domain trace is now recorded at each stage2 pump delay, instead of sweeping stage2 at each stage1 point.
- Details:
  - the shared `ScanPlanner.build_scan_iterator()` yields `itertools.product(pol, stage1, stage2)` for every non-POL_2D mode, and `product` varies its last argument fastest, so stage2 was the innermost axis. The nesting was therefore polarization (slowest) -> stage1 -> stage2 (fastest), i.e. a full pump-delay sweep at each THz delay point - the opposite of what the mode means and of what the scanMode tooltip says,
  - two consequences of the old order: a single time-domain trace took as long as the whole 2D scan to accumulate, so slow laser drift showed up as waveform distortion rather than point-to-point noise; and the live TDS chart, gated on `stage1_idx == stage1_NO - 1`, only fired at the very end of each polarization block and then emitted `stage2_NO` times in a row,
  - `func_cores/scan_func_core.py` is shared by OPTP, OPTP image and MO, all of which also define a `2D_THz` mode, so it was deliberately left untouched. The reordering is done in `THz_emission_system_iTC_v1.2.py` only: right after `build_scan_iterator()` returns, a `2D_THz` run replaces `scan_iterator` with a locally built generator nested `pol -> stage2 -> stage1`, using the `pol_total` / `stage2_total` / `stage1_total` values the planner already returns,
  - the tuple layout is unchanged - `(stage1_flat_idx, stage2_flat_idx, pol_flat_idx)` - so `decode_scan_indices()`, the HDF5 index tuple and every display slot are untouched. Only `2D_THz` is affected; all other modes still use the planner's iterator verbatim,
  - verified by driving the real planner plus the new override with 3 stage1 points x 2 stage2 points x 2 polarization states: the emitted order is stage1 0,1,2 at stage2=0, then stage1 0,1,2 at stage2=1, then the same for the second polarization state, and the TDS chart condition fires exactly 4 times (once per pump delay per polarization state) instead of bursting at the end. The chart's data slice `ds_lockin1_X[:, rep, stage2_idx, ...]` is complete at every emit,
  - the same local override was afterwards applied to `OPTP_System/OPTP_system_iTC_v2.8.py` and `OPTP_image_System/OPTP_iTC_image_v1.2.py`, which have the same layout (their `2D_THz` TDS chart is also fed with `stage1_pos_sequence`); see their own dev logs,
  - MO v2.2 was deliberately left unchanged: its `2D_THz` feeds the TDS chart with `stage2_pos_sequence`, so stage2 is the THz delay line on that setup and the existing stage2-innermost order is already correct there.

### v1.2 - Scan mode list reduced to the three modes this setup uses
- Date: 2026-09-15
- Main change: the `scanMode` combobox now offers `THz_Scan`, `2D_THz` and `THz_pol`; `1D_THz` was dropped and `POL_1D` was renamed to `THz_pol`.
- Details:
  - `scan_modes` in `_init_scanMode_combobox()` changed from `['THz_Scan', '1D_THz', 'POL_1D', '2D_THz']` to `['THz_Scan', '2D_THz', 'THz_pol']`,
  - the docstring of that method and the `scanMode` tooltip in the .ui were rewritten to the same three entries, each now stating its loop nesting explicitly: `THz_Scan` and `2D_THz` run rotation stages (outermost) -> stage2 -> stage1 (swept innermost), `THz_pol` runs stage2 (outermost) -> stage1 -> rotation stages (innermost),
  - the rename was applied to the two places where the mode string is actually used, so the mode keeps working under its new name: `iterator_mode = 'POL_2D' if scan_mode == 'THz_pol' else scan_mode`, and the TDS-chart branch `elif scan_mode == "THz_pol"`. No `POL_1D` string is left in the file,
  - the stale comment `# default to first mode 1D Scan` on the `test_mode` line was corrected to `THz_Scan`,
  - verified: the .ui loads through QUiLoader and `scanMode.toolTip()` reads back the three modes; the .py docstring and the tooltip are word for word identical.
- State after this change - the menu and the comments describe the target behaviour, and the loop logic does not implement all of it yet:
  - resolved: `THz_pol` got its own local override in the same block, nested stage2 (outermost) -> stage1 -> polarization (innermost). The shared planner's POL_2D branch had polarization innermost already, but nested stage1 outside stage2; the override swaps those two. Verified against the planner with 2 stage1 x 2 stage2 x 3 polarization states: the override visits stage1 0 then 1 at stage2=0, then the same at stage2=1, with all three polarization states swept inside each, and it covers exactly the same set of points as the planner - only the visiting order differs.
  - `iterator_mode = 'POL_2D' if scan_mode == 'THz_pol' else scan_mode` was left in place. Its iterator is now discarded for `THz_pol`, but the dimension totals it returns are independent of the mode and are what the override is built from.
  - resolved: the local scan-order override now covers both time-domain modes, `if scan_mode in ('THz_Scan', '2D_THz')`. Verified that with 3 stage1 points and 2 stage2 points `THz_Scan` now runs stage1 0,1,2 at stage2=0 then stage1 0,1,2 at stage2=1 (the planner interleaved them as (0,0),(0,1),(1,0),(1,1),...), and that the two orderings stay byte-identical when stage2 has a single position, so the normal single-delay THz_Scan is unaffected.
  - stage1 peak tracking is now permanently disabled, and this is deliberate, not a gap: the THz emission setup does not need it for now (unlike OPTP). `peak_tracking_enabled`, the `dynamic_THz_peak_pos` dataset and the `get_TDS_peak_pos()` call site are all gated on `scan_mode == '1D_THz'`, which no longer exists in the combobox, so none of them can run. The code is kept in the file unchanged so the feature can be re-enabled later by attaching those gates to a mode that does exist.
  - resolved: the polar chart gate was changed from `scan_mode == "POL_2D"` - a string that has never been in the combobox, so the branch was dead code - to `scan_mode == "THz_pol"`, so the live polarization plot now runs during the rotation sweep. The `enable_pol_chart = (N_pol >= 2)` guard and the emitted payload are unchanged; the angle it plots is `rotary2_pos`, which is correct on this setup because the single rotation stage (serial 27005114) is wired as Rotary2.
  - verified by simulation with 2 stage1 x 2 stage2 x 3 polarization states: the chart is fed at every scan point, and its `rotary2_idx == 0` clear condition fires once per polarization sweep, i.e. one fresh polar curve for each (stage2, stage1) delay combination.
  - the only `POL_2D` string left in the file is `iterator_mode = 'POL_2D' if scan_mode == 'THz_pol' else scan_mode`, which names a branch of the shared planner and is not a scan mode of this system.

### v1.2 - "Cali. file" moved into the path box as placeholder text
- Date: 2026-09-15
- Main change: the `Cali. file` caption is now shown inside the calibration-path box as greyed-out placeholder text, the same way the extra-info box does it, instead of sitting on a separate label above it.
- Details:
  - removed the `QLabel name="label_57"` (text `Cali. file`) and its enclosing `<item>` from `verticalLayout_85` in `THz_emission_system_iTC_v1.2.ui`; the layout now holds only the `cali_file_path` line edit, which frees the row the label occupied,
  - added `self.ui.cali_file_path.setPlaceholderText("Cali. file")` next to the existing `ext_info` placeholder call, so both boxes are initialised in the same place and in the same style,
  - the label had no references anywhere in the Python code, and the caption is not lost from the panel: the import button right above it is already labelled `Cali. File`,
  - `import_calibration_file()` still calls `cali_file_path.setText(...)`, so the placeholder is replaced by the real path once a file is imported and reappears if the text is cleared,
  - verified by loading the .ui through QUiLoader: it loads, `label_57` is gone, `cali_file_path` is still there, the placeholder reads back as `Cali. file`, and `text()` returns an empty string while the box is untouched - so nothing downstream can mistake the caption for a file path.

### v1.2 - Rot_stages_couple button wired up (label + tooltip)
- Date: 2026-09-15
- Main change: the new `Rot_stages_couple` push button now switches its own caption between `Independent` (unchecked, the default) and `Coupled` (checked), and carries a tooltip that describes what those two states mean.
- Details:
  - the button was added to the .ui as a checkable `QPushButton` with `checked=false` and text `Independent`, but had no handler in the Python file and no connection, so its caption never changed,
  - added `on_rot_stages_couple_toggled()` next to `on_pol_cali_mode_toggled()`, with the same one-line body style: `setText('Coupled' if checked else 'Independent')`,
  - connected it next to the calibration-mode button and called it once at startup with the button's current state, mirroring how `pol_cali_mode` is initialised, so the caption is correct before the user touches anything,
  - its tooltip in the .ui had been copy-pasted from `pol_cali_mode` and still described `'Auto Cali.'` / `'Cali. Data'`. Replaced with a description of the two coupling states: `Independent` - each rotation stage follows its own angle sequence and a stage with step number 1 stays at its initial angle and never moves; `Coupled` - Rotary1/2/3 step together, one angle each per polarization point, so all three need the same number of steps. A closing line records that importing a calibration file forces coupled for that scan whatever the button shows,
  - this tooltip had to be written twice: the first edit was verified through QUiLoader and then reverted, because the .ui was open in Qt Designer and a later save from there restored the old property. The `label_57` removal and the `scanMode` tooltip in the same file survived. When editing this .ui from both sides, close or reload it in Designer first,
  - verified by loading the .ui and driving the real handler: the button reads `Independent` at startup, `Coupled` when checked and `Independent` again when unchecked, and the tooltip reads back as written.
- Wiring (done in the same version): `build_pol_states()` is now called with `polarization_policy='coupled' if rot_stages_coupled else 'independent'`, where `rot_stages_coupled = self.ui.Rot_stages_couple.isChecked()`. The hardcoded `'coupled'` is gone, and `func_cores/scan_func_core.py` was not touched - the `'independent'` branch already existed there and had simply never been selected.
  - `Independent` (default, button unchecked): the three rotary axes form a cartesian product, so an axis whose step number is 1 holds its initial angle and does not move. This is what makes it possible to scan the single rotation stage of this setup (Rotary2) without giving Rotary1 and Rotary3 matching step counts.
  - `Coupled` (button checked): unchanged behaviour - the three axes step together, one angle each per polarization point, and the scan aborts if their step counts differ.
  - manual calibration overrides the button: `manu_cali_active = pol_cali_mode.isChecked() and self.cali_table`, and `rot_stages_coupled = Rot_stages_couple.isChecked() or manu_cali_active`. `build_pol_states()` only consults the calibration table on the coupled path, so without the override an imported table would be silently ignored whenever the button read `Independent`. When the override actually changes the outcome a note is printed, so the run log says why the stages ran coupled while the button said otherwise.
  - verified against the real planner with the current setup (only Rotary2 given steps: 4 x 30 deg, Rotary1/3 left at step number 1), driving the exact decision the scan now makes: button `Independent` with no calibration -> independent, N_pol=4, rot1 pinned at its initial 10 deg; button `Independent` with `Manu. Cali.` and a loaded table -> overridden to coupled, N_pol=4, rot1 interpolated to 0/13.33/26.67/40 deg; button `Coupled` with no calibration file -> aborts with the equal-step-count error, as before; button `Coupled` with a table -> coupled and interpolated; button `Independent` with `Manu. Cali.` pressed but no file imported -> stays independent, since the override needs an actual table, not just the button.

### v1.2 - Calibration-button tooltip renamed to the caption it actually shows
- Date: 2026-09-15
- Main change: the `pol_cali_mode` tooltip now names `'Manu. Cali.'`, the caption the button really switches to, instead of `'Cali. Data'`.
- Details:
  - `on_pol_cali_mode_toggled()` sets the button text to `'Auto Cali.'` or `'Manu. Cali.'`, but its tooltip still described the second state as `'Cali. Data'`, a caption that appears nowhere in the UI,
  - replaced that one string inside the `pol_cali_mode` widget block; the rest of the tooltip, and every other widget, is untouched,
  - the `Rot_stages_couple` tooltip had to be written a third time in the same session: the .ui was open in Qt Designer and each save from there restored the old copy-pasted text. Both tooltips were finally written in a single pass and verified in the same command, then re-verified afterwards. If the .ui is edited from both sides again, close or reload it in Designer first.

### v1.2 - Thorlabs stages skip homing when already homed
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
  - affected on this setup: Stage2 (BBD202, via `home_with_guard`) and Rotary1/2/3 (KDC101). Stage1 is the PI N-565.360, which already skipped its reference move,
  - verified by extracting the patched methods with `ast` and running them against stubs: with `is_homed()` True, `Home()` is called 0 times and the skip message is printed; with False, `Home()` is called exactly once; the BBD202 enable guard runs in both branches. The rewritten `is_homed()` was then driven with four backing shapes per driver - a device with no `IsHomed` anywhere (the shape that crashed on hardware), `Status.IsHomed` True and False, and `NeedsHoming` - 12 checks, all returning the expected value with no exception,
  - the skip path itself is still not confirmed on hardware: connect once, close the program, reconnect without power-cycling the controllers, and check that each axis prints `[Kinesis] Axis already homed, skipping homing move.` If the status object is not readable at that point the axis will simply home as before, which is the safe direction.

### v1.2 - Rotation angles wrapped into the travel; travel limits exposed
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

### v1.2 - Planned positions checked against stage travel before a run
- Date: 2026-09-15
- Main change: the scan now validates every planned position against the travel of each active axis before anything moves, and a movement error names the axis that failed.
- Details:
  - added a check right after the polarization states are built: for each active and connected axis it asks the driver for `travel_limits()`, and for an axis that provides `resolve_target()` (the rotaries) it asks the driver to resolve each target rather than comparing against the raw limits - otherwise a wrappable angle such as 367 deg would be reported as an error when the driver handles it fine,
  - if anything is unreachable the scan stops before the first move, with a message naming the axis, how many of the planned positions fail, the travel, and the first few offending values; the HDF5 file is closed on that path like the other early-exit errors,
  - an axis that is not ticked active, not connected, or whose controller does not report a travel is skipped - the move itself still guards those,
  - `move_active_stages()` now tracks which axis it is commanding and reports `Error moving Rotary2 to 367.0 deg: ...` instead of `Error moving active stages: ...`. The five moves still share one `try`, so the behaviour is unchanged; only the message gained the axis name and target,
  - verified with the real `resolve_target()` and stub stages: Rotary2 planned at 7/187/367 deg on a 0..360 axis passes (the driver wraps 367 to 7); Stage2 planned at 110/500/999 mm on a 0..220 axis is reported as `2 of 3 outside 0.0 .. 220.0 mm, e.g. [500.0, 999.0]`; a 0..180 rotary asked for 200/260 deg is reported the same way; an unticked axis is skipped entirely. Not yet exercised against real hardware.

### v1.3 - OPTP v3.0/v3.1 sync: tabbed layout, flip mount (AutoBlock), Inst. Config. panel, ScanLog
- Date: 2026-09-26
- Main change: `THz_emission_system_iTC_v1.3.py` + `THz_emission_system_iTC_v1.3.ui` created from v1.2 with the layout, new instruments / controls and flip-mount scan logic of OPTP v3.0-v3.1. This system's instruments, addresses, scan modes (`THz_Scan`, `2D_THz`, `THz_pol`) and their loop orders are unchanged.
- Details:
  - the .py was produced by a 3-way merge (base OPTP v2.9, ours THz v1.2, theirs OPTP v3.1). Checked afterwards: the change set of v1.2 -> v1.3 is identical to OPTP v2.9 -> v3.1 except for this system's own items (addresses, PI Stage1, .ui name, settings name),
  - UI: built from `OPTP_iTC_main_v3.1.ui` so widget names and layout match OPTP. This system's values re-applied: title `THz Emission Measurement System`, Stage1 (PI) ranges +/-26 mm and start 0 for `iPos1` / `stage1JogStep` / `stage1SetPos` / `stage1CurrPos`, `iRot1` / `iRot2` maximum 1000, scan-mode tooltip, rotary2 columns in the rotary1 order,
  - Inst. Config. panel defaults are the former hard-coded values: Lock-in1 `GPIB0::3::INSTR`, Lock-in2 `GPIB0::6::INSTR`, Stage1 `0119001337` axis 1 (row labelled `Stage1 (PI E-861)`; `Stage1_ch` is the GCS axis ID and is passed as a string, as before), Stage2 `73844983` ch 2, Rot1 `27004364`, Rot2 `27005114`, Rot3 `27255894`, iTC `ASRL11::INSTR`, flip mount `37872830` (the OPTP mount). The PI serial is neither VISA nor Kinesis, so Scan devices does not fill that box; it is still saved and restored. Settings key `QSettings("THz_emission_system", "InstrumentConnections")`, separate from OPTP,
  - AutoBlock and ScanLog behave exactly as in OPTP v3.1 (block -> go to T -> stabilisation -> sample soak -> pass -> measurement; blocked again at every end of scan; one ScanLog block per scan in `ScanLog_<date>.txt` in the data folder),
  - runtime environment: the `opto_test` conda env (see the PIPython entry above). The system Python 3.13 on the same PC has no pipython; the test only falls back to a placeholder module when it is run there,
  - verified headless (26/26, `OPTP_System/tests/test_system_sync.py thz`, run in `opto_test` with the real pipython): same checks as MO v2.4 / OPTP image v1.4, plus the PI stage receiving serial `0119001337` and axis `'1'`; registry untouched. Not yet run on the lab PC.

### v1.4 - Power meter from OPTP v3.3: live pump power, PM config tab, Zero, Realtime, Record into the data files
- Date: 2026-09-29
- Main change: `THz_emission_system_iTC_v1.4.py` + `THz_emission_system_iTC_v1.4.ui` created from v1.3 with the power meter features of OPTP v3.3 (same widget names, layout and behaviour).
- Details:
  - UI, copied from `OPTP_iTC_main_v3.3.ui` so widget names, sizes and tooltips are the same (the replaced blocks were first checked to be identical to OPTP v3.2 / v3.1): Power Meter box on the Scan tab = `activePowerMeter`, `PMLed`, `pmSettle` (s, 28 px), `pmAvgNO` (N, 28 px), `pmZero`, `pmRecord`, `PM_realDisp` (Realtime), `PowerMeterDisp` (plain mW, 80 .. 110 px); the Flip Mount / Power Meter row is split 1:1 (`gridLayout_4`) like the Lock-in / Stage rows. Inst. Config.: new sub-tabs `configTabs` under the connection panel, in place of `connVSpacer`: `configTab1` "Tab 1" left empty for later functions (OPTP has Peak search there), `configTab2` "PM config" with `pmWavelength` (default 800 nm), `pmRange` (Auto + the meter's ranges), `pmRefresh` (ms),
  - code: the OPTP v3.2 -> v3.3 changes applied as a patch and checked hunk by hunk: import `PM100D`, `PMLed`, the signals, `powermeter` / `pm_lock` / `_fm_blocked_since`, connect / close, the block time stamp in `set_flipmount_blocked()`, the whole power meter region (live display, `PM_realDisp`, PM config with the meter's real ranges, Zero, Record, `save_pump_power()`), the pre-scan check (`Power meter (Record is on)`), the HDF5 datasets `pump_power_*`, and `PM_realDisp` kept enabled during a scan. The power meter region is now the same text as in OPTP v3.3,
  - by hand, where this system's code differs from OPTP: the `Pump power` line in the ScanLog header; `pump_power = None` at each temperature point; Record right before the one AutoBlock pass (it serves scans with and without temperature points). `_check_scan_stop()` was already there,
  - behaviour as in OPTP v3.3 (see `OPTP_System/OPTP_dev_log.md`, the v3.3 entries): Realtime off by default; wavelength box sent to the meter on connect; Record only with AutoBlock, measured at every temperature point right before the beam is let through (or once before a scan without temperature points), after the settle time, N readings averaged, saved into that point's data file and the ScanLog; a failed reading does not stop the scan. There is no 'Pass -> Soak' beam order here,
  - verified (`opto_test`): `OPTP_System/tests/test_pump_power.py thz` 57/57 (every OPTP check except Pass -> Soak); `tests/test_system_sync.py thz` 25/26 - the one failure is its 'real registry not touched' check: `HKCU\Software\THz_emission_system` holds real connection settings written by a GUI run on this PC at 17:52 today, not by a test; real Windows rendering at 1920 and 1661 px: the Power Meter row lines up with the Lock-in / Stage rows and has the same widths as OPTP, PM config page shown, Tab 1 empty. Real PM100D P0020951 through this version's code: connect (800 nm sent to the meter), Realtime off / on / off, range list at 800 nm = the meter's ranges, 34.99 mW chosen -> meter exactly on it, 1030 nm -> list read again and the range kept, Auto; meter left on 525 nm / auto. The .py and .ui stay CRLF. Not yet run in a real scan.

### v1.5 - Lock-in X Auto Zero and editable reference phase
- Date: 2026-10-04
- Main change: created THz_emission_system_iTC_v1.5.py and THz_emission_system_iTC_v1.5.ui from v1.4; the new entry point loads the matching UI and its title identifies v1.5. The v1.4 files remain byte-for-byte unchanged.
- Details:
  - Both Auto Phase buttons become Auto Zero. Each sends the existing SR830 X Auto Offset command (AOFF 1), then refreshes the actual X readout and chart. No software subtraction or fabricated zero is added; Y/R offset and reference phase are unchanged.
  - Each X display is narrowed to approximately 3/5 of its former width; the adjacent Phase QDoubleSpinBox accepts decimal values, displays an automatic degree suffix, reads the current phase on connection, and writes/reads back on Enter or focus loss. Numeric input alone is sufficient. Untouched fields and programmatic readbacks never write a default phase.
  - Both new controls are enabled only for a connected Lock-in outside scanning. Closing one instrument clears/disables only its controls; failed connection candidates are closed and discarded. Unknown phase readbacks are blank; failed Auto Zero readbacks display --.
  - Phase, Auto Zero and X-readout tooltips have explicit line breaks. Widget names, layout proportions and behavior match OPTP v3.6. Existing active-checkbox defaults, system-specific instruments, connection addresses and scan modes are preserved.
  - PI Stage1 control, arrival checks and THz_Scan / 2D_THz / THz_pol acquisition remain unchanged. The inherited peak-search branch requires 1D_THz, which this system does not offer; no new scan mode or automatic peak search is enabled by this update.
- Verification: test_lockin_controls.py thz --native-preview: 31/31 in opto_test with fake VISA sessions, including a formal THz_Scan acquisition after Auto Zero and numeric-only Phase input. Hidden Windows layout checked at 1920 and 1661 px. AST comparison confirms scan and peak methods unchanged. Shared drivers unchanged; real-instrument Auto Offset/phase checks remain outstanding.

### v1.5 - Sample-soak minute suffix and rich Lock-in tooltip headings
- Date: 2026-10-04
- Main change: Phase, Auto Zero and X-readout tooltips now use a bold control-name heading, a separate explanatory paragraph and explicit short line breaks, matching the other rich-text help in the UI.
- Details:
  - Both Lock-in rows use the same rich-text formatting across all four current systems. Phase still accepts numbers alone and adds its degree suffix automatically.
  - WaitSamStable now has the QSpinBox suffix " min". Typing 17 displays "17 min" while value() remains the integer 17 used by the existing minute-based scan wait. Its tooltip uses the same heading/body format and explains the automatic unit and zero-wait setting. Existing defaults and numeric limits are unchanged.
- Verification: loaded all four current UIs with their real controller initialization in a hidden native Windows window, with temporary QSettings and without connecting instruments. Confirmed bold title formatting, visible paragraph separation and short body lines; inspected rendered tooltip images. Where present, typed a bare numeric wait value and checked the automatic min display, unchanged numeric value, and maximum-value fit at 1661 px window width. Updated the existing tooltip-format assertion for rich text. Application Python files and previous UI versions are unchanged; no acquisition or real-hardware test was needed for this presentation-only change.

### v1.5 - Beam-order alignment with OPTP Soak -> Pass default
- Date: 2026-10-04
- Main change: verified that the existing AutoBlock temperature-scan sequence is already fixed at Block -> temperature stable -> sample soak -> Pass. No passOrder toggle or default change is needed. Updated AutoBlock help to state this order explicitly and identify WaitSamStable as the soak duration.
- Verification: exercised the current pre-acquisition temperature/beam code with fake controller, thread and signal objects, stopping before data-file creation. Confirmed the normal order and no Pass after failed stabilization or interrupted soak. UI comparison confirms only the AutoBlock tooltip changed; application Python and all control defaults are unchanged. No real instruments were operated.

### v1.6 - Save the current interface as PNG beside scan data
- Date: 2026-10-04
- Main change: copied the current v1.5 Python/UI pair to `THz_emission_system_iTC_v1.6.py` and `THz_emission_system_iTC_v1.6.ui`, updated the loaded UI filename/window title, and added Screenshot above the plots, in the existing top spacer area (this system has no Clear Display button). Previous-version files are preserved byte for byte.
- Details:
  - Captures the entire application client area, including visible controls, current tabs and plots, using Qt widget rendering. The button remains available during scans and after completion, with a standard save icon and a multiline tooltip with a bold heading.
  - If a scan file has been assigned in this session, use its exact folder and basename, changing only `.h5` to `.png`. Temperature, mode, extra-info text and dots in the basename are retained. Editing settings for the next scan does not rename or relocate the previous scan's PNG. Repeated clicks replace the same screenshot.
  - Before the first scan file, save in the selected data folder using time, scan mode and the existing sanitized extra-info suffix. Screenshot naming does not change the displayed data filename, data path, HDF5 file or acquisition state.
  - Save through QSaveFile so an encoding/write failure does not destroy an existing PNG. Success reports the path in the status bar and console; failure shows a warning. No instrument reads or commands are issued by the screenshot action.
- Verification: `tests/test_ui_screenshot.py` with this system and `--native-preview`: 12/12 passed, using hidden native Windows Qt windows, temporary settings/files and no instrument connections. Covers actual button wiring, rendered PNG dimensions, pre-scan naming, scan-time availability, exact temperature/dotted filenames, Unicode paths, replacement after editing next-run settings, preservation of data/scan state, partial-write failure and invalid output paths. Across all four systems: 50/50. AST comparison confirms acquisition, temperature, peak search, movement and Lock-in methods are unchanged; all eight prior Python/UI files retain their original hashes. Python syntax and UI XML checks passed.

### v1.6 - Coupled scans use only checked rotary axes
- Date: 2026-10-04
- Main change: synced the selected-axis rotary coupling rule from OPTP v3.7 into the current THz Emission Python/UI pair.
- Details:
  - Ordinary coupled scans pair checked axes with equal point counts while preserving each axis's starting angle and step. Rot1 and Rot2 can scan together with Rot3 unchecked, regardless of Rot3 Step NO. A checked Rot3 participates and must have a matching count. Unchecked axes receive no movement commands; one checked axis scans alone and none checked produces one fixed state.
  - Independent Cartesian planning retains its existing behavior. Calibration still uses Rot2 as master; an unchecked Rot3 no longer requires a Rot3 calibration column. Updated the Coupled tooltip with a bold title, separate explanatory paragraph and short lines.
  - The current entry point passes active_rotaries to the shared planner. Older entry points omit this optional argument and keep their original three-axis rules. Previous Python/UI versions are unchanged.
  - PI Stage1 arrival checks and the available THz_Scan / 2D_THz / THz_pol modes are unchanged. The inherited 1D_THz search branch is still outside the available modes; no automatic peak workflow is enabled.
- Verification: test_rotary_coupling.py thz: 20/20 using the real controller/scan worker with fake instruments and temporary data/settings. Covers unequal inactive-axis counts, checked-axis mismatch rejection, paired acquisition coordinates, no unchecked-axis movements, all eight activation combinations, independent mode, calibration and old-caller compatibility. All four systems total 80/80. No real instruments were operated.

### v1.6 - JSON scan configurations and Lock-in connection readback
- Date: 2026-10-04
- Main change: synchronized the OPTP v3.8 configuration and readback features into the current `THz_emission_system_iTC_v1.6.py` / `THz_emission_system_iTC_v1.6.ui` pair, without creating another version.
- Details:
  - Added **Imp. Conf.** and **Exp. Conf.** beside Screenshot, with standard icons and multiline help using a bold heading and separate body paragraph. Export writes a formatted UTF-8 JSON file; import restores the saved scan inputs and associated software state.
  - Recipes use `THz_Emission.scan_config`, schema version 1 and application version 1.6. Other systems' identifiers are rejected. The explicit field list covers instrument-active choices, mode, stage/rotary starts, steps and repeats, coupling/calibration, temperature inputs and the full ordered temperature list, acquisition Wait(ms)/multipliers, beam controls and power-record options. Repeated and fractional temperature points are retained.
  - Hardware addresses, sensitivity/time constant/phase, power-meter wavelength/range, live readings, realtime toggles, manual instrument actions, data folders and filenames are excluded. Import never moves stages, changes temperature or beam state, or sends instrument settings. A changed Pass-channel selection clears the displayed beam-state indicator to unknown without moving or querying the mount.
  - Validate the complete recipe, numeric types/ranges/precision and finite values before applying it with control signals blocked. Calibration files remain external: export stores their absolute path, import also accepts paths relative to the JSON file, and a missing/invalid referenced file rejects the import. Software calibration tables, button captions, temperature list and timer intervals are restored explicitly. Invalid files and canceled dialogs leave settings unchanged.
  - Import is disabled and guarded during a scan; export remains available and uses the current UI values. QSaveFile replaces a JSON file only after a complete successful write. The .json suffix is added automatically.
  - Connecting either SR830 now reads sensitivity, time constant and phase, including when refreshing an existing selected connection. Signal-blocked display updates do not write defaults back to the instrument. Current/imported Wait(ms) and multipliers stay unchanged. Before connection, existing defaults remain; individual failed queries show unknown values while other successful readings remain available.
  - Includes the existing sample-soak and extra-info inputs. Validation uses the actual PI Stage1 widget limits. PI arrival checks, scan modes and acquisition order are unchanged; no OPTP peak-search controls are added.
  - Existing Auto Zero and Phase editing behavior is retained. OPTP's separate Phase-arrow change is outside this sync. All older Python/UI versions, OPTP v3.8 and shared instrument/scan modules are unchanged.
- Verification: `test_scan_config.py thz --native-preview`: 37/37; `test_lockin_controls.py thz --native-preview`: 38/38, in opto_test with temporary files/settings and simulated instruments. Covers full recipe round-trip, calibration restoration, malformed/cross-system recipes, cancel/write failures, scan-time import/export availability, no instrument calls on import, connection readback without parameter writes, preserved acquisition waits, query failures, Auto Zero/Phase and a simulated acquisition. Native Windows rendering confirms the new buttons fit. Across these three systems: 228/228. Python/UI syntax checks passed; AST comparison confines changes to initialization, connection and scan-control enablement plus the new methods. No real instruments were operated.

### v1.6 - Review of OPTP v3.8 angle-change peak tracking applicability
- Date: 2026-10-04
- Review: checked whether the OPTP correction for the first 1D_THz sweep after an angle change applies to THz Emission.
- Result: the inherited peak-tracking branch requires 1D_THz, while the available modes remain THz_Scan, 2D_THz and THz_pol. There is no accessible corresponding peak workflow to synchronize. No new mode or automatic search is enabled; PI Stage1 and existing acquisition behavior are retained.
- Verification: compared the available scan modes with the peak-tracking condition. The THz Emission v1.6 Python/UI files and older versions remain byte-for-byte unchanged in this update.

### v1.6 - Screenshot camera icon
- Date: 2026-10-04
- Change: replaced the Screenshot button's standard save icon with a camera SVG in the latest Python/UI pair. The local `camera.svg` is referenced by the UI for Qt Designer and loaded relative to the Python file at runtime. Keep this asset beside the Python/UI files when copying the system.
- Scope: button text, tooltip, size, click handler, PNG folder/naming/replacement behavior and scan availability are unchanged. No instrument or acquisition logic changed; older versions retain their original icons.
- Verification: native Windows screenshot checks plus temporary camera-rendering and button-width checks passed 14/14; all four systems total 58/58. Python syntax, UI/SVG XML and a comparison against the pre-change files confirm only the icon assignment/property changed in application code/UI. No real instruments were operated.

### v1.61 - Created from v1.6
- Date: 2026-11-08
- Main change: copied the v1.6 Python/UI pair to `THz_emission_system_iTC_v1.61.py` / `THz_emission_system_iTC_v1.61.ui` as the base for the next round of modifications.
- Details:
  - updated the UI loading path to `THz_emission_system_iTC_v1.61.ui`, the main window title to `THz Emission Measurement System v1.61`, and the exported scan-config `application_version` to `1.61` (import does not check this field, so v1.6 recipes still load),
  - everything else is byte-for-byte identical to v1.6 (CRLF line endings kept); v1.6 and older versions are unchanged.
- Verification: diff against v1.6 shows only the three version lines; Python syntax and UI XML parse checks passed.

### v1.61 - Analysis: sporadic Stage1 stalls during 1 um scans (no code change)
- Date: 2026-11-08
- Symptom (lab use of v1.6): during scans with 1 um Stage1 (PI N-565.360 / E-861) steps, most moves take tens to hundreds of ms, but occasionally the scan pauses for about 3-15 s, then continues by itself. The pauses occur at varying positions, not at one fixed position. No error is printed and the data file is complete.
- Code facts checked:
  - `inst_libs/physik_E861.py` `move_to()`: MOV -> 50 ms predelay -> `pitools.waitontarget()` (polls qONT every 100 ms, timeout 60 s) -> qPOS check (at most 1 s, raises on failure). Inside the move, a silent 3-15 s pause can only come from the ONT wait.
  - The step/position display is refreshed only after a successful move, so a display stuck at point N fits both a stall while moving to N+1 and a stall while acquiring/saving point N. The last console line during a stall (`Move successful! ...` vs `Acquired data point ...`) separates the two.
  - SR830 reads use a 1 s VISA timeout without retry and would print an error, so they are ruled out. `h5_file.flush()` writes to `C:\GUI_pyqt\THz_emission_Data` (local, not OneDrive, git-ignored); a stall there is unlikely but not excluded.
  - No per-step timing is logged, so the stall location is inferred, not measured.
  - `on_target_tolerance_mm` defaults to 0.001 mm, which equals the minimum scan step (positions are rounded to 0.001 mm in `generate_position_sequence`), and the check is `error <= tol`. The qPOS check therefore cannot detect a missed 1 um step; arrival currently relies on ONT alone.
- Most likely cause (hypothesis, not measured): NEXACT step/analog mode switching. Repeated small moves in one direction use up the piezo analog range; the controller then takes a full step, overshoots and corrects back in analog mode. This is usually fast, but occasionally the axis alternates near the mode boundary, and each excursion restarts the controller's settling timer, so ONT stays false for seconds. This fits stalls at varying positions; they should correlate with the distance travelled since the last full step rather than with absolute position.
  - Not excluded: external vibration pushing the settled axis out of the settling window (would correlate with time, e.g. a cryostat compressor or pump, not with position), or a stall outside the stage move (flush/disk).
  - An earlier assumption of a fixed-position mechanical defect was withdrawn after the lab report that stalls occur at multiple positions.
- Planned approach (not implemented):
  1. Diagnosis with unchanged scan behavior: replace `waitontarget()` with an equivalent ONT polling loop that also reads qPOS; log every move longer than 1 s (target, duration, ONT toggles, min/max/final error); time move / lock-in / flush per point and summarize stalls at the end of the scan.
  2. Fix according to the result: (A) hunting within about 0.2 um with ONT toggling -> accept arrival when qPOS stays within 0.2 um for at least 200 ms, and re-check qPOS after the lock-in reading; (B) error stays above 0.2 um while creeping -> no early acceptance; re-issue MOV, or back off a few um and re-approach from the same side; (C) stall outside the move -> investigate disk/antivirus instead. In all cases tighten the qPOS tolerance from 1 um to 0.2 um (about 1.3 fs, using the ~40 fs per ~6 um stage-travel ratio noted in the code).
  - Constraints: no E-861 parameter changes, no pipython changes, tolerance strictly below the scan step.
- Open questions: change the shared `physik_E861.py` (also imported by v1.0-v1.6) or enable the new behavior only in v1.61; on-site check of the last console line during a stall.
- Side note (unrelated to the stalls): if Lock-in Realtime is checked before a scan, its GUI-thread timer keeps querying the same SR830 during the scan, concurrently with the scan thread.

### v1.61 - Measurement: cause of the sporadic Stage1 stalls
- Date: 2026-11-09
- Setup: a standalone probe script (not part of the project) repeated the GUI's per-point sequence on the real instruments with the GUI closed: MOV -> 50 ms -> IsControllerReady/qERR -> qONT polling -> wait1 -> lock-in1 OUTP? 1/2 -> HDF5 write + flush, tracing qONT, qPOS and IsMoving every ~20 ms during each wait. 1000 x 1 um positive steps from 7.571 to 8.571 mm; E-861 VEL 5 mm/s, ACC 50; SR830 (GPIB0::3) time constant 0.3 s -> wait1 600 ms. Only MOV commands and queries were sent; no controller parameter was written; the stage was returned to 7.571 mm afterwards.
- Controller on-target criterion (read only with `SPA?`): Settlewindow 0x36 = 10 counts at 2,000,000 counts/mm (0xE/0xF) = +/-5 nm; Settletime 0x3F = 0.01 s. ONT therefore needs the position within +/-5 nm for 10 ms.
- Results:
  - Move time per step: 89.6 % below 0.3 s (median 0.25 s), 7.8 % 0.3-0.5 s, 1.0 % 0.5-1 s, 0.9 % 1-3 s, 0.5 % 3-10 s, 0.2 % above 10 s (12.2 s, and one move still without ONT after 30 s). Moves of 1 s or longer lost about 87 s of 351 s total move time.
  - In every slow move the stage was already at the target: after 0.3 s the error stayed within +/-20 nm (at most +/-15 nm), but only 0-75 % of the polls were within +/-5 nm and IsMoving stayed mostly true. The NEXACT servo keeps hunting at the nm level and never holds +/-5 nm for 10 ms, so ONT stays false. Some stalls sat at a small static offset (e.g. -8..-5.5 nm, +9..+12.5 nm). No slow creep towards the target was seen.
  - Stalls are irregular in position (spacing 14-209 steps), with no periodic pattern.
  - Lock-in reads took at most 31 ms and the HDF5 flush at most 3.4 ms, so acquisition/disk is ruled out.
  - The first move after connecting took about 4.5 s because pipython sends a one-time `HLP?` query (`HasIsControllerReady()` inside `waitontarget()`); this is not a controller delay.
- Conclusion: case (A) of the 2026-11-08 analysis. The data taken after a stall are fine (+/-15 nm is about +/-0.1 fs); the stall only costs time, but a move beyond the GUI's 60 s timeout skips the point with "Error moving Stage1 ...". The earlier mode-switching hypothesis is not needed to explain the data.

### v1.61 - Stage1 arrival check: ONT or 50 nm position hold (shared `inst_libs/physik_E861.py`)
- Date: 2026-11-09
- Main change: `LinearStage.move_to()` in the shared PI driver no longer waits for ONT alone. An axis that has stayed within 50 nm of the target for 200 ms is accepted as arrived, so the nm-level hunting measured above no longer stalls the scan. The driver is shared, so THz Emission v1.0-v1.61 all use the new check; the v1.61 Python/UI files are not changed by this fix.
- Details:
  - `pipython.pitools.waitontarget()` is replaced by an own loop in the application driver: after MOV and the 50 ms predelay, `checkerror()` once (as `waitontarget()` did through `waitonready()`), then qONT + qPOS every ~20 ms (previously qONT every 100 ms).
  - Arrival: ONT true and |qPOS - target| <= tolerance -> return at once; or |qPOS - target| <= tolerance for `position_hold_ms` (200 ms) in a row while ONT stays false -> return with a `[PI] Axis 1: ONT still false ...` console line giving the time and final error. An excursion beyond the tolerance restarts the 200 ms hold.
  - `on_target_tolerance_mm` default 0.001 mm -> 0.00005 mm (50 nm). The old 1 um equalled the scan step, so a stage that had not moved still passed the qPOS check. 50 nm is strictly below the 1 um minimum step (positions are rounded to 0.001 mm), so an ONT flag left over from the previous move cannot be taken for arrival.
  - Constructor parameter `settle_timeout_ms` (1 s qPOS check after ONT) replaced by `position_hold_ms=200`. No caller passed either parameter.
  - Timeout (default 60 s, unchanged): `checkerror()` first, then `RuntimeError` with the last position, error and ONT state (was pipython's `SystemError: waitontarget() timed out`). The GUI catches both with `except Exception`.
  - `IsControllerReady` and pipython's one-time `HLP?` are no longer queried in moves, so the first move after connecting no longer takes about 4.5 s.
  - Not changed: E-861 parameters (ONT settle window and time), the pipython package, `home()` (still uses `waitonreferencing()`), the 50 ms predelay, the travel-range check, and the device lock.
- Verification:
  - Fake-controller logic test 8/8: normal ONT arrival; stale ONT at the old position; hunting within +/-15 nm accepted after the 200 ms hold; hold restarted by an 70 nm excursion; stuck 80 nm away -> timeout; ONT true but 80 nm away -> timeout; ONT true without moving (1 um away) -> timeout; out-of-range target -> ValueError. No `HLP?` query was sent.
  - Replaying the rule on the 15 recorded slow moves (1.05-30.3 s): all would end within 0.38-0.50 s, saving about 79 s per 1000 steps.
  - Python compile check passed. The new code has not yet been run on the real stage.

### v1.7 - Created from v1.61
- Date: 2026-11-15
- Main change: copied the v1.61 Python/UI pair to `THz_emission_system_iTC_v1.7.py` / `THz_emission_system_iTC_v1.7.ui` as the base for the next round of modifications.
- Details:
  - updated the UI loading path to `THz_emission_system_iTC_v1.7.ui`, the main window title to `THz Emission Measurement System v1.7`, and the exported scan-config `application_version` to `1.7` (import does not check this field, so older recipes still load),
  - everything else is byte-for-byte identical to v1.61 (CRLF line endings kept), including the Stage1 arrival check from the shared `inst_libs/physik_E861.py`; v1.61 and older versions are unchanged.
- Verification: diff against v1.61 shows only the three version lines; Python compile and UI XML parse checks passed.

### v1.7 - Live Progress below ScanLog (as OPTP v4.01/v4.1)
- Date: 2026-11-15
- Main change: the ScanLog box on the Inst. Config. & Log tab now takes the upper half of its column, and a new read-only Live Progress box below it shows the program's console output (print and tracebacks) live during a scan. Layout and logic follow OPTP v4.01/v4.1; the OPTP files were only read.
- UI:
  - the right-hand ScanLog QGroupBox (row 0, column 1, rowspan 2) is wrapped in a QVBoxLayout `scanLogsColumn` (stretch 1,1, zero margins) with the new `scanProgressGroup` / `scanProgressText` below it; both boxes keep equal height when the window is resized,
  - `scanProgressText` is copied unchanged from OPTP v4.1: Consolas 9, read-only, undo disabled, `maximumBlockCount` 1000 (older lines are dropped), tooltip "Terminal output during scanning. Display only; not saved to disk. Cleared at the start of each scan; keeps the latest 1000 lines.",
  - the ScanLog widget subtree itself (title, font, tooltip, read-only) is unchanged.
- Logic (same code as OPTP v4.1):
  - new `ScanProgressStream` class: writes each text fragment to the original terminal stream and emits it through a Qt signal; no file is written,
  - `start_scan_progress()` (called in `runScan()` right before the scan thread starts) clears Live Progress and replaces `sys.stdout` / `sys.stderr` with mirror streams; this covers print calls from the scan thread, helper threads and GUI callbacks while the scan runs,
  - `ScanThread.progress_output = Signal(str)` is connected with `Qt.QueuedConnection` to `append_scan_progress()`, which appends the text on the GUI thread and scrolls to the end,
  - `stop_scan_progress()` restores the original streams in `on_scan_finished()` and `on_handle_scan_error()`; the finished scan's text stays visible until the next scan; `progress_output` is disconnected with the other scan signals,
  - imports: `sys`, `QTextCursor`. ScanLog methods (`start_scan_log`, `scan_log_event`, `append_scan_log`, `end_scan_log`) and the per-day ScanLog file are unchanged; Live Progress text does not go into ScanLog or any file. Instrument commands and scan timing are unchanged.
- Verification: native Qt test adapted from OPTP `tests/test_v401_live_progress.py` (temporary script, isolated settings and data folder) passed: ScanLog subtree identical to v1.61; Live Progress group identical to OPTP v4.1; both boxes equal height at 1661x973 (423x412 each) and 1800x1100; read-only, 1000-line cap and no undo; success/stop/error scans mirror partial lines, helper-thread output and stderr (including the traceback) to the box while the terminal still gets them; all display updates on the GUI thread; streams restored after each end; output after the scan is not captured; ScanLog text equals its daily file and contains no Live Progress text; 1100 lines inserted keep only the newest 1000. Screenshot inspected. Python compile and UI XML checks pass. No real instruments were operated.

### v1.7 - Live Process: always on from program start
- Date: 2026-11-15
- Main change: the box below ScanLog is renamed Live Process and shows the console output (print messages and errors) for the whole session, from program start until it quits, instead of only during scans. It is no longer cleared when a scan starts.
- Details:
  - UI: title `Live Progress` -> `Live Process`; tooltip now "Console output of the program (print messages and errors) since it started, shown live; the terminal still gets the same text. Display only; not saved to disk. Keeps the latest 1000 lines." Widget names (`scanProgressGroup`, `scanProgressText`), layout, read-only, undo off and the 1000-line cap are unchanged.
  - `moSys.__init__` calls `start_console_mirror()` right after loading the .ui: `sys.stdout` / `sys.stderr` are replaced by `ConsoleMirrorStream` (renamed from `ScanProgressStream`, same code), which writes to the terminal and emits the text through a small `ConsoleSignal(QObject)`; the signal is connected with `Qt.QueuedConnection` to `append_console_text()`, so the box is only updated on the GUI thread whichever thread printed.
  - `stop_console_mirror()` is connected to `QApplication.aboutToQuit` and hands the streams back to the terminal before the widgets are destroyed.
  - Removed the scan-only wiring added earlier today: `ScanThread.progress_output`, `start_scan_progress()` / `stop_scan_progress()` / `append_scan_progress()` and their calls in `runScan()`, `on_scan_finished()`, `on_handle_scan_error()` and `_disconnect_scan_signals()`. Compared with v1.61, the scan code is now unchanged apart from the version strings.
  - With Realtime lock-in display on, its per-update `Updating number box: ...` prints also appear in the box (they already went to the terminal); the 1000-line cap bounds them.
- Verification: native Qt test (temporary script adapted from OPTP `tests/test_v401_live_progress.py`, isolated settings and data folder) passed: title/tooltip, equal-height boxes (423x412 each at 1661x973), read-only, 1000-line cap; the 9 startup lines printed inside `moSys()` appear; idle prints from the GUI thread, a helper thread and stderr appear and still reach the terminal; success/stop/error scans keep the earlier text, show partial lines, helper-thread output and the traceback, and the mirror stays installed after each scan; all 66 box updates ran on the GUI thread; the ScanLog box equals its daily file and contains no Live Process text; `aboutToQuit` restores stdout/stderr. Screenshot inspected. Python compile and UI XML checks pass. No real instruments were operated.

### v1.7 - Clear Display button (as OPTP v4.1); Realtime lock-in no longer prints
- Date: 2026-11-15
- Main change: the action row above the Mercury iTC group on the Scan tab gets the Clear Display button that OPTP has, as its first button: [Clear Display][Screenshot][Imp. Conf.][Exp. Conf.]. The per-update `Updating number box: ...` print of the Realtime lock-in display is removed, so it no longer floods the terminal and the Live Process box.
- Details:
  - UI: `clearLockinDisplay` QPushButton copied unchanged from OPTP v4.1 (Fixed 140x30, font 10, tooltip "Clear Lock-in 1 and 2 X/Y traces", `mytype` clickable_button) and inserted before `saveScreenshot` in `horizontalLayout_screenshot`; the row stretch changes from 0,0,0,1 to 0,0,0,0,1. The other buttons, the spacer and the THz row spacing/margins are unchanged (OPTP's tighter 2 px spacing comes from its parent layout and would also change the chart spacing, so it was not copied).
  - Python (same code as OPTP v4.1): the button gets the standard reset icon and calls `clear_lockin_display()`, which clears the curve, buffer and index of `lockin1XChart`, `lockin1YChart`, `lockin2XChart`, `lockin2YChart` and resets their view so the next point starts at index 0. Scan data, files and acquisition are not touched; the realtime, polarization, TDS and FDS charts are not cleared.
  - The button is in the `always_enabled` list and in the explicit enable branch of `set_ControlsEnabledDuringScan()`, so it can be used while scanning (as in OPTP).
  - `ChartUpdater.update()`: removed `print(f"Updating number box: ...")`; the number box is still filled with the reading.
- Verification: native Qt test (temporary script, isolated settings and data folder) passed: the four buttons share one row in the order Clear Display, Screenshot, Imp. Conf., Exp. Conf.; Clear Display is 140x30 with the icon and its text fits; after 30 points per trace, a click empties only the four lock-in X/Y traces and the next point plots at index 0, while the realtime and polarization buffers are unchanged; the button stays enabled and works with scan controls disabled; a Realtime update with a stub lock-in prints nothing and still shows 1.5000e-06 in the number box. The Live Process test from the previous entry still passes. Rendered row checked against OPTP v4.1. Python compile and UI XML checks pass. No real instruments were operated.

### v1.7 - Missing lock-in warning once per Realtime switch-on
- Date: 2026-11-15
- Main change: with Realtime lock-in display switched on while that lock-in is not connected, `Warning: Lockin device 'lockinN' is not connected for realDisChartN.` is now printed once per switch-on instead of on every timer tick, so it no longer floods the terminal and the Live Process box.
- Details:
  - `ChartUpdater.__init__` adds `self._warned_missing = False`; `toggle(True)` resets it before starting the timer; `update()` prints the warning only while it is False and then sets it. Switching Realtime off and on again gives one new warning if the lock-in is still missing.
  - Nothing else in `update()` changes: it still returns without reading, and with a connected lock-in it reads and fills the chart and number box as before. Single-shot updates from the scan are not affected.
  - The same change is in OPTP v4.2.
- Verification: native Qt test (temporary script): with no lock-in, 5 updates after one switch-on and 3 after a second switch-on print the warning exactly twice; the Clear Display and Realtime number-box checks and the Live Process test still pass. Python compile check passes. No real instruments were operated.

### v1.8 - Created from v1.7
- Date: 2026-11-16
- Main change: copied the v1.7 Python/UI pair to `THz_emission_system_iTC_v1.8.py` / `THz_emission_system_iTC_v1.8.ui` as the base for the next debugging round.
- Details:
  - updated the UI loading path to `THz_emission_system_iTC_v1.8.ui`, the main window title to `THz Emission Measurement System v1.8`, and the exported scan-config `application_version` to `1.8` (import does not check this field, so older recipes still load),
  - everything else is byte-for-byte identical to v1.7 as pushed in commit 090a714 (CRLF kept; default tab Scan; always-on Live Process, Clear Display, warn-once Realtime check, Stage1 arrival check from the shared `inst_libs/physik_E861.py`); v1.7 is unchanged.
- Verification: v1.7 matched the pushed commit before copying; diff against v1.7 shows only the three version lines; Python compile and UI XML checks passed.

### v1.8 - Mercury iTC over Ethernet: test, and Scan devices offers the Ethernet address
- Date: 2026-11-16
- Ethernet test of the Mercury iTC (2026-11-16, read-only queries plus writes of the values already held; scripts outside the project):
  - PC port `Ethernet 2` 192.168.50.10/24 without gateway, direct link to the iTC at 192.168.50.100 (MAC 00-10-A5-20-24-A1, Oxford Instruments); TCP port 7020 open. IDN `OXFORD INSTRUMENTS:MERCURY ITC:134750012:2.6.04.000`; catalog `MB0.H1` (HTR), `MB1.T1` (TEMP).
  - With the shared `MercuryiTC` class and `TCPIP0::192.168.50.100::7020::SOCKET` (the library already handles SOCKET resources): setpoint, VLIM, PID state, temperature and heater % read correctly; 100 x (temperature + heater %) median 8.9 ms, max 91 ms, no error; setpoint (ramp off) and VLIM written back with their current values -> VALID, read back unchanged; a query after 3 min idle and a close/reopen work.
  - GUI path with the unchanged v1.8 code and the address typed into `iTC_res`: Conn. Instr. 0.7-0.9 s, LED on, Target T / HeaterLim / Auto PID synced, realtime display reads the temperature, Close Instr. disconnects.
  - Open issue (not fixed, outside the approved change): about 2-12 % of new Ethernet sessions are dropped by the iTC right after the connection is accepted, so the first query fails with VI_ERROR_IO and the session is lost (VI_ERROR_CONN_LOST). 40 sessions with the library's `clear()`: 5 failures; 40 without `clear()`: 2. Reopening the session recovered every case. Established sessions showed no errors. In the GUI it appears as an occasional "MercuryiTC connection failed"; pressing Conn. Instr. again connects.
  - The saved USB resource `ASRL11::INSTR` was not present during the test, and the VISA resource list was empty.
- Main change: Scan devices also offers the Mercury iTC Ethernet address, so it can be picked from the drop-down list instead of typed. VISA cannot list raw SOCKET resources, so the GUI checks the known address and any SOCKET address already entered by opening its TCP port.
- Details:
  - `ITC_SOCKETS = ('TCPIP0::192.168.50.100::7020::SOCKET',)` class constant next to `VISA_BOXES`.
  - New `reachable_sockets()`: for `ITC_SOCKETS` plus any `...::SOCKET` text in a VISA box (duplicates removed, order kept), `socket.create_connection((host, port), timeout=0.5)`; addresses that accept are returned, refused/unreachable or malformed ones are skipped. Only a TCP connect and close, nothing is sent; an open iTC session is not disturbed (checked).
  - `scan_devices()`: the answering SOCKET addresses are appended to the VISA list, so they appear in every VISA drop-down after the VISA resources; entered values are still kept. A missing iTC adds at most 0.5 s to Scan devices. No other network address is probed.
  - UI tooltips: `iTC_res` now names both forms (`ASRL11::INSTR` for USB/serial, `TCPIP0::192.168.50.100::7020::SOCKET` for Ethernet); Scan devices mentions the Ethernet address check.
  - Import added: `socket`. The shared `Oxford_mercuryiTC_Thread.py` is unchanged.
  - The same change is in OPTP v4.3.
- Verification: `OPTP_System/tests/test_v43_itc_ethernet.py <v1.8 .py>` passes: tooltips; with local TCP listeners and fixed VISA/Kinesis lists, Scan devices lists the answering SOCKET addresses after the VISA list in every VISA box, skips a refused and a malformed one, keeps the entered values (0.5 s), and drops an address whose port stopped answering; live: Scan devices offers the iTC address, it is picked from the list, Conn. Instr. reads MB1.T1/MB0.H1, the realtime display shows the temperature, Close Instr. disconnects. Python compile and UI XML checks pass; CRLF kept.

### v1.8 - Mercury iTC library: reconnect when an Ethernet session is dropped on open (shared `inst_libs/Oxford_mercuryiTC_Thread.py`)
- Date: 2026-11-16
- Main change: fixes the open issue noted in the previous entry. The shared `inst_libs/Oxford_mercuryiTC_Thread.py` now reconnects when the Mercury iTC drops a freshly opened Ethernet session, so Conn. Instr. on Ethernet no longer fails now and then.
- Details:
  - `MercuryiTC.open()`: the existing open/configure code moved unchanged into `_open_session()`. For a SOCKET resource, `open()` sends `*IDN?` right after opening; on VI_ERROR_IO or VI_ERROR_CONN_LOST it closes the session, prints `MercuryiTC Ethernet session dropped on open (...); reconnecting (n/3)...` and opens a new one, up to 3 attempts; the last error is raised if all fail. A timeout is raised at once without retry, so a silent instrument does not wait 3 x 5 s.
  - `viClear` (`clear()`) is no longer sent on SOCKET sessions: a fresh socket has nothing pending, and with it the drops were more frequent (5 vs 2 in 40 sessions; once `clear()` itself failed).
  - USB / serial / GPIB resources: one session, `clear()` and the 0.3 s wait exactly as before, no extra query. The library is shared by MO, OPTP, OPTP image and THz emission (all versions); only SOCKET resources behave differently.
- Verification:
  - Fake-VISA logic test (temporary script) 7/7: serial resource opens once with `clear()` and no query; Ethernet opens once with `*IDN?` and no `clear()`; one VI_ERROR_IO drop -> second session; CONN_LOST then IO -> third session; three drops -> VisaIOError raised with every session closed; timeout -> raised after one session; `open()` on an open session does nothing.
  - Real iTC: 160 new Ethernet sessions with open + catalog + temperature: 0 failures; one real drop (VI_ERROR_IO on session 48) was reconnected automatically. `open()` median 0.33 s.
  - `OPTP_System/tests/test_v43_itc_ethernet.py` on OPTP v4.3 and THz Emission v1.8, alternated for 3 rounds: 6/6 pass including the live part (before the fix, the live part failed 2 times in 19 runs with VI_ERROR_IO on the first query).

### v1.8 - Live Process saved to a daily file `LiveProcess_YYYY-MM-DD.txt`
- Date: 2026-11-18
- Main change: everything the Live Process box shows (print messages and errors since program start) is now also appended to `LiveProcess_YYYY-MM-DD.txt` in the data folder. Since v1.7 Live Process was display only by design, so nothing was left after the program closed. The box is unchanged (latest 1000 lines); the file keeps everything.
- Details:
  - `start_console_mirror()`: the mirror streams now call `mirror_console_text()`, which writes the text to the file (`write_console_file()`) and then sends it to the box as before.
  - `write_console_file()` runs on whichever thread printed, under one RLock shared by stdout and stderr. The file is `<dataSave_path>/LiveProcess_<date of writing>.txt`, opened in append mode and kept open; every write is flushed, so a crash or forced close loses nothing already printed. Text printed before `setup_data_folder()` sets the data folder (about 10 startup lines) is held and written first.
  - Each time the file is opened in a session, a header is written: a blank line, 72 `=`, `Session started YYYY-MM-DD HH:MM:SS - <window title>`, 72 `-`. Several sessions on the same day append to the same file.
  - The file follows the data folder: after it changes (a custom folder, or the new day folder that `runScan()` sets), the next print opens the file there with a new header. After midnight the text goes to a file named with the new date; until the next scan moves the data folder, that file is in the previous day's folder.
  - If the file cannot be opened or written (for example the folder was removed), one `Warning: could not write Live Process file ...` goes to the terminal and the box (written directly, not through print); printing carries on, and the file is tried again when the folder or the date changes.
  - `stop_console_mirror()` (on `aboutToQuit`) closes the file after handing the streams back. While the program runs, the day's file can be read (for example in Notepad) but not deleted or renamed.
  - ScanLog is unchanged and separate: Live Process text does not go into ScanLog, and ScanLog events do not go into the Live Process file. `ConsoleMirrorStream` code is unchanged (docstring updated).
  - UI: `scanProgressText` tooltip now "Console output of the program (print messages and errors) since it started, shown live; the terminal still gets the same text. Also appended to LiveProcess_YYYY-MM-DD.txt in the data folder (one file per day, everything kept). The box keeps the latest 1000 lines." Nothing else in the .ui changes.
  - The same change is in OPTP v4.3.
- Verification:
  - New `OPTP_System/tests/test_v43_live_process_file.py THz_emission_system/THz_emission_system_iTC_v1.8.py` (native Qt, isolated QSettings and data folder, no hardware) passes: tooltip; an existing day file is appended, not replaced; session header with the window title; the startup lines printed before the data folder is set are in the file, and the file body equals the terminal output and the box; GUI-thread, helper-thread and stderr prints are on disk before the event loop runs; 4 threads x 250 prints are all in the file in terminal order while the box keeps 1000 lines; a failed scan's print and traceback are in the file and the ScanLog file stays separate; a new data folder gets its own file, and going back appends with a second header; a date change writes the next day's file; an unwritable folder gives one warning, prints go on and the file resumes; `aboutToQuit` closes the file.
  - OPTP `tests/test_v42_live_process.py` run on v1.8 (temporary copy with the path changed) still passes: layout, title, 1000-line cap, startup/idle/scan output, GUI-thread updates, ScanLog file unchanged, streams restored on quit.
  - Python compile and UI XML checks pass; CRLF kept. No real instruments were operated.

### v1.9 - Created from v1.8
- Date: 2026-11-18
- Main change: copied the v1.8 Python/UI pair to `THz_emission_system_iTC_v1.9.py` / `THz_emission_system_iTC_v1.9.ui` as the base for the scan-speed changes below. Version strings: the .ui file the program loads, the window title `THz Emission Measurement System v1.9`, and the exported scan-config `application_version` `1.9` (import does not check it, so older recipes still load). v1.8 is unchanged.

### v1.9 - Shorter scan points: Stage2/rotaries move only when their target changes, one SNAP? per lock-in, Stage1 position from move_to(); Jog and Realtime off during scans
- Date: 2026-11-18
- Background: a THz_Scan on 2026-11-18 (lock-in TC 300 ms, wait 600 ms, Stage1 sweep with Rot2 at several angles) took about 1.13 s per point. About 0.70 s of that is fixed waiting (50 ms after MOV in the PI driver, the 600 ms lock-in wait, 50 ms between reading X and Y); the rest was not split up further (Stage1 arrival check and read-back, a Rot2 MoveTo and read-back at every point even at an unchanged angle, two GPIB queries, the HDF5 write). Three of the proposed changes were accepted and are in this version. Rejected and not changed: batching `h5_file.flush()`, and a shorter lock-in wait (TC multiple); the Stage1 arrival criteria are also unchanged.
- Details:
  - Stage2 and Rotary1/2/3: `move_active_stages()` now calls the new `_move_unless_there(name, device, target)`. It moves the axis and reads back its position only when the target differs from the one this device already reached in this scan; otherwise it returns the earlier read-back for the position display. `_execute_scan_logic()` clears `self._scan_axis_cache` at the start of each scan, so the first point of every scan moves every active axis (manual moves between scans cannot be missed). A move that raises leaves no entry, so the next point moves that axis again. The entry also holds the device object, so a reconnected device (a new object) always moves. Stage1 still moves at every point.
    - THz_Scan / 2D_THz (rotation outermost, Stage1 innermost): Stage2 moves once per Stage2 position and each rotary once per angle instead of at every point.
    - THz_pol (rotation innermost): the rotaries still move at every point because their angle changes at every point; Stage2 moves once per Stage2 position.
    - Repeat blocks: moving back to the initial positions also goes through `_move_unless_there()`, so an axis already there is not moved again.
  - Lock-ins: at each scan point, `l1x, l1y = self.lockin1.snap(1, 2)` (one `SNAP? 1,2` query; the SR830 takes X and Y at the same instant) replaces `get_x()`, `time.sleep(0.05)`, `get_y()`; the same for Lock-in 2. The wait before reading (`wait1`/`wait2`) and the error handling (both values 0.0 on an exception) are unchanged. The peak search still reads X only with `get_x()`.
  - Stage1: `physik_E861.LinearStage.move_to()` already returns the position it read (qPOS) when it judged the move complete. `move_active_stages()` and the peak search (`get_TDS_peak_pos()`) now report that value instead of calling `position()` again, one PI query less per point. The peak search only runs in 1D_THz, which this GUI does not offer (scan modes THz_Scan, 2D_THz, THz_pol); the change there is kept for consistency.
  - Jog buttons off during a scan: `set_ControlsEnabledDuringScan()` now also disables `QToolButton` widgets, which are the ten Jog buttons. Before, they stayed enabled during a scan (as in OPTP, MO and OPTP Imaging); in v1.8 a jog was undone by the next point's absolute move, but with the target check above a jogged Stage2/rotary would stay displaced while the data assumed the old position. They are enabled again with all other controls after the scan.
  - Realtime off during a scan (as OPTP since v3.5): `runScan()` unchecks `realtimeDisp1/2` and stops both Realtime timers after the instrument check and before the worker starts; they stay off after the scan until switched on again. Before, a Realtime display switched on before the scan kept querying the same SR830 from the GUI thread while the scan thread read it, so replies could be mixed up (in v1.8 possibly a wrong value without error; with `SNAP?` a parse error that leaves the point at 0). The lock-in charts still update from the scan data. A scan rejected by the instrument check leaves Realtime as it was.
  - Expected saving per point: 50 ms plus one GPIB query per active lock-in, one PI query, and, at points where they do not change, the Kinesis MoveTo and read-back of Stage2 and each active rotary. The rotary/Stage2 saving has not been timed on the hardware yet.
  - Observed while testing: a point skipped after a failed move kept the initial 0 of the THz datasets (not NaN), as in v1.8; changed to NaN in the next entry.
- Verification:
  - New `OPTP_System/tests/test_thz_v19_point_io.py` (offscreen, real scan worker, fake instruments that count every driver call; QSettings and data in a temporary folder) passes 23/23 on v1.9: THz_Scan 2 angles x 2 Stage2 x 4 Stage1 = 16 points: Stage2 4 moves and 4 read-backs (v1.8: 17), Rotary2 2 moves and 2 read-backs (v1.8: 17), Stage1 17 moves and no `position()` call; reported positions are Stage1's `move_to()` value and the last Stage2/Rotary2 read-back; each lock-in gets exactly 16 `SNAP? 1,2` and no `OUTP?`; no 0.05 s sleep; stored X/Y equal the snapshot at the planned positions for both lock-ins. 2D_THz and THz_pol: moves exactly at target changes (THz_pol: Rotary2 16 moves, Stage2 2). Two scans in a row with constant targets: each scan moves Stage2 and Rotary2 once. A Rotary2 move that fails: that point is not acquired, the next point moves Rotary2 again, Stage2 is not moved again. A failed read-back after a move: the next point moves and reads back again. A replaced device object moves again. Stage1 repeat 2 with Rotary1-3 coupled (32 points) and a calibration table (Rotary1 interpolated at the Rotary2 angles): every axis moves exactly when its target changes and all points are acquired. Realtime 1/2 switched on before a scan: unchecked and stopped at scan start, no `get_x`/`get_y` during the scan, still off afterwards. All ten Jog buttons disabled during the scan and enabled afterwards. The real `SR830.snap(1, 2)` sends `SNAP? 1,2` and parses the reply into two floats. Peak search: the shown Stage1 positions are the `move_to()` values and `position()` is not called.
  - The same test on v1.8 fails the v1.9 checks (Stage2 and Rotary2 17 moves, `get_x`/0.05 s/`get_y`), so it detects the old behaviour.
  - `OPTP_System/tests/test_v43_live_process_file.py` and OPTP `tests/test_v42_live_process.py` (temporary copy with the path changed) pass on v1.9.
  - Codex review (codex-cli 0.169.0-alpha, read-only, two rounds). Round 1 found the Jog and Realtime problems above, and gaps in the first version of the test; all three were fixed and the test extended. Round 2: both fixes confirmed on the normal scan path; no defect found in the scan-point changes, the target check, the retry after a failure, or the version strings.
  - Python compile and UI XML checks pass; CRLF kept. No real instruments were operated.
- Issues found by the Codex review round 2, present since v1.8 or earlier; both fixed in the next entry:
  - `on_handle_scan_error()` re-enables all controls as soon as the worker reports an error (for example a rejected scan plan), while the worker may still be finishing (`auto_block_after_scan()` moving the flip mount). In that window Jog, Realtime and Run are usable again; a second Run would replace a running `scan_Thread`.
  - `exitApp()`: `stopscan()` waits at most 2 s for the scan thread, then the instruments are closed even if the worker is still in a long move or read; answering No to the stop confirmation does not cancel the exit.

### v1.9 - Scan error and exit paths wait for the worker; points not acquired are NaN
- Date: 2026-11-18
- Main change: fixes the two issues found by Codex review round 2 (above), stores NaN instead of 0 for points that were not acquired, and fixes what Codex review round 3 found in these changes.
- Details:
  - Controls after a scan: they are enabled again only in the new slot `on_scan_thread_finished()`, connected to the worker's `QThread.finished` in `runScan()` (and listed in `_disconnect_scan_signals()`), i.e. once the worker's `run()` has returned. `on_handle_scan_error()` and `on_scan_finished()` no longer enable them. Before, a rejected scan plan re-enabled Run, Jog and Realtime while the worker was still running `auto_block_after_scan()` (flip mount), and every normal end enabled them twice. A scan refused before it starts (instrument check) never disables them, as before.
  - Exit during a scan: `exitApp()` no longer calls `stopscan()`. After the exit confirmation the whole main window is disabled until the program quits, so no scan, Goto T, Jog or second Exit can start while exiting (dialogs stay usable; `closeInstruments()` also processes events). The new `stop_workers_for_exit(timeout_s=30)` requests stop on the scan thread and the temperature-stabilization thread, and processes events until both have ended. It collects the running threads again on every pass: a scan that is inside `iTC_goto_targetT()` when the exit starts creates its stabilization thread afterwards, and that thread only watches its own stop flag. Only then are the instruments closed and the application quits. If a worker is still busy after 30 s (for example a long stage move), a dialog asks whether to keep waiting; No cancels the exit, the window becomes usable again (scan controls stay locked until the scan ends), and the scan still stops at its next checkpoint. The Stop button (`stopscan()`) is unchanged.
  - Points not acquired are NaN: the lock-in datasets are created with `fillvalue=np.nan` (as OPTP since v3.5), so a point skipped after a failed move and the points not reached after a stop are NaN instead of 0. A lock-in read error stores NaN for that lock-in's X/Y instead of 0.0. An inactive Lock-in 2 still writes 0.0 placeholders, as before. Offline analysis of THz data should use NaN-aware statistics (`np.nanmean` etc.).
  - FFT display: `update_TDS_FDS_chart()` computes no spectrum for a trace that contains a NaN point, instead of interpolating across the gap (which would draw a spectrum that was never measured), nor for a trace of fewer than 3 points. Before, a 1-point trace returned early and left the old spectra, and a complete 2-point trace made `DataProcess.thz_fft_calc()` raise IndexError (its uniform grid then has a single sample); 3 or more points always give it at least two samples. In every case the previous blue spectrum moves to red; a trace without a spectrum leaves the blue curve empty and prints why, so an old spectrum is not taken for the current trace. pyqtgraph reads an emptied curve back as `(None, None)`, so the red curve is emptied too when the previous trace had no spectrum. The TDS curve shows the trace with a gap; the stored data keep the NaN.
- Verification:
  - `OPTP_System/tests/test_thz_v19_point_io.py` extended, 38/38 on v1.9. New checks: controls disabled once at the start and enabled exactly once at the end, both on the GUI thread, for a normal end, a worker exception and a scan plan rejected in the worker (while its 0.8 s AutoBlock still runs, Run, all Jog buttons and Realtime stay disabled); a scan refused before start never disables them and leaves Realtime on. A failed move gives NaN in all four datasets; a Lock-in 1 read error gives NaN for its X/Y only. FFT display: the sweep with a NaN point gets an empty blue curve, which becomes an empty red curve after the next sweep; a trace with only two acquired points, a complete two-point trace and a single point raise nothing, show no spectrum, and red always holds the previous trace's spectrum (or nothing). Exit during a 2.5 s Stage1 move: the window is disabled, a click on Run starts no scan, a stabilization thread started after the exit began is asked to stop, the instruments are closed only after the scan and that thread have ended, then quit; the points not reached are NaN. Exit cancelled through `exitApp()` after the timeout: the window is usable again with the scan controls still locked, nothing is closed, the scan stops. `stop_workers_for_exit()` returns at once when no thread runs or none was created.
  - The same test on a temporary copy of v1.9 with the control, exit and NaN changes reverted fails 11 checks: controls enabled twice, 0 instead of NaN, controls enabled while the rejected plan's AutoBlock still ran, and the exit checks (the old exit closed the instruments while the worker was still in the 2.5 s move).
  - `OPTP_System/tests/test_v43_live_process_file.py` and OPTP `tests/test_v42_live_process.py` (temporary copy with the path changed; includes a scan that ends with an error) still pass on v1.9. Python compile passes; CRLF kept. No real instruments were operated.
  - Codex review round 3 (on the first version of these changes) found: a Run click possible while exiting, a stabilization thread created after the exit began not stopped, controls enabled twice, the FFT display failing with two finite points and interpolating across gaps, and an old spectrum left in the blue curve; all were fixed as described above. Round 4 confirmed the exit, stabilization-thread, controls and gap fixes, and found the remaining 1-point and complete 2-point FFT cases, also fixed above. Round 5 confirmed those two and found no other defect in the v1.8 -> v1.9 changes.
- Open point (not changed, a convention of all four systems): a lock-in that is not used in the scan (for example Lock-in 1 when only Lock-in 2 is active) is written as 0.0 placeholders, not NaN, as in OPTP, MO and OPTP Imaging; the TDS/FDS display, which follows Lock-in 1 X, then shows a zero trace. The ScanLog lists the lock-ins used.

### v1.9 - Lock-ins follow their 'active' box; Lock-in 2 alone waits wait2; an unused lock-in is NaN; a failed last point still updates the display; Clear Display also clears the Realtime traces
- Date: 2026-11-18
- Main change: a lock-in that is not used in the scan is stored as NaN instead of 0, and Clear Display also clears the two Realtime traces. The same changes are in OPTP v4.4, MO v3.0 and OPTP Imaging v2.1.
- Details:
  - Lock-in reads at a scan point: a lock-in is read only when its 'active' box is ticked (`lockin1_active` / `lockin2_active`, as OPTP since v3.5); before, a connected but unticked lock-in was still read. `runScan()` already refuses an active lock-in that is not connected.
  - With Lock-in 1 not active, Lock-in 2 now waits its full `wait2` before reading (as OPTP); before, the wait sat inside the Lock-in 1 branch, so Lock-in 2 alone was read right after the move.
  - The four readings start as NaN at each point, so a lock-in not used (for example Lock-in 1 when only Lock-in 2 is active) is stored as NaN instead of 0.0; this replaces the open point noted in the previous entry. The TDS/FDS display, which follows Lock-in 1 X, then shows no trace and no spectrum instead of a zero line.
  - A failed move skips only the acquisition of that point: the `continue` in the failure branch also skipped the end-of-trace TDS update, so when the last point of a trace failed, that trace was never shown and the previous spectrum stayed as the current one. The acquisition region (lock-in reads, HDF5 writes, per-point signals, flush) is now guarded by the move-success condition and the TDS emission after it runs for every point, with the NaN. The failure branch still breaks on a stop request.
  - Clear Display (`clear_lockin_display()`) also clears `realDisChart1` and `realDisChart2` (curve, buffer, index, view); a running Realtime display continues from index 0; the number boxes are kept. Tooltip: "Clear the Lock-in 1 and 2 X/Y traces and both Realtime traces".
- Verification: `OPTP_System/tests/test_thz_v19_point_io.py` 44/44: only Lock-in 2 used (Lock-in 1 connected but unticked, never read) gives NaN for Lock-in 1 and 16 waits of 30 ms before its 16 reads; a connected Lock-in 2 with its box unticked is never read and is NaN; Clear Display empties the four scan traces and both Realtime traces, keeps the number box, and the next Realtime update plots at index 0; the last point failing to move still gives as many trace updates as a clean scan, the last one containing the NaN and no spectrum (with the `continue`, a copy of v1.9 had one trace update fewer); the first point failing gives no error and the first trace contains the NaN. `test_rotary_coupling.py thz THz_emission_system/THz_emission_system_iTC_v1.9.py` 20/20 (its fake Stage `move_to()` now returns the position like the PI driver). Codex review of these additions: no defect found; its test remark (Lock-in 1 connected but unticked) was added. The failed-last-point change came from the MO / OPTP Imaging review; a Codex round on it found no defect.

### v2.0 - Realtime lock-in display read in a background thread at the wait time; its interval follows the wait box; real intervals logged
- Date: 2026-11-19
- Main change: new version copied from v1.9 (`THz_emission_system_iTC_v2.0.py` / `.ui`, title and recipe version 2.0). The Realtime display (`realtimeDisp1/2`) reads its lock-in in a background thread instead of a QTimer on the GUI thread; the Realtime interval now follows every change of the wait box, including the one made by the time constant and the multiplier; the real read intervals are printed in Live Process. The same change is in OPTP v4.5, MO v3.1 and OPTP Imaging v2.2.
- Cause (reported 2026-11-19: the Realtime interval looked random, sometimes fast, sometimes very slow):
  - The display interval was updated only by `wait1/2.editingFinished` (typing in the box) and by config import. `apply_lockin_parameter('Timeconstant')` (time constant or multiplier) sets the wait box with `setValue()`, which does not emit editingFinished, so the display kept its old interval (box 3000 ms, display still 200 ms). Scans were not affected: they read the box at each point.
  - The QTimer and the blocking GPIB query both ran on the GUI thread. Any other work there (power meter display, the other Realtime display, redraws, dialogs) delayed the tick; a missed tick is not made up and the delayed one fires as soon as the thread is free, so a very long interval is followed by a very short one. Measured with a fake lock-in (300 ms, 15 ms read): alone 302-320 ms; with a 400 ms GUI-thread block every second 23-672 ms.
- Details:
  - `RealtimeReader(QThread)`, one per Realtime chart, created by `ChartUpdater`: reads the channel (X) every interval, counted from the start of one read to the start of the next; a read longer than the interval is followed by the next one after the 2 ms pause below. It waits on an Event, which wakes at once when the interval changes or a stop is requested, and sleeps the last <= 20 ms with `time.sleep()` (Event waits run in ~15.6 ms steps on Windows). After every read it pauses at least 2 ms, so a GUI command waiting for the same lock-in gets it (the driver lock is not fair); after a failed read (for example a 1 s VISA timeout) the next read follows at least 1 s after the end of the failed read. Readings reach the GUI thread through the queued `reading` signal and `ChartUpdater.show_reading()` (number box and chart as before); at most 100 readings wait for the GUI thread (more are read and counted but not shown). Each reading carries the generation of its read (taken when the read starts); `show_reading()` drops a reading delivered after the switch was released, one of an earlier switch-on (generation changed by a restart), and one taken before Auto Zero (Auto Zero changes the generation after showing its own readback).
  - Interval log: every 50 intervals (at most one line every 10 s, for very short waits), when the interval changes and when the display is switched off, one line in Live Process and the daily LiveProcess file (medians with `statistics.median()`), for example `Realtime realDisChart1 (lockin1): 50 intervals, min 300 / median 301 / max 302 ms (set 300 ms); read time median 12 / max 15 ms`. Time without a connected lock-in, and the interval across an interval change, are not counted.
  - Warnings: a lock-in that is not connected prints one warning per streak (before: once per switch-on), and the display starts once it is connected, as before; a failing read prints one warning per failure streak (before: the timer slot raised on every tick) and the lock-in is retried 1 s after each failed read.
  - Wait boxes: `valueChanged` of `wait1/2` sets the Realtime interval, with keyboard tracking off, so a typed value counts when the edit is finished (Enter or leaving the box), and the mouse wheel, the arrow keys and the time constant / multiplier (`setValue()`) set it at once. Config import still sets it explicitly (its signals are blocked). The printed "Updated wait time to ... ms" is the box value after its 10000 ms limit, no longer time constant x multiplier.
  - `ChartUpdater`: no QTimer. `toggle(checked, wait=False)` starts or stops the reader; switching on while a stopped reader still finishes its last read waits for that read, so there is never more than one reader. `update()` no longer reads the device; it only adds a given reading (scan traces, Auto Zero, Realtime readings).
  - Scan start: `runScan()` releases both Realtime switches as before and now waits for a read in progress (`toggle(False, wait=True)`), so the scan starts with both lock-ins idle; the Realtime switches are disabled during the scan, as before.
  - Exit: `exitApp()` stops both readers (both are asked to stop, then waited for) before `closeInstruments()`. `aboutToQuit` also stops them (window close button); it is connected before the Live Process mirror connects its own `aboutToQuit` slot, so the readers' last report still reaches the Live Process box and file.
  - Close Instr.: `close_one()` clears the instrument reference before closing it, so a running Realtime reader stops using the lock-in instead of reporting a failed read on the closed session.
  - SR830 driver (`inst_libs/stanford_SR830.py`, shared by all systems and versions): `write()`, `query()` and `close()` hold an RLock per instrument address (shared by SR830 objects opened on the same address, e.g. both Lock-in boxes set to one instrument; compared without case and surrounding spaces), so the write and read of one query never interleave with another thread's command (GUI lock-in settings, Auto Zero, phase readback, the scan, the Realtime reader), and `close()` waits for a query in progress (at most the 1 s VISA timeout); `open()` holds the same lock, so its device clear cannot hit a query of another object on the same address.
- Verification:
  - New `OPTP_System/tests/test_realtime_reader.py thz` 27/27 (fake lock-ins, offscreen, temporary data folder): time constant and multiplier set the wait box and the interval for both lock-ins, also when the box clamps it, and the printed wait time is the clamped value; typing, and stepping (wheel, arrow keys), set it; reads run outside the GUI thread and every reading is plotted on the GUI thread; about 10 reads in 1 s at 100 ms; with the GUI thread blocked 250 ms of every 300 ms the intervals stay at 95-130 ms and all readings are plotted; 3000 -> 100 ms during the wait gives the next read at once; report lines every 50 intervals, at the interval change and at switch-off (counts add up; median of a 20 ms batch 18-24 ms); at a 0 ms wait the reads keep a 2 ms pause and no report line appears within 10 s; one warning per missing-lock-in or failing-read streak, failing reads 1 s apart, normal reads again after recovery; a failed read that took 1.05 s is followed by the next read 1 s after its end; the median of 10 and 30 ms is 20 ms; switched off during a 300 ms read: no further read and that reading is not plotted; on again during the last read: one reader, never two reads at once; a restart while readings of the old lock-in still wait for the GUI thread shows only the new lock-in's readings; Auto Zero during a Realtime read keeps its readback (0) and does not show the reading taken before the offset; with the reader reading back to back (200 ms reads) a GUI command on the same SR830 waits at most about one read; Close Instr. ten times while the display reads back to back: no read-failure warning; with the GUI thread blocked 1 s at a 1 ms wait at most 100 readings are shown afterwards; Exit: both readers ended and no read in progress when the instruments close; window close (`aboutToQuit`) stops them and their last report is in the LiveProcess file; SR830: queries and writes from three threads, two of them through objects on the same address, never overlap, `close()` waits for a query, `open()` of a second object on the same address does not clear the device during a query of the first. On v1.9 the same test fails 15 of 27 (the driver checks pass, the driver being shared). Copies of v2.0 with one fix reverted each (no 2 ms pause, no 1 s retry, no queue limit, no 10 s report limit, old close order, old `aboutToQuit` order, `editingFinished` only; no generation check, retry counted from the read start, upper median, a lock per SR830 object, `open()` without the lock) each fail the corresponding check.
  - `test_thz_v19_point_io.py THz_emission_system/THz_emission_system_iTC_v2.0.py` 44/44. Adapted: Realtime state is the reader thread from this version (the QTimer before); Realtime reads (reader thread) take 300 ms in the Realtime-before-a-scan scenario, and the readers must have ended when `runScan()` returns (a copy without `wait=True` fails); lock-in reads are counted after the scan's first SNAP?; the Clear Display check gets its Realtime readings through the reader (with a 10 s interval, so exactly one reading). The adapted test still passes on v1.9 (44/44). `test_rotary_coupling.py thz` (path of v2.0) 20/20; `test_v43_live_process_file.py` (path of v2.0) passes.
  - `test_lockin_controls.py` (default OPTP v3.9, real SR830 class with fake sessions) 46/48 with both the old and the new driver: the two Phase "leaving the field commits exactly once" checks fail the same way before this change. `test_lockin_controls.py thz` 34/34.
  - Review: Codex could not run (its login had expired); two independent agent reviews (THz v2.0 with the driver, and the port to the other three systems) found no high or medium defect. Their low findings were fixed as described above: GUI commands starved by back-to-back reads (2 ms pause, 1 s retry), the read-failure warning on Close Instr., the last report missing from the LiveProcess file on window close, wheel/arrow-key changes not applied, the unclamped printed wait time, unbounded queued readings and report lines at very short waits, the two readers waited for one after the other at exit, the report at an interval change printed only at the next read, and untested scan-start wait / close order. That review's remaining remark (a Realtime reading taken before Auto Zero could replace Auto Zero's readback) was fixed after the Codex review below.
  - Codex review (two rounds in parallel, after the agent reviews): no high defect. Found and fixed: readings of an earlier switch-on still queued were shown after a quick restart (generation per reading); the 1 s retry was counted from the start of the failed read, so a read that timed out after more than 1 s was retried after 2 ms (now from its end); two SR830 objects on the same address had separate locks (now one lock per address, also held by `open()` for its device clear, found in the Codex re-check); the median of an even number of intervals took the upper middle value (now `statistics.median()`). The remaining remarks are accepted: `QThread.wait()` in `runScan()`, a restart and Exit can pause the window for one read in progress (at most the 1 s VISA timeout); the tests use fixed timings (their bounds were widened: 90 % of the intervals <= 130 ms and none >= 180 ms with the blocked GUI thread, and one reading in progress at switch-off may be unshown).
  - Python compile passes; CRLF kept. No real instruments were operated.

### v2.0 - Windows x64 packaged test application
- Date: 2026-11-21
- Published the single-file executable under `releases/THz_emission_system/v2.0/windows-x64/` with its SHA-256, PyInstaller specification and pinned build dependencies. Release executables use Git LFS. (Corrected 2026-12-11: the executable is not in Git; `.gitignore` excludes `releases/**/*.exe`, as the commit of these release files states. The `.gitattributes` LFS rule for it is never reached.)
- The executable loads bundled scan modules, instrument wrappers, Qt UI and icons. Its default data and Live Process log folder is `THz_emission_Data` beside the executable. The source entry point continues to use the repository's data folder. Kinesis is required at startup; PI GCS and VISA are required for their respective hardware.
- Verification: copied the standalone executable outside the repository and started it from a different working directory without Python or Qt on PATH. Verified the native v2.0 window title, daily Live Process file and normal close (exit code 0); the log survived shutdown. Checked the packaged UI, Qt plugins, CLR bridge and driver/scan modules. The source scan regression suite passed 44/44 using simulated instruments. No physical instruments were operated.

### ThorlabsStage v1.0 - THz Emission v2.0 with Stage1 on a Thorlabs Kinesis stage and controller
- Date: 2026-12-03
- Main change: new program `THz_emission_system_ThorlabsStage_v1.0.py` / `.ui`, copied from THz Emission v2.0 (the current working copy, including the changes for the packaged single-file build). Stage1 is the Thorlabs Kinesis stage and controller that OPTP uses as Stage1 (`thorlabs_LinearStage_BBD202.LinearStage`, the driver THz Emission already uses for Stage2) instead of the PI N-565.360 on the E-861. Defaults: controller SN 73854033, channel 1; Lock-in 1 at GPIB0::3::INSTR (as in v2.0). Everything else is as in v2.0.
- Details:
  - Conn. Instr.: `LinearStage(serial, channel, poll_ms=250, enable_state_guard=True, enable_wait_timeout_ms=5000, enable_retry_count=2, enable_poll_interval_ms=100)` and `home_with_guard(60000)`, as OPTP; a homing failure closes the opened stage, and a failure while the driver starts the channel is undone by the driver itself (below). The PI driver import is removed.
  - Shared Kinesis linear-stage driver (`inst_libs/thorlabs_LinearStage_BBD202.py`): when the channel start fails after the controller was opened or reused (GetChannel, enable, settings), the constructor now calls `close()` before raising, so the controller's reference count and connection are given back. Before, the caller got no object to close, and the controller stayed connected after every later Close Instr. (also OPTP Stage1/Stage2, OPTP Imaging and THz Stage2 use this driver). A failure on a channel that another open `LinearStage` object already uses (for example Stage1 and Stage2 set to the same controller and channel by mistake) leaves that object's polling running: the driver counts the open (physical) objects per (serial, channel); the channel start and the count, and in `close()` (also used by that failure cleanup) the uncount and the decision to stop the polling, run under the per-controller start lock, and the polling is stopped only when no other open object uses the channel. So closing one of two objects on a channel, or the cleanup of a failed start while another object starts or uses the channel, no longer stops the other one's polling (before, every `close()` stopped it). A second `close()` of the same object does nothing (before, it gave back the controller reference again and could disconnect another channel of the same controller). A simulated object has its own device and is not counted; the start lock of a controller is taken with `setdefault()`, so two threads get the same lock. Not covered: two objects that open a controller for the very first time at the same moment from two threads (the controller cache and reference count are outside the start lock); the GUIs open their stages one after the other on one thread.
  - Stage1 position: the Kinesis `move_to()` returns nothing, so the scan point and the peak search read the position back with `position()` after every Stage1 move (v2.0 used the position returned by the PI driver). A failed move or read-back in the peak search still skips that position, as in v2.0.
  - Inst. Config.: label "Stage1 (Thorlabs)" and the OPTP tooltips; `Stage1_res` is a Kinesis box, so Scan devices lists the Kinesis serials for it. The connection settings are stored under `THz_emission_system_ThorlabsStage` instead of `THz_emission_system` (where v2.0 keeps the PI serial in `Stage1_res`), so the first start shows the defaults and the two programs do not overwrite each other's Stage1 setting.
  - Stage1 ranges for the OPTP stage: iPos1 0-220 mm (default 110 mm, as OPTP v4.5), Move to -50-220 mm and current position -220-220 mm (OPTP: up to 210 mm, which would cut a position iPos1 allows), Jog step up to 210 mm as OPTP (v2.0: -26-26 mm for the PI stage). A scan still checks the planned positions against the travel the controller reports.
  - Window title "THz Emission Measurement System (Thorlabs Stage1) v1.0". Recipes keep the `THz_Emission.scan_config` format (application version "ThorlabsStage 1.0"), so they can be exchanged with v2.0 within the box ranges. Data, ScanLog and LiveProcess files go to `THz_emission_Data` as for v2.0.
- Verification:
  - New `OPTP_System/tests/test_thz_thorlabs_stage1.py` 18/18 (offscreen, fake Kinesis driver, temporary settings and data): defaults (SN, channel, Lock-in 1 address, title, label); Stage1 ranges; Conn. Instr. creates the driver with the SN, channel and OPTP parameters and homes it; the settings file is `THz_emission_system_ThorlabsStage.InstrumentConnections.ini` (not the v2.0 one) and the saved SN is restored; Move to calls `move_to()` and reads the position back; Jog calls `move_by()`; Scan devices offers the Kinesis serials for Stage1 and keeps the setting; Close Instr. closes Stage1; a homing failure leaves Stage1 closed and releases the controller. On v2.0 the same test fails.
  - `test_thz_v19_point_io.py` with the path of this version 44/44: for this version its Stage1 fake behaves like the Kinesis driver (`move_to()` returns nothing) and one position read per Stage1 move is expected, in the scan points and the peak search; on v2.0 it still expects none (44/44). `test_realtime_reader.py thz` (path of this version) 27/27, `test_rotary_coupling.py thz` 20/20, `test_v43_live_process_file.py` passes.
  - `test_thz_thorlabs_stage1.py` also checks the driver: a channel start that fails after the controller was opened gives back the reference and disconnects it; a reconnect then closes cleanly; a failure on a controller shared with another channel leaves that channel connected; a failed second object on the same channel leaves the first one polling and connected; closing one of two objects on a channel keeps the other one polling and the last close stops it; closing one object twice leaves another channel of the controller connected; the count and every StopPolling decision run under the start lock (a start lock that records its owner thread); A fails first and B starts the same channel during the cleanup of A: B keeps polling (event-synchronized, A holds the lock first, both threads must end); a simulated object is not counted. Copies of the driver with close() outside the lock, the count outside the lock, close() always stopping the polling, no second-close guard, or simulated objects counted each fail their checks.
  - Codex review: no high defect. Found and fixed: the leaked controller reference after a failed channel start (driver, above) and the 210/220 mm range mismatch; the re-check found that this cleanup stopped the polling of another object on the same channel (fixed, above) and the broken default path of `test_thz_v19_point_io.py` after v1.9 moved to old_version (now PIStage v2.0); the next checks found the count outside the start lock (a concurrent start), the second `close()`, the polling decision after a failure taken outside the start lock, a normal `close()` stopping the polling of another object on the channel, and simulated objects counted with physical ones (all fixed, above), plus the first-open race of the controller cache (pre-existing, not reachable from the GUIs, left as noted above). Not changed, as in v2.0: the peak search does not check its two search windows against the travel beforehand (positions outside are skipped); a Stop waits for the current Stage1 move.
  - Python compile passes; CRLF kept. No real instruments were operated: the stage travel, homing and channel 1 of controller 73854033 still have to be checked at the instrument.

### PIStage v2.0 - THz Emission v2.0 renamed
- Date: 2026-12-03
- Main change: `THz_emission_system_iTC_v2.0.py` / `.ui` renamed to `THz_emission_system_PIStage_v2.0.py` / `.ui` (git mv), beside `THz_emission_system_ThorlabsStage_v1.0` for the Thorlabs Stage1. The program is unchanged except the name of the .ui file it loads; window title, settings name (`THz_emission_system`) and data folder stay. References updated: README, the default THz file of `OPTP_System/tests/test_realtime_reader.py`, and the entry script name (`stem`) in `releases/THz_emission_system/v2.0/THz_emission_v2.0.spec`. Earlier entries keep the old file name.
- Verification: `test_thz_v19_point_io.py`, `test_realtime_reader.py thz`, `test_rotary_coupling.py thz` and `test_v43_live_process_file.py` with the new path pass.

### Scan devices button: pressed effect like Run (PIStage v2.0 and ThorlabsStage v1.0, in place)
- Date: 2026-12-03
- Main change: the Scan devices button (`scanDevices`, Inst. Config. tab) of `THz_emission_system_PIStage_v2.0.ui` and `THz_emission_system_ThorlabsStage_v1.0.ui` gets the property `mytype = clickable_button`, so the window style sheet's `*[mytype=clickable_button]:pressed` rule (orange background, inset border) shows while it is pressed, as for Run, Stop and Conn. Instr. The rule only styles the pressed state; the button looks and sizes as before otherwise. No code change.
- Verification: the GUI loaded offscreen (temporary settings and data); pressed, Scan devices shows the same colour as Run (RGB 245, 212, 145); not pressed, the same grey as before.

### ThorlabsStage v1.1 and PIStage v2.1 - Live Process on the main measurement page; tidier Scan tab
- Date: 2026-12-03
- Main change: new versions copied from ThorlabsStage v1.0 and PIStage v2.0 (`THz_emission_system_ThorlabsStage_v1.1.py` / `.ui`, `THz_emission_system_PIStage_v2.1.py` / `.ui`), so that the running scan can be followed on the Scan tab without switching to the second tab, and the window is less crowded. Only the .ui changes; the program code differs from v1.0 / v2.0 in the .ui file it loads and the recipe's application version ("ThorlabsStage 1.1", "2.1"; only written, never compared, so recipes are still exchanged with v1.0 / v2.0). Settings and data folder are unchanged.
- Details (the same in both versions; the state of the second commit of the day, see "Revisions" below):
  - Live Process (`scanProgressGroup` with `scanProgressText`) moved from below ScanLog on the Inst. Config. & Log tab to below the six plots of the right-hand column (Lock-in 1/2 X and Y, time and frequency domain), in a new vertical splitter (`rightSplitter`: `plotsArea` with the six plots above, Live Process below; the divider can be dragged and Live Process collapsed). Live Process is therefore visible on both tabs. ScanLog alone fills its column on the second tab. The Live Process box itself (read-only, 1000-line limit, tooltip, daily LiveProcess file) is unchanged.
  - Live Process 8 lines high: maximum height 158 px for the box and 122 px for its text (8 lines of Consolas 9 pt, 14 px each, plus margins); the text limit also makes the box ask the splitter for that height, so the six plots get the rest. The divider can make Live Process smaller or collapse it, not higher. Without these limits the splitter gives Live Process about 13 lines and the six plots only 69-79 px; with the box limit alone the splitter keeps that space and leaves it blank under the box.
  - Upper part of the right-hand column lowered so that Live Process shows 8 lines without lowering the six plots: polarisation chart (`polChart`) at most 150 px (v1.0: 165 / 178 px when the window opens / maximised), Mercury iTC box (`groupBox`) at most 178 px, Temperature Scan box (`groupBox_2`) at most 334 px (temperature list `T_list` 233 px).
  - Scan tab, height: the Lockin 1/2 realtime charts (`realDisChart1/2`) are 96 to 126 px high (minimum 96 px, maximum 126 px), the Lockin 1/2 boxes at most 236 px (vertical size policy Expanding, as in v1.0). Four blanks (`scanTabGap_1` ... `scanTabGap_4`) sit between the five rows of the Scan tab (Lockin, Flip Mount / Power Meter, Stage, Rot1 / Rot2, Rot3 / General Config; grid rows renumbered 0, 2, 4, 6, 8, blanks in rows 1, 3, 5, 7) with row stretch `100,1,0,1,0,1,0,1,0`: when the window gets taller the Lockin row takes the extra height first until the realtime charts reach 126 px, and the rest goes evenly into the four gaps; the other boxes keep their height. Gaps when the window opens / at 1920 x 1032 / at 1920 x 1130: 8-9 / 15-16 / 40 px.
  - Bottom edges level: the bottom margin of the Scan tab page layout (`gridLayout_25`) 11 -> 0 px and the bottom margin of the right-hand column (`verticalLayout_49`) 0 -> 4 px (the tab frame below the page is 4 px), so the bottom edges of Rot3, General Config and Live Process are level (before: General Config 15 px higher than Live Process). Rot3 (`rotary3Group`) vertical size policy Maximum -> Preferred, so it fills its row like General Config (it was 197 px high in the 202 px row and centred in it: top 2 px lower, bottom 3 px higher than General Config).
  - Title kept, 30 -> 18 pt, its layout margins removed (title area about 86 -> 47 px high).
  - Scan progress readouts of Stage1, Stage2 and Rot1-3 (16 boxes, `stage1CurrScan` ... `rot3CurrPos`): label above the box as in v1.0, labels unchanged; the boxes are read-only without arrow buttons and have a grey background with a light border (new window style sheet rule `*[mytype="readout"]`, property `mytype = readout` on the 16 boxes), so they no longer look like input boxes. The program still sets them (`setValue()` is not affected by read-only); typing, the wheel and the arrow keys no longer change them.
  - `groupBox_2` titled "Temperature Scan" (was the Designer default "GroupBox"). The empty, unused "Tab 1" (`configTab1`) of the configuration tabs on the second tab removed; "PM config" remains.
  - Window title "... v1.1" / "... v2.1". Minimum window size 1556 x 960 (v1.0: 1556 x 964); the size stored in the .ui 1661 x 973 -> 1661 x 993, so the window opens at 1661 x 993, as before (that was its minimum before the bottom margin was removed and the realtime chart minimum lowered).
  - Chart heights in px, when the window opens / at 1920 x 1032 (maximised on a 1920 x 1080 screen), v1.0 in brackets: realtime 117 / 126 (64 / 118); polarisation 150 / 150 (165 / 178); Lock-in X and Y 99 / 110-111 (130 / 139); time and frequency domain 149 / 165 (195 / 209). Chart widths as in v1.0. Live Process: 8 lines of about 104 / 130 characters (Consolas 9 pt). At the minimum window size (1661 x 960): realtime 96, Lock-in X and Y 89-90, time and frequency domain 135 px, Live Process 8 lines.
  - The two .ui files were written by a script (xml.etree) from the v1.0 / v2.0 .ui; the same script writing an unchanged file reproduces the original byte for byte, so the diff to v1.0 / v2.0 holds only the changes above (440 lines added, 205 removed, for each, most of them re-indented blocks: Live Process and the six plots moved one level). New elements are indented as Designer writes them. CRLF kept.
- Revisions the same day, before use:
  - First layout: Live Process across the full width at the bottom of the window, under both tabs. Its height came out of the Scan tab, whose only stretchable parts are the realtime charts: they were squeezed to 55 px, almost no room for the trace, and the right-hand plots lost 16-24 px. The real program window (fake instruments) was then measured for v1.0, that layout, Live Process under the right-hand plots, and Live Process back on the second tab; the right-hand placement was chosen. A version that set the Live Process height from the program code was withdrawn: these versions change the .ui only.
  - First commit (45f1829): Live Process under the right-hand plots, 6 lines (box 130 px, text 94 px); realtime charts fixed at 118 px (uncapped they grew to 188 px), Lockin 1/2 boxes no higher than their contents (vertical policy Maximum) and a stretchable blank (`scanTabBottomSpacer`) at the bottom of the Scan tab; readouts on one line beside their labels (labels shortened and right-aligned, Step NO. and Rep. Scan moved onto the same line in the Rot rows), which made the window at least 1749 px wide.
  - Then: the one-line readouts crowded the Stage boxes and left the bottom of the left column blank, so the readouts went back to two lines as in v1.0 (still read-only and grey); `scanTabBottomSpacer` replaced by the four gaps; polarisation chart, Mercury iTC and Temperature Scan boxes lowered and Live Process 6 -> 8 lines; a realtime chart maximum of 136 px was tried and looked too tall (Lockin boxes 246 px), lowered to 126 px; bottom edges levelled and Rot3 made to fill its row; realtime chart minimum 118 -> 96 px (range 96-126 px), so the window can be made lower (minimum height 982 -> 960 px) while the size it opens at and the heights there stay as they were (realtime 118 -> 117 px) (all as described above).
- Verification:
  - New `OPTP_System/tests/test_thz_main_live_process.py` (path of the GUI .py; native Qt platform with the window kept off screen, so the sizes use the real fonts; no hardware; temporary settings and data): ThorlabsStage v1.1 17/17 and PIStage v2.1 17/17 - title 18 pt and window title version; the six plots and Live Process in the right-hand splitter; Live Process not on the second tab, ScanLog still there; Live Process box unchanged; when the window opens (1661 x 993) and at 1920 x 1032: Live Process below the six plots in the right-hand column, visible on both tabs, 8 lines; Rot3 and General Config with the same top and bottom, the bottom level with Live Process; every chart at least as high as listed in the test (realtime 96 px, polarisation 150 px, the six right-hand plots this layout's height less 5 px); realtime charts at most 126 px, gaps between the Scan tab rows even within 1 px; at 1920 x 1032 the realtime charts at 126 px while the other rows keep their height and the Scan tab its top and bottom margin, the rest in the gaps; readouts read-only, without arrows, grey (238, 238, 238) while an input box stays white; the program sets a readout, typing and the arrow key do not; each readout label directly above its own box; all 150 `self.ui` names used by the program exist. On ThorlabsStage v1.0 and PIStage v2.0 the same test passes 5/17. The first layout above measured 55 px for the realtime charts, below the test's minimum.
  - Existing tests with the path of v1.1 / v2.1, run on the layout of the first commit (45f1829): `test_thz_thorlabs_stage1.py` (v1.1) 18/18; `test_thz_v19_point_io.py` 44/44 (v1.1) and 44/44 (v2.1); `test_realtime_reader.py thz` 27/27 and 27/27; `test_rotary_coupling.py thz` 20/20 and 20/20; `test_v43_live_process_file.py` passes for both. `test_v42_live_process.py` checks OPTP v4.2 only and does not apply. Not run again after the later revisions, which change sizes, blanks, margins, size policies and the arrangement of the readouts but no widget name (all 150 names checked by the new test).
  - Test environment on this computer: the Python 3.13 here has both PyQt6 6.9 and PySide6 6.10, and pyqtgraph 0.13.7 loads PyQt6 when `PYQTGRAPH_QT_LIB` is not set; the PySide6 import on the next line of the program then fails ("DLL load failed while importing QtWidgets"), for every version including v1.0 / v2.0. The tests therefore ran with `PYQTGRAPH_QT_LIB=PySide6` (the new test sets it itself). The PI library `pipython` is not installed here, so the PIStage files were loaded with an import-only stand-in for it (the tests use fake stages; the new test brings its own stand-in). No real instruments were operated.

### ThorlabsStage v1.2 - Lock-in 1/2 connection LEDs; 'active' boxes on the Sensitivity line; Lock-in and Live Process height limits from their contents
- Date: 2026-12-05
- Main change: new version `THz_emission_system_ThorlabsStage_v1.2.py` / `.ui`, copied from ThorlabsStage v1.1 together with the user's Designer edits of the Lock-in 1/2 boxes: the 'active' boxes (`activeLockin1/2`) moved from the readout row to the settings row, connection LEDs `Lockin1_connect` / `Lockin2_connect` (25 x 25 px) in their old place, maximum widths Sensitivity 99, TimeConst 66, Wait 50, readout 99, Auto Zero 80, Realtime 88 px (iRot boxes 60 px). The LEDs now work like the other connection LEDs, the two Lock-in boxes have one layout, and the layout was measured and fixed in the environment the program runs in (conda env `opto_test`: PySide6 6.11.0, Qt style windows11, pyqtgraph 0.14.0). Window title "... v1.2", recipe application version "ThorlabsStage 1.2"; settings and data folder as in v1.1.
- Details:
  - LEDs (.py, as `stage1Led`, `PMLed`, `FM_connect`, `mercuryiTCLed`): off in the LED init block; on in `connect_lockin()` once the lock-in has opened and answered *IDN?, followed by `QApplication.processEvents()`; off in `closeInstruments()` (`close_one()` now gets `'Lockin1_connect'` / `'Lockin2_connect'`), also when `close()` raises and on exit (`only_active=False`). A failed open or *IDN? leaves the LED off; "already connected" leaves it on. `self.lockin1/2` are set or cleared nowhere else; no polling, as for the other instruments. Tooltips (copied from the flip mount LED before): "Lock-in 1 connection / On: Lock-in 1 is connected. / Off: not connected. Tick the box above and press Conn. Instr. to connect." (Lock-in 2 alike).
  - 'Active' boxes: each in its own first column of the settings row (`activeLockin1Column` / `activeLockin2Column`, spacing 0): a horizontal spacer of the label height (`activeLockin1Spacer` / `activeLockin2Spacer`, 25 x 16 px) above the box, as `verticalLayout_50` does for the X multiplier. With the default font the box's centre is on the centre of the Sensitivity box: box 25 x 24 px at the top of the Sensitivity box, centres 150.0 / 150.5 px (PySide6 6.10: box 16 px high, centres 177.0 / 177.5 px). The spacer has a fixed 16 px label height, as in the X column, so with a larger application font the alignment is approximate: with 12 pt the label is 21 px high and the box's centre is 1.5 px above the centre of the Sensitivity box (found in the Codex review; accepted, not fixed). Before, the box was centred on both lines of the row (8-8.5 px above the centre of the Sensitivity box; in Lock-in 2 24 x 41 px, vertical policy Preferred). The box is 25 px wide (fixed, as the LED; before 29-35 px in Lock-in 1, stretch 1), so the LED below it is in the same column (same x and width; LED centre 23.5 px, tick box 15-31 px, centre 23.0 px).
  - The two boxes are identical: settings rows stretch `0,4,3,1,2` (were `1,4,3,1,2` / `0,3,3,1,2`), readout rows `0,12,8,15,15` (were `8,12,8,15,15` / `0,12,8,15,15`) with the default spacing in both (Lock-in 1 had 2 px, from before v1.0), box layouts `4,3,1` (Lock-in 2 had `4,2,1`, also from before v1.0; the middle row has a fixed height, so this changes nothing visible). The fixed-width first column (box / LED) has stretch 0. With equal spacing the readout box starts where the Sensitivity box starts (both 99 px wide). Left as they were: the X columns differ in their spacer's width hint (66 / 20 px) and the X label's maximum width (20 / 30 px), which changes nothing on screen (both boxes measured alike).
  - LED size 25 x 25 px, as the Stage1/2, rotary, flip mount and power meter LEDs. It does not change the readout row: 27 px (minimum and hint; up to 30 px from the buttons' 30 px maximum) as in v1.1; PySide6 6.10: 25 px (30) as in v1.1. Settings row 41 px (6.10: 39) as in v1.1.
  - TimeConst boxes: maximum width 66 -> 76 px. At 66 px the windows11 style cut 12 of the 20 time-constant labels ("100 ms" showed as "100 r"; 4 labels with PySide6 6.10). Measured by drawing each label at the box width and in a 400 px box and comparing the text pixels: from 76 px all labels are drawn in full (6.10: 69 px). The other maximum widths are kept: Sensitivity needs exactly 99 px for its longest labels (6.10: 92 px), Wait 47 of 50 px ("10000"), readout 85 of 99 px ("-1.2345e-05"; 96 px at the minimum window width), X multiplier 44 of 52 px, Phase 60 px (minimum 60, 64 px at the minimum window width), button texts "Auto Zero" / "Realtime" 58 / 50 px in 76 / 84 px.
  - Height limits from the contents: with PySide6 6.11 the windows11 style makes the controls 2-3 px higher than 6.10 (combo boxes 25, buttons 27, line edits 26 px, group margins 11 px), and the fixed limits of v1.1, measured with 6.10, no longer fit: the Lock-in boxes need 240 px for 126 px realtime charts (limit 236 px), Live Process needs 160 px for its 8 lines (limit 158 px). The charts stopped at 122 px and Live Process ended 2 px above Rot3 / General Config, also in committed v1.1 and PIStage v2.1 (`test_thz_main_live_process.py` 14/17 there with opto_test; 17/17 with the PySide6 6.10 Python on PATH, where v1.1 had been measured). The fixed maxima of `lockin1Group`, `lockin2Group` and `scanProgressGroup` are replaced by `sizeConstraint = SetMaximumSize` on their layouts (`gridLayout_22`, `gridLayout_21`, `scanProgressLayout`): the limit is now the contents' maximum, 240 / 160 px with 6.11 and 236 / 158 px with 6.10 (the v1.1 values).
  - Scan tab row stretch (`gridLayout_24`) `100,1,0,1,0,1,0,1,0` -> `1000,1,0,1,0,1,0,1,0`: with 100 the four gaps took 4/104 of the variable height also while the realtime charts were below 126 px; at 1920 x 1032 with 6.11 that left the Lock-in row at 236 of 240 px. With 1000 the gaps get less than 1 px until the charts reach 126 px and then the rest, evenly, as intended in v1.1.
  - Window size stored in the .ui 1661 x 1049 (Designer edit) -> 1661 x 994. The program opens the window with `show()`, not maximised: 1049 px plus the 32 px title bar and border (caption 23 + frame 4 + padding 4, border 1 px) is more than the 1032 px usable height of the 1920 x 1080 screen with the taskbar, and more than the screen. 994 px is the minimum height with 6.11 (v1.1, stored as 993 px, also opened at 994 px there), so the window opens at exactly the stored size and fits (1026 px). Minimum window size unchanged: 1604 x 994 (6.10: 1556 x 960). Maximised on this screen the client area is 1920 x 1009 px (`SM_CYFULLSCREEN`), not the 1920 x 1032 that the layout test uses; there the realtime charts are 110 px high (v1.1: 102 px).
  - `scanLogsColumn` stretch `1,1` -> `1` (Designer re-save) matches its single item (ScanLog; the second value was left over in v1.1).
  - Sizes measured with opto_test (PySide6 6.11), native Qt platform, window off screen; positions in px within the Lock-in box:

    | | v1.1 (committed) | v1.2 as edited in Designer | v1.2 |
    | --- | --- | --- | --- |
    | minimum window | 1604 x 994 | 1604 x 994 | 1604 x 994 |
    | window when opened | 1661 x 994 (.ui 993) | 1661 x 1049 | 1661 x 994 |
    | realtime charts, opened / 1920 x 1032 | 96 / 122 | 122 / 122 | 96 / 126 |
    | Lock-in boxes, opened / 1920 x 1032 (limit) | 207 / 236 (236) | 236 / 236 (236) | 207 / 240 (240, contents) |
    | Scan tab gaps, opened / 1920 x 1032 | 6 / 8-9 | 12-13 / 8-9 | 6 / 7-8 |
    | Live Process (limit); its bottom / Rot3 bottom, opened | 158 (158); 958 / 960 | 158 (158); 1013 / 1015 | 160 (160); 960 / 960 |
    | settings row; readout row min-max | 41; 27-30 | 41; 27-30 | 41; 27-30 |
    | active box Lockin 1 / 2 (x, y, w, h), opened | in the readout row (11, 170, 34, 24) / (11, 169, 34, 27) | (11, 156, 31, 24) / (11, 148, 24, 41) | (11, 138, 25, 24) both |
    | LED (x, y, w, h), opened | - | (11, 197, 25, 25) | (11, 170, 25, 25) |
    | x of Sensitivity / readout box, Lockin 1 / 2 | 11 / 47, 11 / 51 | 48 / 38, 41 / 42 | 42 / 42 both |
    | settings row stretch, Lockin 1 / 2 | `3,3,1,2` / `3,3,1,2` | `1,4,3,1,2` / `0,3,3,1,2` | `0,4,3,1,2` both |
    | readout row stretch (spacing), Lockin 1 / 2 | `5,12,8,15,15` (2) / same (6) | `8,12,8,15,15` (2) / `0,12,8,15,15` (6) | `0,12,8,15,15` (6) both |
    | box layout stretch, Lockin 1 / 2 | `4,3,1` / `4,2,1` | `4,3,1` / `4,2,1` | `4,3,1` both |
    | Scan tab row stretch | `100,1,0,1,...` | `100,1,0,1,...` | `1000,1,0,1,...` |
    | TimeConst box width, Lockin 1 / 2, opened | 116 / 122 | 66 (labels cut) | 76 |
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data):
  - New `OPTP_System/tests/test_thz_lockin_leds.py` 19/19 (also 19/19 with the PySide6 6.10 Python): when the window opens, at its minimum size and at 1920 x 1032, in both Lock-in boxes the active box is the first column of the settings row under a spacer of the label height, on the line of the Sensitivity box (centres within 1 px), the LED below it in the same column, the readout box under the Sensitivity box, the LED not raising the readout row; both boxes alike (places and sizes within 1 px, layout stretch/spacing/margins/size constraint, size limits and policies); LEDs as large as the other connection LEDs; tooltips; LEDs off at start (the LED widgets are made to come up on in the test), on after Conn. Instr. and shown at once (events processed with the LED on), off after a failed open and after a failed *IDN? with the other LED unchanged, still on after "already connected", off after Close Instr. of a ticked lock-in (also when its close() raises) while an unticked one stays connected, both off on exit with a close() raising (stand-in SR830). Each of the six added LED lines removed in turn (the two init lines, LED on, its processEvents, the LED name in each close_one call) makes the test fail (18, 14, 12, 17, 17, 16 of 19); on v1.1 it fails (no LEDs); the new .py with the .ui as edited in Designer passes 11/19 (layout, alike boxes and tooltips fail).
  - `test_thz_main_live_process.py` 17/17 (PySide6 6.10: 17/17); with opto_test ThorlabsStage v1.1 and PIStage v2.1 give 14/17 (the three failures above, not caused by this version). Its default path is now v1.2 and its docstring notes the 6.11 result; no check changed.
  - With the path of v1.2: `test_thz_thorlabs_stage1.py` 18/18, `test_thz_v19_point_io.py` 44/44, `test_realtime_reader.py thz` 27/27, `test_rotary_coupling.py thz` 20/20, `test_v43_live_process_file.py` passes (10 checks), `test_v43_itc_ethernet.py` part 1 passes (2 checks); its part 2 (the real Mercury iTC at 192.168.50.100) was not run: a wrapper refused that address, so no instrument was contacted. The other THz tests (`test_system_sync.py`, `test_lockin_controls.py`, `test_scan_config.py`, `test_ui_screenshot.py`, `test_pump_power.py`) load fixed older versions and take no path.
  - Text: every label, the longest Sensitivity and TimeConst items, "10000" (Wait), "10.00" (X), "-360.00°" (Phase), "-1.2345e-05" (readout) and both button texts are drawn in full when the window opens, at its minimum size and at 1920 x 1032 (rendered).
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader. No real instruments were operated: the LEDs still have to be seen with the SR830s connected.

### ThorlabsStage v1.2 - Live Process: no empty line below the newest line (in place)
- Date: 2026-12-05
- Main change: the bottom line of Live Process stayed empty, so only 7 of its 8 lines showed text (seen on the lab PC: 14 px per line, 7 lines of text, then about 19 px blank). This was not a setting of the box. `print()` writes its text and then the line break as a separate write, the box added both, and so it always ended in an empty line; the cursor sits on that line, and the scroll to the cursor (`ensureCursorVisible()`) kept it in view at the bottom. `append_console_text()` now holds the last line break back (`_console_newline_held`, set in `start_console_mirror()`) and puts it in front of the next text, so the newest line is the bottom line of the box. Only the box changes: the terminal and `LiveProcess_YYYY-MM-DD.txt` get the text as before, line breaks included. The .ui is unchanged.
- Details: measured with opto_test (native Qt platform, window off screen) after 30 lines written as `print()` writes them: box 122 px (text area 118 px), 14 px per line, document margin 4 px. Lines fully in view before: 23-29 and an empty line; after: 22-29. Both leave 6 px free below the last line, less than a line, so the box cannot show more without being made higher. The other systems with the same Live Process code (PIStage v2.1, OPTP v4.6, MO v3.2, OPTP Imaging v2.3) are unchanged.
- Verification:
  - `test_thz_main_live_process.py` gets one check: after 30 lines written as `print()` writes them (the text, then the line break separately), the lines fully in view are the newest ones, at least 8, without an empty line.
  - With opto_test, v1.2 passes 18/18. ThorlabsStage v1.1 and PIStage v2.1 fail the new check (bottom line empty) and the three layout checks above, 14/18.
  - With the path of v1.2:
    - `test_v43_live_process_file.py` passes (10 checks; the box shows the same text as the file, and partial lines are joined).
    - `test_thz_lockin_leds.py` 19/19
    - `test_thz_thorlabs_stage1.py` 18/18
    - `test_thz_v19_point_io.py` 44/44
    - `test_realtime_reader.py thz` 27/27
  - CRLF kept.

### ThorlabsStage v1.3 - F. Min / F. Max during a scan; Rot3 on one line; square "..." button; Mercury iTC box on the plot columns
- Date: 2026-12-05
- Main change: new version `THz_emission_system_ThorlabsStage_v1.3.py` / `.ui`, copied from ThorlabsStage v1.2 (including the Live Process fix above). Window title "... v1.3", recipe application version "ThorlabsStage 1.3"; settings and data folder as in v1.2.
- Details:
  - F. Min / F. Max (`fdsDispMin` / `fdsDispMax`, General Config):
    - They only set the x range of the spectrum plot: `update_fds_chart_dispRange()` runs on the GUI thread from `editingFinished`. The scan never reads them, and they are not in the recipe or the data file.
    - `set_ControlsEnabledDuringScan()` used to disable them with every other spin box. They are now on its list of controls that stay enabled during a scan.
    - The list alone was not enough. A spin box types into its own QLineEdit child, and the loop disabled every QLineEdit, so the two boxes looked enabled but took no typing (found by the new test). The children of the controls on the list are now skipped as well.
    - A spectrum that arrives during the scan does not reset the x range (`update_TDS_FDS_chart()` only sets the data), so a typed range stays.
  - Rot3 repeat scan: nothing to restore, and the scan logic is unchanged.
    - No version of any system ever had one. The Rot3 box has no repeat control in any .ui of THz Emission (iTC v1.0 to ThorlabsStage v1.2, PIStage), OPTP, MO or OPTP Imaging.
    - No commit has `ScanRepNO_R3`, `Rot3CurrScan` or a rotary3 repeat in the code; only Rot1 and Rot2 have Rep. Scan.
  - Rot3 box:
    - Step NO., Curr.NO and Curr. Pos. are on one line, each label right-aligned directly left of its box. The layouts are `rot3StepNOPair`, `rot3CurrNOPair` and `rot3CurrPosPair` (QHBoxLayout, spacing 4), which were the QVBoxLayouts `verticalLayout_77/78/88`. The boxes are unchanged (48 px).
    - The line gets the right margin of 6 px that the rows above and below have, so the Curr. Pos. box ends where the manual frame and the Cali. file box end.
    - The box needs 10 px less height (minimum 209 -> 199 px). The row stays 214 px high, set by General Config.
    - The three buttons at the bottom (Independent, Auto Cali., Cali. File) are 36 px high (fixed; were 32 / 30 / 30 px), as high as Run / Stop / Exit, with the font 10 -> 11 pt. Their bottom edge is level with that of Close Instr.
  - Save path "..." button (`browseButton`):
    - Before, it was in its own column right of the label line and the path box, pushed down by a spacer, at most 24 x 24 px: its top was 3 px above the path box (26 px high), its bottom 2 px above the box's bottom, and it reached 30 px further right than the extra-info box above.
    - Now the path box and the button share one row (`savePathRow`). `verticalLayout_30` and `horizontalSpacer_11` are removed, and `horizontalLayout_40` loses its stretch `8,1`.
    - The button's vertical policy is Ignored, so it is exactly as high as the path box. Its width is set to that height in the code (`setFixedWidth(dataSavePath.sizeHint().height())`; the .ui has 26 px, the height with 6.11): 26 x 26 px with PySide6 6.11, 22 x 22 px with 6.10.
    - The label line above now also runs to the right edge, so the extra-info box ends where the button ends.
  - Mercury iTC box:
    - The user's Designer edits of v1.1 are taken over: temperature display `realDispiTC` and heater bar `HeaterBar` at most 120 px wide (heights unchanged), and the display column and the settings share the width 3:5.
    - With these edits alone the box was still at least 408 px wide, because the bottom row had fixed left margins of 29 / 24 px before Auto PID and Go to T. These became stretchable blanks with no minimum (`autoPIDSpacer`, `iTCgoTSpacer`, size hint 0), which still push the two buttons right when there is room. The box is now at least 355 px wide (6.10: 345 px).
    - The iTC / polarisation column and the Temperature Scan box therefore share the width evenly, like the plots below. The iTC box and the polarisation chart have the left and right edges of the left plot column, and the Temperature Scan box those of the right one, at every window width from 1601 px. The window opens at 1661 px; v1.2 could not be made narrower than 1604 px.
    - Below 1601 px, down to the new minimum width of 1551 px, the iTC box is up to 10 px wider than the plot column.
    - "295.400 K" is 98 px wide in the 16 pt bold font and is shown in full in 120 px, as is "500.000 K".
  - Sizes measured with opto_test (PySide6 6.11), native Qt platform, window off screen:

    | | v1.2 | v1.3 |
    | --- | --- | --- |
    | iTC box / Temperature Scan box, window opened (1661 px wide) | 436 / 334 px | 385 / 385 px |
    | left / right plot column, window opened | 385 / 385 px | 385 / 385 px |
    | iTC box / Temperature Scan box, 1920 x 1032 | 471 / 471 px | 471 / 471 px |
    | iTC box, minimum width | 408 px | 355 px |
    | temperature display and heater bar, opened / 1920 x 1032 | 209 / 244 px | 120 / 120 px |
    | minimum window | 1604 x 994 | 1551 x 994 |
    | "..." button | 24 x 24, own column, 3 px above the path box | 26 x 26, in the path box's row |
    | Rot3 minimum height | 209 px | 199 px |
    | Rot3 buttons | 32 / 30 / 30 px, 10 pt | 36 px, 11 pt |
  - The .ui was written by a script from the v1.2 .ui, with exact replacements (each must match once), in Designer's indentation. CRLF kept.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data):
  - New `OPTP_System/tests/test_thz_v13_layout.py` 18/18; also 18/18 with the PySide6 6.10 Python. It checks:
    - during a scan (the real `runScan()` and scan thread, with a worker that sends a spectrum and waits): F. Min / F. Max enabled while start position, step, save name, scan mode, Run, Conn. Instr. and "..." are disabled;
    - F. Max typed during the scan (Enter) sets the spectrum plot to 0.1 - 5 THz, and the next spectrum keeps that range; after the scan every input is enabled again;
    - when the window opens, at its minimum size and at 1920 x 1032: the "..." button square, on the path box's row, ending with the extra-info box; Rot3's one-line row, each label left of its box, ending with the manual frame and the Cali. file box; the Rot3 buttons 36 px and 11 pt, with their text fitting and their bottom level with Close Instr.;
    - when the window opens, at 1920 x 1032 and back at the opening size: the iTC box and the polarisation chart on the left plot column, the Temperature Scan box on the right one, heights 178 / 150 / 334 px;
    - no repeat control in Rot3; temperature display and heater bar at most 120 px, as wide as each other, left edges level; "295.400 K" and "500.000 K" shown in full.
  - The new test's results on other code:
    - v1.2 passes 4/18: the scan-end, 1920 x 1032 alignment, Rot3 and "500.000 K" checks, which v1.2 already met.
    - v1.3 without the line that skips the spin boxes' children fails the typing check (17/18).
    - v1.3 without the `setFixedWidth()` line fails the "..." checks with 6.10 (26 x 22 px, 15/18).
  - `test_thz_main_live_process.py`:
    - Its default path is now v1.3.
    - Its readout label check expects the two Rot3 readouts (Curr.NO, Curr. Pos.) directly right of their labels from ThorlabsStage v1.3 (centres within 1 px); the other readouts and the earlier versions are checked as before.
    - Results: v1.3 18/18, v1.2 18/18; v1.1 and PIStage v2.1 14/18, the same checks failing as before.
  - With the path of v1.3:
    - `test_thz_lockin_leds.py` 19/19
    - `test_thz_thorlabs_stage1.py` 18/18
    - `test_thz_v19_point_io.py` 44/44
    - `test_realtime_reader.py thz` 27/27
    - `test_rotary_coupling.py thz` 20/20
    - `test_v43_live_process_file.py` passes (10 checks)
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader.
  - Not checked: real instruments, and opening and saving the .ui in Designer.

### ThorlabsStage v1.3 - darker button outlines (in place)
- Date: 2026-12-05
- Main change: the push buttons and the jog arrow buttons get a darker grey outline, so their edges stand out from the background. This is a change in place in v1.3 (only the .py changes; the .ui, all sizes and the layout stay as they are).
- Details:
  - Cause: with Qt's Windows 11 style (`windows11`, the default on Windows 11 with PySide6 6.10 and 6.11), a push button's outline is a 1 px line only about 12 grey levels darker than the background: 231 on a 243 background, 235 on white. The tool buttons (jog arrows) get 233 / 235. The style takes this colour from its own fixed table and not from the palette, so neither the palette nor a colour setting changes it. A style sheet border would replace the style's whole drawing of the button (fill, hover, size), which is more than this change needs.
  - New class `ButtonEdgeStyle(QProxyStyle)` before `moSys`:
    - it lets the Windows 11 style draw everything as before;
    - after a push button's bevel (`CE_PushButtonBevel`), it draws the outline again, in the same place (2 px in, 4 px corners), in `#A0A0A0` (grey 160);
    - after a tool button's panel (`PE_PanelButtonTool`), it does the same 1.5 px in with 5 px corners.
    - Disabled buttons get `#D0D0D0` (208), so a disabled button still looks disabled, for example the controls switched off during a scan.
  - `moSys.__init__()` installs it on the application before loading the .ui, only when the style is `windows11`. Other styles draw their own, darker outline (Windows 10: `windowsvista`; on this PC 208 on a 240 background) and are left as they are. It applies to every push and tool button of the program, including those in its message boxes and file dialogs.
  - The style sheet's own looks are drawn without the Windows 11 style, so they are unchanged: the orange pressed look of `clickable_button` / `arrowbutton`, and the orange checked look of `checkable_button` (Realtime, Record, AutoBlock, Independent, ...). No grey outline is drawn over them.
  - The colour was picked from three candidates rendered side by side: 180 (still faint), 160 and 140 (hard). 160 lies between the readout boxes' border (200) and the black frames of the instrument boxes.
  - Size and speed (opto_test, PySide6 6.11, native Qt platform, window off screen):
    - The position and size of all 298 named widgets are the same as before when the window opens (1661 x 994; minimum 1551 x 994).
    - Drawing goes through Python for every element. A full repaint of the window takes about 69 ms instead of 54 ms (median of 5 x 10), and a single button 0.4 ms instead of 0.2 ms. A full repaint happens on resizing or switching tabs. The plots and readouts that refresh during a scan repaint only themselves and make one or two style calls each.
  - Not changed: combo boxes, spin boxes and check boxes (the request was the buttons), the other systems and versions, and the dark Windows theme (the lab PC uses the light theme; with the dark one the outline would be the same grey).
- Verification:
  - `test_thz_v13_layout.py` gets one check, which needs the Windows 11 style and is otherwise reported as skipped:
    - the outline of Run and of a jog arrow button is a grey of at most 170 (measured: 160);
    - a disabled button's outline is 195 - 220 (208);
    - pressed, Run shows the style sheet's orange (248, 215, 148) where the outline is.
  - Results: v1.3 19/19, also 19/19 with the PySide6 6.10 Python. v1.2 4/19; its outline check fails with Run 231, jog arrow 233, disabled 224.
  - With the path of v1.3:
    - `test_thz_main_live_process.py` 18/18
    - `test_thz_lockin_leds.py` 19/19
    - `test_thz_thorlabs_stage1.py` 18/18
    - `test_thz_v19_point_io.py` 44/44
    - `test_realtime_reader.py thz` 27/27
    - `test_rotary_coupling.py thz` 20/20
    - `test_v43_live_process_file.py` passes
  - Screenshots of the window and of a zoomed row of buttons: normal, pressed, checked, disabled, jog arrow and "...".
  - CRLF kept.

### ThorlabsStage v1.3 - Rot3 Step NO. line and buttons across the full width; Run / Stop / Exit level with Close Instr.; narrower jog arrows (in place)
- Date: 2026-12-05
- Main change: in place in v1.3, .ui only (no code change):
  - Rot3's Step NO. line and its three buttons now span exactly the width of the Cali. file box. Before, the line stood right-aligned and the buttons stopped 33 px short.
  - Run / Stop / Exit now end level with Close Instr.
  - The jog arrows of the five stages are narrower, and each jog row starts and ends with its Move to row.
- Details (sizes with opto_test, PySide6 6.11, window opened at 1661 x 994):
  - Rot3 Step NO. line (`horizontalLayout_35`):
    - Before: the left margin was 12 px, and the three labels stretched with right-aligned text, so the line began with a blank. The "Step NO." text started at x 67, while the Cali. file box starts at 39.
    - Now:
      - The left margin is 6 px, as in the layout of the Cali. file box.
      - The labels `label_54/55/56` are Fixed, so each is as wide as its text.
      - Two stretchable blanks with no minimum, `rot3NOGap1` and `rot3NOGap2`, sit between the three pairs.
    - Result: "Step NO." starts at the left edge of the Cali. file box, and the Curr. Pos. box ends at its right edge, as before. The Curr.NO pair sits between, with even gaps between the pairs: 41 / 41 px at the opening size, 34 / 33 at the minimum, 63 / 62 at 1920 x 1032.
    - Each label is still directly left of its box (4 px).
  - Rot3 buttons (`horizontalLayout_38`):
    - The blank on their right (`horizontalSpacer_12`, 33 px) is removed, and the layout has stretch `1,1,1`.
    - Independent, Auto Cali. and Cali. File fill the width of the Cali. file box (39 - 419): 125 / 124 / 125 px, where they were 114 / 113 / 114 px and ended at 386.
    - Height (36 px) and font (11 pt) are unchanged.
  - Run / Stop / Exit (`horizontalLayout_9`):
    - Before: the row is 64 px high, set by Conn. Instr. and Close Instr. (32 px each). Below a top margin of 12 px, the three buttons (at most 36 px) were centred in the remaining 52 px, so their bottom edge was 8 px above that of Close Instr. (941 against 949).
    - Now: the top margin is removed. Each button sits at the bottom of the row (item alignment `AlignBottom`) and has a minimum height of 36 px, equal to its maximum, so the alignment cannot make it lower.
    - Result: the bottom edges of Run, Stop, Exit, Close Instr. and the three Rot3 buttons are level (949), at every window size.
  - Jog arrows (`stage1JogL/R`, `stage2JogL/R`, `rot1JogL/R`, `rot2JogL/R`, `rot3JogL/R`):
    - They were stretchable, 38 - 52 px wide (Stage1 42 / 41, Stage2 39 / 38, Rot1 44 / 44, Rot2 52 / 51, Rot3 46 / 46).
    - Now they are 30 px wide (minimum and maximum width 30; heights unchanged).
    - The step box between them takes the rest of the row. The 50 px maximum width of the Rot step boxes (`rotary1/2/3JogStep`) is removed. Step box widths: Stage1 87, Stage2 81, Rot1 66, Rot2 93, Rot3 82 px (were 64 / 64 / 50 / 50 / 50).
    - Rot1's jog row (`horizontalLayout_19`) gets the 12 px left margin of its Move to row (`horizontalLayout_13`). It began 12 px further left than the position box below it.
    - Result: in all five frames the left arrow starts where the position box below starts, and the right arrow ends where Move to ends. The frames keep their widths.
  - Unchanged:
    - The window size when it opens and its minimum size (1661 x 994, 1551 x 994).
    - The geometry of every other named widget. All 298 were compared with the state before this change; only the 26 in the rows above moved or changed size (the labels and two boxes of the Step NO. line, the Rot3 buttons, Run / Stop / Exit, the arrows and the step boxes).
  - The .ui was edited by a script with exact replacements in Designer's format. CRLF kept.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data):
  - `test_thz_v13_layout.py` changes, each check run when the window opens, at its minimum size and at 1920 x 1032:
    - The Rot3 line check also requires that the line starts at the Cali. file box with the "Step NO." text at its start, and that the gaps between the pairs are even (within 1 px).
    - The Rot3 button check requires equal widths (within 1 px) and the Cali. file box's left and right edges. Its bottom-edge part moved into a new check: the Rot3 buttons, Run, Stop, Exit and Close Instr. are level, and Run / Stop / Exit are 36 px high.
    - New check: the jog arrows of the five stages are 30 px, and each jog row starts and ends with its Move to row.
  - Results:
    - v1.3: 25/25, also 25/25 with the PySide6 6.10 Python.
    - The same program with the .ui from before this change: 13/25. The 12 new or extended checks fail (4 checks x 3 window sizes).
  - With the path of v1.3:
    - `test_thz_main_live_process.py` 18/18
    - `test_thz_lockin_leds.py` 19/19
    - `test_thz_thorlabs_stage1.py` 18/18
    - `test_thz_v19_point_io.py` 44/44
    - `test_realtime_reader.py thz` 27/27
    - `test_rotary_coupling.py thz` 20/20
    - `test_v43_live_process_file.py` passes
  - The .ui parses as XML and loads in QUiLoader.
  - Not checked: opening and saving the .ui in Designer.

### PIStage v2.2 - Lock-in LEDs, Rot3 on one line, square "..." button, Mercury iTC box on the plot columns, darker button outlines, Live Process without an empty line, F. Min / F. Max during a scan (from THz Emission ThorlabsStage v1.2 / v1.3)
- Date: 2026-12-05
- Main change: new version `THz_emission_system_PIStage_v2.2.py` / `THz_emission_system_PIStage_v2.2.ui`, copied from PIStage v2.1, with the user interface and display changes made on 2026-12-05 in THz Emission ThorlabsStage v1.2 and v1.3 (reasons, alternatives and measurements: `THz_emission_system/THz_emission_dev_log.md`, entries ThorlabsStage v1.2 and v1.3). No scan, instrument, data or file code changed. The window title is "THz Emission Measurement System v2.2" and the recipe application version is "2.2" (only written, never compared). Settings and data folder are unchanged; PIStage v2.1 is unchanged.
- Details:
  - .ui. The ThorlabsStage v1.1 -> v1.3 changes were applied by a 3-way merge (`git merge-file`: this system's PIStage v2.1 .ui, ThorlabsStage v1.1 as the base, v1.3 as the other side). The conflicts were resolved by hand, and the result was then checked element by element. For every named widget, layout and spacer and each of its properties, position and parent:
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
  - This system: the .ui differs from ThorlabsStage v1.3 only where v2.1 differed from v1.1 (Stage1 on the PI stage); the merge had one conflict, the window title. Window stored and opened at 1661 x 994 (ThorlabsStage's 993 -> 994, the minimum height with PySide6 6.11), minimum 1604 x 994 -> 1551 x 994 (PySide6 6.10: 1503 x 960, "..." 22 x 22 px).
- Verification (opto_test, PySide6 6.11; native Qt platform with the window off screen; no hardware; temporary settings and data):
  - With the path of v2.2, v2.1 in brackets:
    - `test_thz_v13_layout.py` 25/25 (4/25)
    - `test_thz_lockin_leds.py` 19/19 (0/1: no LEDs)
    - `test_thz_main_live_process.py` 18/18 (14/18). The test was taught PIStage v2.2's one-line Rot3 row; that condition and its docstring are the only change to it.
    - `test_thz_v19_point_io.py` 44/44 (44/44)
    - `test_realtime_reader.py thz` 27/27 (27/27)
    - `test_rotary_coupling.py thz` 20/20 (20/20)
    - `test_v43_live_process_file.py` passes (passes)
  - A scratch probe passes 21/21. It checks:
    - `set_ControlsEnabledDuringScan(True)`: F. Min / F. Max and their text fields enabled, the other inputs disabled, F. Max typed sets the spectrum range; all enabled again afterwards;
    - at the opening, minimum and 1920 x 1032 sizes: the "..." button, the Rot3 line and buttons, the level bottom edges, the jog rows, and the iTC / Temperature Scan boxes on the plot columns;
    - the temperature display texts and the button outlines.
  - It also loads with the PySide6 6.10 Python.
  - Python compile passes; CRLF kept; the .ui parses and loads.
  - Not checked: real instruments (the LEDs still have to be seen with the SR830s connected), opening and saving the .ui in Designer.

### ThorlabsStage v1.4 - Notification e-mail at the end of each scan (Notify tab); func_cores/sys_com_core.py
- Date: 2026-12-20
- Main change: new version `THz_emission_system_ThorlabsStage_v1.4.py` / `.ui`, copied from v1.3 (window title "... v1.4", recipe application version "ThorlabsStage 1.4"; settings and data folder as in v1.3). When a scan ends, the ScanLog block of that scan is e-mailed to a chosen recipient from a sender account set up on this PC. New shared module `func_cores/sys_com_core.py` for messages to people (e-mail now; SMS and other channels later).
- Details:
  - `func_cores/sys_com_core.py`. It uses the standard library only; the password store needs Windows.
    - Sender accounts:
      - one JSON file per account in `%USERPROFILE%\mail\`, holding `from`, `password_dpapi` and optionally `smtp_host` / `smtp_port`;
      - the same folder and format as the mail-send skill, so its `gmail.json` is listed;
      - the app password is encrypted with Windows DPAPI (the format of PowerShell's `ConvertFrom-SecureString`), so only this Windows account on this PC can decrypt it;
      - the file's and the folder's access lists name the current user only.
    - `list_mail_accounts()`:
      - returns the usable accounts (valid file, private, password decrypts), one per address (the newest file), sorted;
      - skipped files come back with the reason.
    - `verify_mail_account()`: log in and out; nothing is sent.
    - `send_mail()`:
      - one message, with optional attachments (25 MB in all);
      - returns `(ok, message)` and never raises for a mail problem;
      - never shows the password.
    - Mail servers:
      - Gmail: `smtp.gmail.com:465` (TLS from the start);
      - another provider: host and port in its file, with STARTTLS on ports other than 465.
    - Setup: `python func_cores/sys_com_core.py --setup-mail`:
      - asks for the address (and the SMTP server for a non-Gmail address) and the app password (typed hidden);
      - writes `<address>.json` and tests the login.
      - `setup_command()` gives that command line for the GUI.
    - Further options: `--list`, `--verify ADDRESS`, `--selftest`.
  - v1.4 .ui, Notify tab:
    - `configTab3`, title "Notify", after PM config in the configuration tabs of the Inst. Config. & Log tab.
    - Grid `notifyGrid`, column stretch `0,0,1`:
      - the tick box `activeNotify` (25 px wide, as the instruments' 'active' boxes) above the LED `notifyLed` (25 x 25 px);
      - "Sender" (`notifyLabel_from`) and the account list `notifySender` on the tick box's line;
      - "Recipient" (`notifyLabel_to`) and the box `notifyRecipient` (placeholder name@example.com) on the LED's line;
      - below them `notifyButtons`: `notifyConfigNew` "Config. New" and `notifyUpdate` "Update" (style `clickable_button`, 30 px high);
      - a vertical spacer.
    - Every control has a tooltip. Config. New's explains the Gmail app password: 2-Step Verification, `myaccount.google.com/apppasswords`, the 16 letters, revocable there.
    - Written by a script into the v1.3 copy: 224 lines added.
  - v1.4 .py:
    - `setup_notification()`, run after the connection settings are loaded:
      - fills the Sender list (`refresh_mail_accounts()`);
      - restores ticked, sender and recipient (QSettings "THz_emission_system_ThorlabsStage" / "Notification", saved on every change);
      - connects the controls and checks the account.
    - The LED, set by `check_notification()`:
      - off while unticked;
      - when ticked and the recipient is valid (one address, or several separated by `;` or `,`), the sender logs in once in a background thread (nothing sent), and the LED comes on if it succeeds;
      - a change of the tick, the sender or the recipient checks again; an `editingFinished` without a change does not;
      - a result that arrives after the settings changed is ignored (check number);
      - a failed login, an invalid recipient or no account leave it off, and Live Process says why.
    - Update lists the accounts again, keeps the selection and checks again.
    - Config. New:
      - puts the setup command (`& "<python>" "<path>\sys_com_core.py" --setup-mail`) on the clipboard;
      - says to paste it into a new PowerShell window and then press Update;
      - in a packaged single-file build it says to run the setup from the source folder instead.
    - Scan end:
      - `start_scan_log()` starts collecting the scan's ScanLog block (`_scan_mail_lines`), and `append_scan_log()` adds every line to it;
      - the first `end_scan_log()` of a scan sends the block through `send_scan_notification()` in a background thread;
      - subject: "[<window title>] <result> - <mode>, started <date time>", where the result is Scan finished, Scan stopped by user, Scan aborted or Scan error;
      - body: the end line, the program and the PC name, and the whole block (test conditions, events, end line with duration);
      - sent at every end (user decision);
      - the outcome goes to Live Process and to the ScanLog box and file: "Notification mail sent: ..." or "Notification mail NOT sent: <reason>";
      - nothing is sent while unticked.
    - During a scan the Notify controls are disabled like every input.
    - `NotifySignal` carries the results from the worker threads to the GUI thread.
- User decisions (2026-12-20): a mail at every scan end, with the result in the subject; the LED means a real login check; the tab is named "Notify"; ticked, sender and recipient are all kept.
- Verification (opto_test; temporary settings and data):
  - `python func_cores/sys_com_core.py --selftest` 21/21, also with the PATH Python. It checks:
    - accounts listed, sorted, one per address, the newest file winning;
    - skipped: a file others can read, a broken file, a password from another account;
    - the Gmail server taken from the address, another provider's server from the file;
    - the login with the decrypted password (spaces removed), and that a check sends nothing;
    - STARTTLS on port 587;
    - a refused login reported;
    - a send with recipients, subject, Chinese body and attachment;
    - reported, not raised: an invalid recipient, a missing attachment, more than 25 MB, a recipient refused by the server;
    - recipients parsed; the setup command;
    - the mail-send skill's format (PowerShell DPAPI) decrypts;
    - no password in clear in the files.
    - Disabling the access-list check, the newest-file rule, STARTTLS or the 25 MB limit each makes it fail.
  - New `OPTP_System/tests/test_thz_notify.py` 29/29: the real GUI with fake mail functions (no network, no real account). It checks:
    - the tab order;
    - the layout: tick box above the LED in one column; Sender on the tick box's line and Recipient on the LED's line (centres within 0.5 px); the same left and right edges; the buttons spanning the content;
    - the tooltips and the Sender list;
    - the LED: ticked, failed login, invalid recipient, a stale check ignored, unchanged settings not checked again;
    - the settings restored by a new window; Update; Config. New;
    - the mail at the scan end: for finished, error and stopped; once per scan; that scan's block without earlier lines; the note in the ScanLog box and file;
    - nothing sent while unticked; an invalid recipient noted.
    - Four mutants each make it fail: no send at the end (20/29), no stale-check guard (28/29), no unchanged-settings guard (26/29), no block collection (28/29). On v1.3 it stops at once, as there is no Notify code.
  - With the user's real Gmail account on this PC:
    - the Sender list shows it (listing at start: 0.33 s);
    - ticked with a recipient, the real login check succeeded in 0.7 s and the LED came on;
    - no mail was sent.
  - With the path of v1.4:
    - `test_thz_v13_layout.py` 25/25
    - `test_thz_main_live_process.py` 18/18
    - `test_thz_lockin_leds.py` 19/19
    - `test_thz_thorlabs_stage1.py` 18/18
    - `test_thz_v19_point_io.py` 44/44
    - `test_realtime_reader.py thz` 27/27
    - `test_rotary_coupling.py thz` 20/20
    - `test_v43_live_process_file.py` passes
  - Python compile passes; CRLF kept; the .ui parses and loads.
- Not checked: a real notification mail at the end of a real scan (sending needs the user's confirmation; a real mail from a simulated scan end was checked later, see "ThorlabsStage v1.4 - notification e-mail checked end to end" below), the Config. New command pasted into a real PowerShell window, opening the .ui in Designer.

### ThorlabsStage v1.4 - account setup button "Config. New" renamed "Config. Mail" (in place)
- Date: 2026-12-20
- Main change: at the user's request, the account setup button of the Notify tab reads "Config. Mail" (was "Config. New"). Only the shown text changes:
  - the widget keeps its name `notifyConfigNew`;
  - the tooltips that name the button (the Sender list's and the button's own) say "Config. Mail";
  - so do the program's messages: "no sender account; press Config. Mail, then Update", and the message box with its title.
  - README updated. The entry above still says "Config. New", the name it had when written.
- Verification:
  - `test_thz_notify.py` 29/29. Its text check now also requires the exact texts "Config. Mail", "Update", "Sender" and "Recipient", each shown in full.
  - A picture of the Notify tab shows the new text in full.

### PIStage v2.3 - Notification e-mail at the end of each scan (Notify tab, from THz Emission ThorlabsStage v1.4)
- Date: 2026-12-20
- Main change: `THz_emission_system_PIStage_v2.3.py` and `THz_emission_system_PIStage_v2.3.ui` were copied from `THz_emission_system_PIStage_v2.2.py` and `THz_emission_system_PIStage_v2.2.ui`. The window title is "THz Emission Measurement System v2.3" and the recipe application version is "2.3".
- Details:
  - Inst. Config. & Log now has these configuration tabs in order — PM config, Notify. Tick the box above the LED, select a Sender and enter the Recipient. The LED lights when the recipient is valid and a real background login succeeds without sending mail. Config. Mail copies the setup command. Update refreshes the account list and checks the selection again.
  - While enabled, each scan sends its own ScanLog block once in the background when it finishes, stops, aborts or ends in error. The subject gives the result, mode and start time. Live Process and the ScanLog record the outcome.
  - QSettings remembers the tick, sender and recipient under `THz_emission_system/Notification`. Only the organization in `NOTIFY_SETTINGS` differs in the copied Notification code. The `sys_com_core` import follows `scan_storage_core` as in v1.4.
  - The shared `func_cores/sys_com_core.py` is unchanged. See the ThorlabsStage v1.4 notification entry in `THz_emission_system/THz_emission_dev_log.md` for the mail implementation.
  - The 224-line page is identical to v1.4, including `configTab3`, `notifyGrid`, `activeNotify`, `notifyLed`, `notifyLabel_from`, `notifySender`, `notifyLabel_to`, `notifyRecipient`, `notifyButtons`, `notifyConfigNew`, `notifyUpdate` and `notifyVSpacer`.
  - The reviewer generalised `OPTP_System/tests/test_thz_notify.py` so it could run on all four ports. The test now takes the version expected in the mail subject from the GUI filename (previously fixed at v1.4). The tab check previously required exactly two tabs, PM config and Notify. It now allows earlier tabs such as Peak search and requires Notify to come last, immediately after PM config. It finds the main tab containing the configuration tabs from the widget hierarchy instead of assuming index 1. It first changes to the GUI folder because OPTP Imaging loads its .ui file relative to the working directory. The default `python OPTP_System/tests/test_thz_notify.py` still passes 29/29 on ThorlabsStage v1.4, on the native Windows platform and with `QT_QPA_PLATFORM=offscreen`.
- Checked (opto_test, PySide6 6.11.0, temporary INI settings and data, v2.2 rerun in parentheses):
  - `python OPTP_System/tests/test_thz_notify.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 29/29 on the native Windows platform (real fonts) and 29/29 with `QT_QPA_PLATFORM=offscreen`. A first native run while the workstation was locked gave 28/29, as did ThorlabsStage v1.4 then: Windows refuses clipboard access to every program in a locked session, so only the Config. Mail clipboard check failed; run this test with the session unlocked (v2.2 has no Notify tab).
  - `python func_cores/sys_com_core.py --selftest` 21/21.
  - `python OPTP_System/tests/test_thz_lockin_leds.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 19/19 (19/19)
  - `python OPTP_System/tests/test_thz_main_live_process.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 18/18 (18/18)
  - `python OPTP_System/tests/test_thz_v13_layout.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 25/25 (25/25)
  - `python OPTP_System/tests/test_realtime_reader.py thz THz_emission_system/THz_emission_system_PIStage_v2.3.py` 27/27 (27/27)
  - `python OPTP_System/tests/test_rotary_coupling.py thz THz_emission_system/THz_emission_system_PIStage_v2.3.py` 20/20 (20/20)
  - `python OPTP_System/tests/test_thz_v19_point_io.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 44/44 (44/44)
  - `python OPTP_System/tests/test_v43_live_process_file.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 10/10 (10/10)
  - A temporary probe script (not kept) repeated the 21 layout checks from the earlier entries and passed 21/21 (v2.2 also passed 21/21).
  - A native Windows screenshot of the Notify tab matched ThorlabsStage v1.4's layout, with the tick box above the LED, the Sender and Recipient rows aligned and both buttons fully visible.
  - `python -m py_compile THz_emission_system/THz_emission_system_PIStage_v2.3.py` passed as part of the four-file run (passed). Both UIs loaded.
  - A script confirmed that the changes match the ThorlabsStage v1.3 to v1.4 changes with the adaptations above, the Notify page XML is byte-identical to v1.4's, both UI files parse and CRLF line endings are preserved.
- Not checked: a real login or a real mail from this version. The notification tests used fakes with no network. No real instruments were operated. The live Ethernet test was skipped.

### ThorlabsStage v1.4 - notification e-mail checked end to end with the real account (in place, no code change)
- Date: 2026-12-20
- Main change: none in the program. This closes the "real notification mail" item that the v1.4 entry lists as not checked.
- Verification (the send was shown to the user and confirmed first):
  - v1.4 off screen, with temporary settings and data folder; the user's own Gmail account as sender and the user's own address as recipient;
  - the real login check succeeded and the LED came on;
  - a simulated scan end (`start_scan_log()`, one ScanLog event, `end_scan_log('Scan finished')`; no instrument connected or moved) sent the real mail with that ScanLog block, and the ScanLog noted "Notification mail sent";
  - the user confirmed that the mail arrived.
- Not checked: the mail at the end of a scan with instruments; the Config. Mail command pasted into a new PowerShell window (the account on this PC was set up earlier with the mail-send skill's setup script).

### func_cores/sys_com_core.py - Telegram messages and Telegram calls (no GUI change)
- Date: 2026-12-21
- Main change: `sys_com_core.py` gains two notification channels besides e-mail, for later use in the Notify tab: Telegram messages through the user's own bot, and Telegram calls that read a short text aloud. No program file changed; the GUIs still use e-mail only. The call channel stays in the module but is not planned for the GUIs: in a real test CallMeBot accepted the call and no call came (user's decision, 2026-12-21).
- Details:
  - Telegram messages use the official Bot API (HTTPS, standard library). The bot token is stored like the mail passwords: one JSON per bot in `%USERPROFILE%\telegram\` (`{"bot": "<name>", "token_dpapi": "<hex>"}`), DPAPI-encrypted for the Windows user, folder and file readable by that user only. Recipients are chat ids: a person's after they pressed Start in the bot, or a group's that the bot was added to.
  - `list_telegram_bots`, `verify_telegram_bot` (getMe; nothing sent), `telegram_chats` (getUpdates: chats that wrote to the bot in the last 24 h), `send_telegram` (texts over 4096 characters go as several messages, cut at line ends; a refused chat is reported and the others still get the message), `parse_chat_ids`. Errors never show the token.
  - Calls go through CallMeBot, a free third-party service, not part of Telegram's API: `telegram_call(user, text)` asks it to call a Telegram user (`@username` or `+<country code><number>`) who allowed it once by logging in with Telegram at `https://api2.callmebot.com/txt/auth.php`, the link in the call API's own reply (the login is confirmed in the chat 'Telegram' of the app; a `/start` to @CallMeBot_txtbot was not enough, and the documented `login.php` sends the login to another check, `check_authorization.php` instead of `check_authorization_auth.php`), and it speaks the text (cut at 256 characters; it also sends the text as a Telegram message). The text passes through CallMeBot, so only a short status line belongs in it. CallMeBot reads the user field as written, without URL decoding, so the `+` of a phone number and the `@` of a username go literally (an encoded `%2B45...` is refused: "ERROR: User %2B45... has wrong format"). Its replies are not documented. A reply starting with `ERROR`, or one saying `not authorized` (as for a phone number it did not find: "... Phone number converted to UserID:-1 Authorization for phone +45... not found. Warning! User not authorized."), is reported as a failure with its text; for `not authorized` the message adds the reply's own link to allow CallMeBot (the username: "... Authorization for user @... is not received. Warning! User not authorized.") and, for a phone number, to use the @username. Any other reply means that CallMeBot accepted the request, and its text is returned (up to 600 characters), e.g. "... Using bot: @CallMeBot_API16 Autorization OK ... Starting Telegram Audio Call. Checking if line is busy... Result: Line is busy (call queued). ...". The calls come from numbered shared accounts (@CallMeBot_API16 here), so Telegram's Calls privacy must be Everybody. With the phone number CallMeBot did not find the account (UserID:-1), so `--setup-call` recommends the username. Its documentation notes that the Telegram app on iPhone may not play the voice. The users to call are noted (no secret) in `%USERPROFILE%\callmebot\users.json`, private as well: `list_call_users`, `write_call_user`, `parse_call_users`.
  - Setup by the user in a terminal for every channel, as for mail: `--setup-telegram` (token typed hidden, checked with Telegram, then the chat id shown after Start in the bot), `--setup-call` (the CallMeBot permission steps, the user, an optional test call). `setup_command(channel)` (`'mail'`, `'telegram'`, `'call'`; no argument still gives the mail command) and `setup_message(channel)` give the command line and the text for a GUI's Config. button (planned: Config. SMS; Config. Call dropped, see the first line). Every command the setup prints for a next step is complete (Python and module path), ready to paste into PowerShell: after `--setup-telegram` the `--test-telegram` command with the chat id found.
  - Command line also: `--list-telegram` (bots and call users), `--telegram-chats BOT`, `--test-telegram BOT CHAT_ID`, `--test-call USER`. `--test-call` takes the username with or without its @: PowerShell reads an unquoted `@name` as splatting and passes nothing ("expected one argument").
- Verification:
  - `python func_cores/sys_com_core.py --selftest` 48/48 with opto_test (21 e-mail checks as before, 27 new against a local fake Telegram / CallMeBot server on 127.0.0.1; no network). The fake CallMeBot reads the user as the real one does (not decoded), answers `ERROR: ...` for a wrong format, and the real `not authorized` replies for a phone number and a username it does not know.
  - Six mutants each make it fail: the user URL-encoded as first written (`%2B...`, `%40...`; 7 checks), an ERROR reply taken as success (1), a `not authorized` reply taken as success (2), no splitting of long texts (2), no 256-character cut (1), call users not kept once (1).
  - Real services, by the user on this PC: `--setup-telegram` checked the bot with Telegram and listed the user's private chat after Start; `--test-telegram` to that chat: the user received the message. A first `--setup-call` test call with a phone number was refused by CallMeBot over HTTPS with "ERROR: User %2B... has wrong format" and the program wrongly printed it as requested; both fixed above. The next `--test-call` with the phone number, after Start in @CallMeBot_txtbot, got the `not authorized` reply above (no call) and was again printed as requested; fixed above. With the username: "not received" until the user logged in at `auth.php`; then "Autorization OK ... Line is busy (call queued)", but no call and no text copy came, also after the Calls privacy was set to Everybody. The user stopped the call channel there (quality too poor).
  - `test_thz_notify.py` 29/29 on ThorlabsStage v1.4 and OPTP v4.8 with the final module, session unlocked (with the workstation locked only the clipboard check of Config. Mail fails: OpenClipboard error 5). Python compile passes; CRLF kept.
- Not checked with the real service (only against the fake server): a text over 4096 characters (split into several messages), a group chat, a refused chat.

### PIStage v2.3 - Rotary1 default serial 27255354 (in place)
- Date: 2026-12-24
- Main change: at the user's request, the Rotary1 serial box (`Rot1_res`) in `THz_emission_system_PIStage_v2.3.ui` offers `27255354` by default (was `27004364`, inherited from OPTP; see the v1.1 entry "Rotation stage 27005114 assigned to Rotary2"). 27255354 is a KDC101 that now drives a Thorlabs linear stage on the Rotary1 slot (user, 2026-12-24); the slot and its driver (`thorlabs_RotaryStage.py`) are unchanged.
- Details:
  - only the item text of `Rot1_res` changed; no code change. The default is used only when no Rotary1 serial has been saved: the serial saved at the last Conn. Instr. (`QSettings("THz_emission_system", "InstrumentConnections")`) is restored first, and on the lab PC it is already 27255354;
  - earlier versions, ThorlabsStage v1.4 (still `27004364`) and the other systems are unchanged.
- Verification:
  - v2.3 loaded off screen with empty temporary settings (no registry, no device scan, no mail account): `Rot1_res` shows `27004364` before and `27255354` after the change; the other serial boxes unchanged;
  - `test_thz_notify.py THz_emission_system/THz_emission_system_PIStage_v2.3.py` 29/29; the .ui keeps CRLF, a one-line diff.
- Not checked: homing Rotary1 with the GUI. The first Conn. Instr. with Rotary1 on 27255354 (2026-12-24 18:12) failed with "Move failed to complete in time" after the 60 s homing wait (`Home(60000)`, the window does not respond during that wait); the controller stayed on USB. Kinesis has `PRM1/M-Z8` (a rotation stage: 0 .. 360 deg, homing at 10 deg/s) stored for 27255354 in `C:\ProgramData\Thorlabs\MotionControl\ThorlabsDeviceConfiguration.xml`, so the linear stage is driven with a rotation stage's conversion, travel and homing parameters (the connect printed "Travel 0.0 .. 360.0 deg"), and `resolve_target()` treats the axis as a full turn; with a Z8 motor that is about 0.056 mm per "deg" and about 0.56 mm/s homing. At 18:40 the stage type of 27255354 was changed to `MTS50/M-Z8` in Kinesis (0 .. 50 mm, homing at 1.0 mm/s with a 1.0 mm zero offset). At 18:41 v2.3 connected Rotary1 with "Travel 0.0 .. 50.0 deg" (the driver always prints "deg"; the values are mm) and skipped the homing move because the axis already reported homed; the scans at 18:45, 18:58, 19:01 and 19:02 finished. Still open: if that homed state comes from the 18:12 command (`close()` does not stop a running home, so the controller can finish it after the timeout), the zero lies about 0.22 mm from the limit switch (PRM1-Z8's 4.0 deg offset) instead of 1.0 mm until Rotary1 is homed again with the new setting; the Rotary1 boxes still say deg.

### PIStage v2.4 - Queue Conf. (several saved scan configurations in a row) and negative rotary steps
- Date: 2026-12-24
- Main change: **Queue Conf.** runs several saved scan configurations (Exp. Conf. files) one after another without a person, one data file each, and stops at the first scan that does not end cleanly. The three rotary step boxes take negative steps. Requested by the user for the LiNbO3 1300 nm half-wave-plate series (16 sets of 4 angles). The measurement session's spec: the order of the sets and of the angles is part of the measurement, so a broken set must be repeated in its place.
- Details:
  - Queue Conf. (`queueScanConfig`, after Exp. Conf., same size and look, standard play icon): the files picked in the dialog run in file-name order, numbers compared by value (set2 before set10), listed in one Yes / No confirmation.
  - Before the first scan starts, every file is read and validated with the Imp. Conf. check (`validate_scan_config`). The instruments it ticks must be connected: `check_instruments_ready` now takes a configuration's parameters as well as the UI.
  - All files must also agree on AutoBlock and the Pass channel. Otherwise a scan would measure behind the beam that the previous scan blocked at its end, or block it by "passing".
  - The travel and the plan of each scan are checked when it starts, as for any Run.
  - Each queued scan is applied with the Imp. Conf. code (`apply_scan_config`) and started with `runScan()` 1.1 s after the previous scan thread has ended (`on_scan_thread_finished`, single-shot timer).
  - The gap keeps the finished thread from being replaced inside its own signal. It also keeps two short scans with the same mode and extra info from getting the same file name: names count seconds, and the second file would overwrite the first (found by the review with instant fakes).
  - Between two queued scans the controls stay as during a scan: only Stop, Exit, Screenshot, Exp. Conf., Clear Display, the realtime T / PM displays and F. Min / F. Max can be used. So no Run, Imp. Conf., Queue Conf. or Conn. / Close Instr. can get in between.
  - A modal dialog open at that moment (the Stop or Exit question, a file dialog) holds the next scan back until it closes; this is checked every 200 ms. Answering Yes to Stop or Exit then logs `Queue stopped after scan k/N` and gives the controls back.
  - A second queue is refused while one runs.
  - ScanLog lines:
    - in each queued scan's block: `Queue scan k/N (<file>): <path>`;
    - at the end of a complete queue: `Queue finished: all N queued scans have run`;
    - when the queue stops: `Queue stopped at scan k/N (<file>): <reason>; m queued scan(s) not run`.
  - The queue stops on:
    - Stop (confirmed);
    - a scan error, also an exception in the scan thread;
    - an abort: a failed Pass, a failed temperature stabilization;
    - a finished scan whose active lock-in X data hold a NaN point (failed move or read). The scan's data files are read back read-only after it ended;
    - a next scan that cannot start: its file cannot be applied, or an instrument is no longer connected. This is checked before `runScan()`, so runScan's own blocking warning does not appear;
    - Exit.
  - A stop of a running or finished scan goes into that scan's block, so its Notify mail carries it. A stop between scans gets a Notify mail of its own (`send_scan_notification(..., scan=False)`: subject `[title] Queue stopped ...`, no ScanLog part). To go on, queue the files from that scan on.
  - AutoBlock is unchanged: Pass before each data file, Block at the end of every scan. The beam is therefore blocked between queued scans and whenever the queue stops.
  - Save folder: queued scans 2..N skip `setup_data_folder()` in `runScan()`, so they keep the folder of the first one, also after midnight. A Run without a queue and a custom folder (Browse) work as before. The ScanLog file name still follows the date.
  - Negative steps: rotary1Step / rotary2Step / rotary3Step take -99.99 .. 99.99. The minimum was 0; the maximum stays Qt's default 99.99, and the boxes keep 3 decimals.
  - "-22.500" is 38 px wide and does not fit the 48 px box (36 px for the text), so the three boxes are now 52 px wide (maximumSize). Nothing else in the rotary groups moved: all their widgets were compared at the opening size, the minimum size and 1920 x 1032.
  - A first version had 2 decimals instead. The review found that it refused 5.625 (360/64) and 1 um steps on Rotary1 (now the MTS50 filter slide, in mm), so it was withdrawn before use.
  - The planner (`build_step_array`, `ScanPlanner`) and the travel check already handled negative steps: full turns wrap, other travels refuse targets outside.
  - Window: minimum size 1551 x 994 and opening size 1661 x 994, both unchanged. The new button is 110 px (size hint 108) at all three sizes.
  - Code touched:
    - new: `queue_scan_configs`, `start_next_queued_scan`, `stop_scan_queue`, `count_nan_points`;
    - `check_instruments_ready`: optional parameters;
    - `runScan`: folder rule, data file list;
    - `_execute_scan_logic`: one line, which records each data file;
    - `on_scan_finished`, `on_handle_scan_error`, `on_scan_thread_finished`, `stopscan`, `exitApp`: queue stop and continue lines;
    - `send_scan_notification`: optional `scan=False` for the queue-stop mail.
  - The scan steps, AutoBlock, the data file layout and the file names are unchanged.
  - Found, NOT changed:
    1. Coupled rotary mode needs the same number of states on every active rotary. A set with the filter (Rotary1, 1 state) and the plate (Rotary2, 4 states) must therefore run with Rot. couple unticked (Cartesian product).
    2. A failed move during the positioning before a scan's first point is ignored, as before. The first point moves again, so it is not a NaN point.
    3. With Manu. Cali., Rotary2 targets outside the calibration table are clamped by `np.interp` in the shared `scan_func_core.py`. This existed before for targets above 360; negative steps from a small start angle now reach it too.
    4. A failed Block at the end of a scan only prints a warning, and the queue goes on, as for a single Run. Changed in the in-place entry below.
    5. A scan's "Notification mail sent / NOT sent" note arrives when the mail is out, usually after the next queued scan has opened its ScanLog block (1.1 s later). It is then written into that block and its mail.
    6. Closing the window with X between two queued scans ends the queue without a "Queue stopped" line or mail. X also leaves the instruments open and a running scan unstopped, as before; Exit does it properly.
    7. On Exit, the queue-stop mail is sent on a background thread just before the program quits, so it can be cut off, like the scan-end mail on Exit in v2.3.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - New `OPTP_System/tests/test_thz_queue.py`: 47/47 on v2.4. It runs the real scan worker with a fake PI stage, Kinesis axes, lock-in and flip mount.
  - The same test on v2.3: 1/19. Negative steps are refused, and the queue scenarios end at the missing Queue Conf. button.
  - Line-removal variants of v2.4, one new line or condition removed each time. Each fails its own checks:
    - data file list 34/35, stop at a scan's end 33/35, stop on a scan error 34/35, Stop 34/35, Exit 34/35;
    - folder rule 34/35, timer for the next scan 21/35, natural sort 29/35, AutoBlock agreement 33/35;
    - after review round 1: Pass channel agreement 39/42, readiness check of every file 40/42, readiness from the file instead of the UI 40/42, 1.1 s gap 41/42, mail of a stop between scans 41/42, end-of-queue line 41/42;
    - after review round 2: controls kept between scans 46/47, holding the next scan while a dialog is open 46/47, refusing a second queue 45/47, "after" for a stop between scans 46/47, controls back after a stop between scans 38/47, 1.1 s gap 46/47 (now certain: the check starts just after a full second).
  - With the path of v2.4:
    - `test_thz_v19_point_io` 44/44, `test_thz_notify` 29/29, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19;
    - `test_thz_v13_layout` 25/25 (v2.3 also 25/25), `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27;
    - `test_v43_live_process_file`: all checks passed.
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader.
  - Independent review by fresh Claude agents (Codex paused until 2026-12-25 09:00 by the user's instruction):
    - round 1 found the Pass channel gap, the 2-decimal regression, the 1 s file name collision, the readiness check made only at each scan's turn, and the missing mail between scans. All are fixed above. It also found items 3-5 of "Found, NOT changed";
    - round 2 found that during the 1.1 s gap every control was enabled. A Stop or Exit dialog let the next scan start inside it, a second queue replaced the first, Run interleaved, and Close Instr. could close the instruments under the next scan and leave the beam open. It also found the same-name check passing only by chance, the queue-stop mail taking its subject from the last scan, and the text-fit check covering one box. All are fixed above;
    - round 3: nothing serious; three low points, items 5-7 of "Found, NOT changed".
  - Not checked:
    - real instruments, that is, the three-set trial at the lab before the 16 sets: each file's own iPos1, iRot1, plate start and step, the filter and the blocker really moving, Stop in the middle;
    - a queue across midnight in real time;
    - opening and saving the .ui in Designer;
    - a second Qt version (the PATH python now has PySide6 6.11.0 too).

### PIStage v2.4 - flip mount moves in the ScanLog; a failed Block at the end stops the queue (in place)
- Date: 2026-12-24
- Main change: every Pass and Block of the flip mount during a scan, and every failed move, is now a ScanLog line with the date. A Block that fails at the end of a scan is logged, stops a running queue, and the scan's result and Notify subject say "beam NOT blocked". Requested by the user after the flip mount analysis (its first two recommendations), before v2.4 was used in the lab.
- Details:
  - Before: the moves were only printed (Live Process, no time stamp). A failed Block at the end of a scan printed a warning, and the queue went on with the beam possibly open. Nothing about it reached the ScanLog or the mail.
  - `set_flipmount_blocked`: when called from the scan (thread given) it writes `Beam PASS (flip mount position 1), <date>` or `Beam BLOCK (flip mount position 2), <date>` after a confirmed move. A failure is written as `Beam BLOCK FAILED: flip mount did not reach position 2, <date>`, with the exception text, or "flip mount not connected". The ScanLog prefix gives the time.
  - This covers every move made by a scan: the Pass before each data file, the Block before each temperature change, Record's Block, and the Block at the end. Manual moves (the Block/Pass button) write no ScanLog line.
  - `auto_block_after_scan`: a failed Block sets `_scan_block_failed`, which is reset at each scan start (`start_scan_log`).
  - `on_scan_finished` then stops a queue with the reason "the beam could not be blocked at the end of the scan". It adds " - beam NOT blocked" to the scan's result ("Scan finished - beam NOT blocked"), which is the Notify subject. `on_handle_scan_error` adds the same to "Scan error".
  - The queue is stopped, not retried: the beam may still be open, so a person has to look.
  - NOT changed: a failed Block before a temperature ramp still only warns, and the ramp goes on. The measurement owner wants it to stop the run before TEST 3 (cryostat), because a ramp with the beam open spoils that comparison unseen; offered for a later version. Also unchanged: when a scan plan is rejected after the Pass, a failed end Block can be written after that scan's ScanLog block, because the error ends the block first.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - `test_thz_queue.py` 50/50. New checks: 3 Pass and 3 Block lines with today's date in a 3-scan queue; none for a manual move; a Block that does not arrive at the end of scan 1 gives the FAILED line, "Queue stopped at scan 1/3 (q_set1.json): the beam could not be blocked at the end of the scan", one data file, and the result "Scan finished - beam NOT blocked".
  - The "beam blocked at the end" checks now read the fake flip mount itself. Before, a check passed without looking when the GUI had dropped the mount (found by the flip mount analysis).
  - Line-removal variants, each failing its own check: ScanLog line of a confirmed move 49/50, ScanLog line of a move that does not arrive 49/50, flag of a failed end Block 49/50, queue stop on a failed end Block 49/50, "beam NOT blocked" in the result 49/50.
  - With the path of v2.4: `test_thz_notify` 29/29, `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_v43_live_process_file` all checks passed, `test_realtime_reader thz` 27/27.
  - Not checked: real instruments (the real flip mount failing to arrive).

### PIStage v2.5 - Ref. Block (background reference per recipe), queue order window, Scan Queue box, Block/Pass button without the beam LED
- Date: 2026-12-24
- Main change: requested by the user after v2.4.
  - **Ref. Block**, saved in each recipe, lets one queue mix normal scans with background reference scans measured with the beam blocked.
  - Picking files for Queue Conf. opens an **order window**, where the run order can be changed.
  - A **Scan Queue** box below the ScanLog lists the queued scans and marks the one running now.
  - The beam state LED is gone: the **Block/Pass** button shows the state alone and is pressed (orange) while the beam passes, "like light coming through".
- Details:
  - **Ref. Block** (`fmRefBlock`, a checkable button with the AutoBlock look, between AutoBlock and Block/Pass):
    - with AutoBlock on, the scan blocks the beam at the point where AutoBlock would pass it before each data file, and checks that it arrived;
    - a failure aborts the scan ("Ref. Block could not block the beam"), which also stops a queue;
    - Record and the Block before each temperature change work as before;
    - each data file gets `beam_blocked` (1 = Ref. Block, 0 = beam passed; only with AutoBlock on); the ScanLog header says "Ref. Block: the whole scan with the beam blocked"; the Scan Queue box and the order window mark such scans "[beam blocked]".
  - Ref. Block needs AutoBlock. A queue refuses such a file by name, and Run refuses with its own message.
  - A Run with Ref. Block on asks for confirmation first, when the instruments are ready. Ref. Block stays on after a queue whose last scan used it, and after Imp. Conf. of a background recipe; the first review found a plain Run then measured blocked without notice. The queue's own starts are not asked: the order window shows the marks.
  - Recipe field `fmRefBlock`:
    - it is written only when on, so PIStage v2.4 and Thorlabs Stage1 v1.4 (same format, no such field) still load recipes with Ref. Block off, and refuse those with it on;
    - recipes saved before v2.5 load with Ref. Block off (`validate_scan_config` fills it in);
    - the queue's agreement and readiness checks use the validated values.
  - **Order window** (`ask_queue_order`, `_queue_order_dialog`): it replaces v2.4's Yes/No question. The picked files are listed in file-name order first (numbers by value); drag one (InternalMove) or select it and press Up / Down; OK starts the queue in that order, Cancel starts nothing. File names can carry any extra information.
  - **Scan Queue box** (`queueGroup` / `queueList` on Inst. Config. & Log, below the ScanLog; `show_scan_queue`, `mark_scan_queue`):
    - a grey bold title row ("Scan Queue: N scans, started ..."), then the scans in their order, styled like the temperature list;
    - the running scan is light green and bold (scrolled into view), finished ones ✓, the one that stopped the queue ✗ (reason in its tooltip), unmarked ones not run;
    - a new queue replaces the list.
  - **Block/Pass button**:
    - `show_flipmount_state` checks it only while the beam is confirmed to pass; `on_fm_manual_toggled` passes on press and blocks on release;
    - a failed manual move whose read also fails, or a read that is neither position (Kinesis reports 0 between positions), shows "Block / Pass" (unknown) instead of a guess (`update_flipmount_indicator`); with the LED gone the button is the only indicator;
    - `FM_Indicate` was removed from the .ui and the .py; comments no longer name it.
  - Layout (native platform, window off screen):
    - Flip Mount row: activeFlipMount | FM_connect | fmPassCh | AutoBlock | Ref. Block | Block/Pass (columnstretch 1,1,3,3,3,3). The buttons are 81 / 81 / 85 px at the opening and minimum sizes and 85 px each at 1920 x 1032; their texts need 69 / 68 / 81 px with padding.
    - The minimum window width grows from 1551 to 1607 px, accepted by the user; the opening size stays 1661 x 994.
    - Inst. Config. & Log: ScanLog : Scan Queue = 2 : 1 (the user's choice), about 38 ScanLog lines and 8 queue rows at the opening size (59 ScanLog lines before).
  - Found, NOT changed:
    1. The Block/Pass button now passes on press only in PIStage v2.5. ThorlabsStage v1.4, OPTP, MO and OPTP Imaging still block on press, which is easy to mix up on the same flip mount.
    2. If the position read fails right after a successful connect, the mount is dropped but the FM_connect LED stays lit (as in v2.4).
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - `test_thz_queue.py`, which now defaults to v2.5: 73/73 on v2.5. On v2.4 it gives 50/70: every v2.4 check passes and every v2.5 check fails. New checks:
    - Ref. Block in a 3-scan queue: flip mount 1,2 | 2,2 | 1,2, every read of scan 2 at the block position, `beam_blocked` 0/1/0;
    - a Ref. Block that raises aborts the scan and stops the queue with the beam blocked;
    - the refusals without AutoBlock (queue and Run); the Run confirmation (No starts nothing, Yes measures blocked, none when Ref. Block is off or an instrument is missing);
    - the field left out when off; an old recipe loading;
    - the order window: Up in the built dialog, and OK / Cancel on the real `ask_queue_order` kept off screen; the queue run in a chosen order;
    - Scan Queue marks (running green and bold, ✓, ✗, unmarked) after a complete queue, Stop, and Stop between scans;
    - the reversed Block/Pass button with pixel colours; unknown after a failed move and read, and after a read of 0; no FM_Indicate;
    - the Flip Mount row's text fit at three sizes.
  - Line-removal variants, each failing its own checks:
    - Ref. Block at the Pass point 62/65, `beam_blocked` 63/65, old recipes 64/65, AutoBlock rule 64/65, ScanLog header 64/65;
    - chosen order 64/65, Up/Down 64/65, Scan Queue filled 60/65, running mark 64/65, pressed = Pass (move) 64/65, pressed = Pass (display) 64/65;
    - after review round 1: Run handler 68/71, Run confirmation 69/71, Run refusal 70/71, unknown after a failed read 70/71, field left out 70/71, queue refusal 69/71;
    - after round 2: unknown for a reading between positions 72/73, no question before a refusal 72/73.
  - With the path of v2.5: `test_thz_notify` 29/29, `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks passed.
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader.
  - Independent review by fresh Claude agents (Codex paused until 2026-12-25 09:00):
    - round 1 found the Ref. Block left on before a plain Run, the guessed button state after a failed move and read, v2.5 recipes refused by v2.4 / Thorlabs Stage1 v1.4, and a misleading "instruments not ready" text. All are fixed above;
    - round 2 found nothing serious. It reported the reading of 0 and the question before a refusal, both fixed, and the FM_connect LED, item 2 of "Found, NOT changed". A second reviewer also loaded an export with the validators of PIStage v2.4 and Thorlabs Stage1 v1.4.
  - Not checked: real instruments (the real flip mount's reading while it moves; a queue mixing Ref. Block scans in the lab); opening and saving the .ui in Designer.

### PIStage v2.6 - status bar strip; Save Name and save path as read-only readouts
- Date: 2026-12-25
- Main change: the first two proposals of the UI density review, chosen by the user.
  - During a scan, a strip at the right of the status bar shows the queue position, each scanning axis's point out of its total, the beam state and the scan time. Before, the progress was only in the Curr.NO boxes, without totals, and the queue position was on the other tab.
  - Save Name and the save path looked like inputs, but the program only writes them. They are now read-only grey readouts, like the scan progress boxes.
  - Rot1's labels stay in degrees: the user's decision, because the linear filter slide on Rot1 is a temporary arrangement.
- Details:
  - A QLabel is added with `statusbar.addPermanentWidget`. `refresh_scan_status()` writes, for example, `Queue 3/16 set03.json  |  Stage1 412/820  |  Rot2 2/4  |  Beam PASS  |  05:31`:
    - the queue part only while a queue runs;
    - an axis only when it is active and has more than one point;
    - the points are the planner's stepNO numbers (as in Curr.NO, from `update_curr_stepNOs`);
    - the totals come from `scan_status_totals()` at Run, with the planner's rule: step-0 segments are skipped, the NOs add up, and no segment left means 1;
    - the beam state comes from `show_flipmount_state` (PASS, BLOCKED, ?);
    - the time comes from `time.monotonic()` at Run (no jump at a daylight-saving change) and a 1 s QTimer that runs only during a scan; afterwards the strip shows `last scan m:ss`.
  - It is refreshed at start-up, at every point, every second, every beam change and every Scan Queue mark. The marks matter when a queue stops between scans; without them the strip kept a stale queue position (found by a line-removal variant). The temporary messages (Imp. / Exp. Conf., Screenshot) still appear at the left.
  - Several rotaries stepping together are shown as one `Pol k/N`, not as Rot1 / Rot2 / Rot3 numbers. Each rotary's own number (`pol_idx % len(sequence)`, also in the Curr.NO boxes) is right only for a single rotary, or for the innermost one in independent mode: Rot1 out / in x Rot2 showed Rot1 1/2, 2/2, 1/2 ... while the filter stayed put (found by the review).
    - The scan sends `pol_NO` = pol_idx + 1 with the point numbers: one line in `_execute_scan_logic`.
    - N is the common count (coupled, or with a calibration table) or the product of the counts (independent).
  - The label has a minimum width of 1 px, so its text never sets the window's minimum width. With PySide6 6.11 the minimum width did not change without it either; it is kept as a guard.
  - `dataFileName` and `dataSavePath`: `readOnly` and `mytype = readout`.
    - The readout style sheet drops the native frame and would make them 20 px high. With that, the "..." button, square to the path box, showed only its middle dot, and Save Name sat 3 px below Scan Mode (found by the review).
    - At start-up both boxes now get the height of the native line edit beside them (`ext_info`): 26 px with PySide6 6.11, 22 px with 6.10. The "..." button is made as wide, which replaces the earlier `sizeHint` line. Geometry as in v2.5.
  - Window: minimum 1607 x 994 and opening size 1661 x 994, both unchanged; status bar 21 px as before. The strip's text fits at the minimum size.
  - Found, NOT changed (older than v2.6):
    1. The Curr.NO boxes of Rot1 / Rot3 still show `pol_idx % len` when several rotaries step independently.
    2. `setup_dataFile_Name` sets the Save Name box from the scan thread (a Qt widget changed outside the GUI thread).
    3. The strip has no overall, repeat or temperature progress; during a temperature change it keeps the last file's points.
    4. Without a flip mount it shows `Beam ?`.
  - NOT done (other review proposals, for later): moving set-once settings to Inst. Config.; labels and tooltips; dimming inactive instruments; collapsible idle panels; recipe-first runs.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - `test_thz_queue.py`, which now defaults to v2.6: 85/85 on v2.6. On v2.5 it gives 74/84: the v2.6 checks fail, and the stale-queue check is skipped without a strip. New checks:
    - the strip during queued scan 1 (queue position, Stage1 k/5, Rot2 j/2, Beam PASS, time, timer running) and after the queue (Beam BLOCKED, "last scan", no queue part);
    - the strip filled at start-up; totals from the step boxes (also 1x3, 0x5, 2x2 = 5 points, and a rotary with step 0 = 1 state);
    - point numbers from a scan point; a new scan starting at point 0; the timer stopped after the scan; no stale queue part after a stop between scans;
    - "Pol 1..4 of 4" read after every point of a real 2 x 2 independent scan, with no per-rotary numbers, and Pol 2 for coupled rotaries;
    - a very long strip text keeping the minimum width;
    - both save boxes read-only readouts as high as `ext_info`, and the "..." button square with room for its dots.
  - Line-removal variants, each failing its own check:
    - point numbers 77/78, totals 77/78, one-second timer 77/78, beam state 76/78, last scan time 77/78, refresh with the queue marks 78/79 (once its check was added);
    - after the review: pol number from the scan 84/85, Pol instead of rotary numbers 83/85, save boxes as high as the line edit 84/85, refresh at start-up 84/85, timer stop 84/85, points reset per scan 84/85.
    - The label's minimum width fails no check, as described above.
  - With the path of v2.6: `test_thz_v13_layout` 25/25 (the "..." button square on the path box's line), `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks passed.
  - `test_thz_notify` gave 29/29 three times. One run gave 28/29: its clipboard check read an empty clipboard while other test processes ran, a known effect.
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader.
  - Independent review by a fresh Claude agent: nothing serious.
    - It found the Rot1/Rot3 numbers on the strip and the 20 px boxes with the one-dot "...". Both are fixed above, as are its smaller points: the strip blank at start-up, the clock, an unused import, and test gaps for totals, the per-scan reset and the timer.
    - Items 1-4 of "Found, NOT changed" come from it.
  - Not checked: real instruments; the strip during a real 16-set queue; opening and saving the .ui in Designer.

### PIStage v2.7 - Pass channel and Record settings on Inst. Config.; inactive instruments greyed
- Date: 2026-12-25
- Main change: proposals 2 and 5 of the UI density review, chosen by the user (v2.6 itself looked almost unchanged to them).
  - The flip mount Pass channel and Record's settle time and averages are set once, so they left the Scan tab for Inst. Config. > PM config.
  - An instrument box whose 'active' box is unticked shows its title and labels in grey.
- Details:
  - `fmPassCh`, `pmSettle` and `pmAvgNO` moved, by script and with unchanged names, to rows 3-5 of PM config (`pmGrid`) with new labels:
    - `pmLabel_settle` "Record settle (s)" and `pmLabel_avg` "Record average (N)"; both boxes were unlabelled on the Scan tab;
    - `fmLabel_pass` "Flip mount pass".
  - The Flip Mount row is now activeFlipMount | FM_connect | AutoBlock | Ref. Block | Block/Pass (columnstretch 1,1,3,3,3). The Power Meter row is activePowerMeter | PMLed | Zero | Record | Realtime | display (0,0,1,1,1,1).
  - The AutoBlock tooltip says where the Pass channel is now; the Pass channel's own tooltip no longer mentions the beam-state light removed in v2.5. Recipes, the queue checks, the scan-disable loop and the tests find the widgets by name, so nothing else changed.
  - Record settle and average are now as wide as the other PM config boxes (274 px at the opening size). Before, they kept their 28 px from the cramped row, and 1000 showed as "10(".
  - A recipe that changes the Pass channel says so: a Live Process line and a message naming the old and the new channel. The box is out of sight now, and a wrong channel swaps AutoBlock's Pass and Block. Imp. Conf. and the first scan of a queue can do this; later queued scans cannot, because all queued files must agree on the channel.
  - Tried and withdrawn at the user's request: moving the iTC Wait, heater limit and stable count to a new "iTC config" tab. It left an empty area in the Mercury iTC box ("極其醜陋難看"). The box was restored line for line from v2.6, and the tab was removed.
  - Dimming:
    - a style-sheet rule `*[inactive="true"] { color: #A0A0A0; }`;
    - `update_inactive_dimming()` sets the dynamic property on each instrument box in `DIM_GROUPS` and on its labels, then re-polishes them: Lock-in 1/2, Stage1/2, Rot1/2/3, Flip Mount, Power Meter, Mercury iTC, and Temperature Scan, which follows ScanT;
    - it runs at start-up, on every change of those boxes, and after a configuration was applied (`apply_scan_config` sets the boxes with signals blocked);
    - the controls stay usable, buttons and inputs keep their colours, and nothing moves (measured).
    - Rot3's coupling and calibration buttons are buttons, so they never grey.
    - The 'active' boxes start unticked, so right after start-up every box is grey until the instruments in use are ticked or a recipe is loaded.
  - Window:
    - the minimum width is 1509 px (1607 in v2.6); the opening size is unchanged at 1661 x 994;
    - at the opening size the left columns are 399 px wide (442-445 before) and the right column wider; at 1920 x 1032 the layout is as in v2.6;
    - button texts fit at the three sizes (AutoBlock 69 of 92 px, Ref. Block 68 of 92, Block / Pass 81 of 92 at the minimum size).
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - `test_thz_queue.py`, which now defaults to v2.7: 97/97 on v2.7. On v2.6 the v2.7 checks fail (87/92 before the later checks were added). New checks:
    - the three settings in PM config, the iTC settings in the Mercury iTC box, the tabs PM config and Notify;
    - the moved recipe fields still recipe fields, disabled during a scan and enabled after it;
    - the minimum width below 1607 px (1509); the AutoBlock tooltip;
    - every box dimmed right after start-up; active ones not; ticking undims at once and nothing moves;
    - label text darkest grey level 160 dimmed against 26 active; the dimming following an Imp. Conf. file;
    - each of the 11 active boxes dimming exactly its own box (Temperature Scan following ScanT);
    - the Record boxes as wide as the others, with 1000 shown in full;
    - a recipe with the other Pass channel announcing the change, and one with the same channel saying nothing.
  - Line-removal variants, each failing its own check: dimming after a configuration 91/92, on a box change 91/92, at start-up 92/93, re-polish 91/92, the style rule removed from a copy of the .ui 92/93, the Pass channel message 96/97, Temperature Scan mapped to activeiTC 96/97.
  - With the path of v2.7:
    - `test_thz_v13_layout` 25/25 (the Mercury iTC and Temperature Scan boxes on the plot columns, "500.000 K", the square "...", the Rot3 row, the jog rows), `test_thz_main_live_process` 18/18;
    - `test_thz_notify` 29/29 (one earlier run gave 28/29, its clipboard check, while other test processes ran);
    - `test_thz_v19_point_io` 44/44, `test_thz_lockin_leds` 19/19, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks passed.
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader.
  - Independent review by a fresh Claude agent: nothing serious.
    - It found the Pass channel changeable out of sight by a recipe, a test that could not catch a wrong box mapping, the 28 px Record boxes and the stale tooltip text. All are fixed above.
    - It measured the text fit at the three sizes (nothing clipped; tightest the lock-in readout -8.8888e-05, 69 of 71 px at the minimum size) and dimming costs of about 1 ms per toggle.
    - It notes that #A0A0A0 on the window background is about 2.3:1 contrast: legible but faint.
  - Not checked: real instruments; opening and saving the .ui in Designer.

### ThorlabsStage v1.5 - Queue Conf., negative rotary steps, beam history in the ScanLog, Ref. Block, Scan Queue box, Block/Pass button without the beam LED, status bar strip, read-only save boxes, set-once settings on Inst. Config., inactive instruments greyed (from PIStage v2.4 - v2.7)
- Date: 2026-12-25
- Main change: new version `THz_emission_system_ThorlabsStage_v1.5.py` / `.ui`, copied from v1.4 (window title "THz Emission Measurement System (Thorlabs Stage1) v1.5", recipe application version "ThorlabsStage 1.5"; QSettings org `THz_emission_system_ThorlabsStage` and data folder as in v1.4). At the user's request ("copy each system as the latest version and make today's changes up to v2.7 there, adapted to each system"), it gets the PIStage v2.4 - v2.7 changes of 2026-12-24/25. The behaviour, the reasons and the reviews are in those entries (and in the in-place v2.4 entry); this entry says what was done here and where it differs.
- Details:
  - How:
    - The PIStage v2.3 -> v2.7 change was merged into the v1.4 copy with `git merge-file` (base PIStage v2.3, other PIStage v2.7), for the .py and the .ui.
    - ThorlabsStage v1.4 differs from PIStage v2.3 only in Stage1 (a Kinesis stage: `move_to()` returns nothing, so the position is read back with `position()`), its serial box, ranges and label, the Rotary1 default serial, the settings org and the version strings. No v2.4 - v2.7 hunk touches those lines, so the merge had conflicts only at the three version strings, resolved to v1.5's.
    - A difflib comparison of v1.4 -> v1.5 with PIStage v2.3 -> v2.7, version strings normalised, gives the same 428 added and 43 removed lines in the .py and the same 315 / 169 in the .ui. `git diff --stat` gives the reference's numbers too (.py +428 -43, .ui +312 -166).
    - One comment adapted afterwards: old recipes are those "saved before v1.5 (PIStage v2.5)".
  - Each item checked against v1.4's own code:
    - Queue Conf. (natural sort, every file validated, readiness of every file's instruments, AutoBlock and Pass channel agreement, the 1.1 s gap with the controls kept as during a scan and held while a modal dialog is open, the stop rules including NaN points, one save folder per queue, the ScanLog lines, the queue-stop mail between scans): ported unchanged. `validate_scan_config`, `apply_scan_config`, `check_instruments_ready`, the ScanLog code and the Notify code are the same in v1.4 as in PIStage v2.3 (the Notify code came from ThorlabsStage v1.4).
    - Negative rotary steps (-99.99 .. 99.99, 3 decimals, boxes 52 px): ported. The planner (`ScanDataCore.build_step_array`, `ScanPlanner`, shared) and v1.4's travel check in `_execute_scan_logic` (`resolve_target()` for the rotaries, `travel_limits()` otherwise) are the same code as in PIStage: full turns wrap, other travels refuse targets outside. The new test runs a -22.5 deg step through the real worker (135 -> 112.5 deg on the full-turn plate).
    - Flip mount moves of a scan as dated ScanLog lines; a failed Block at the end stops the queue, and the result says "beam NOT blocked": ported unchanged.
    - Ref. Block, the order window, the Scan Queue box (ScanLog : queue = 2 : 1) and the Block/Pass button without `FM_Indicate` (pressed, orange = Pass; "Block / Pass" when unknown): ported unchanged. `fmRefBlock` is written only when on, so v1.4 loads v1.5 recipes with Ref. Block off and refuses those with it on, as PIStage v2.4 does; it also refuses v1.5 recipes with a negative rotary step (its step boxes start at 0; corrected after the review, see the next entry). v1.4 recipes load in v1.5 with Ref. Block off.
    - The status bar strip: ported unchanged. Its totals follow this system's planner rule, which is PIStage's: Stage1 and Stage2 are planned with the same `build_step_array` (step-0 segments skipped, the NOs add up, none left = 1 point). Several rotaries stepping together show `Pol k/N`.
    - Save Name and the save path as read-only readouts as high as `ext_info`, with the square "...": ported unchanged (26 px with PySide6 6.11).
    - `fmPassCh`, `pmSettle` and `pmAvgNO` on Inst. Config. > PM config with their labels, the Record boxes full width (278 px at the opening size), the message when a recipe changes the Pass channel: ported unchanged.
    - Dimming: the style rule `*[inactive="true"] { color: #A0A0A0; }` as in PIStage v2.7. `DIM_GROUPS` needs no change: this .ui has the same 11 'active' boxes and instrument boxes under the same object names (Lockin 1 / 2, Stage1 / 2, Rot1 / 2 / 3, Flip Mount, Power Meter = `groupBox_4`, Mercury iTC = `groupBox`, Temperature Scan = `groupBox_2` following ScanT). It is updated at start-up, on every toggle and after `apply_scan_config`.
    - Not ported: the iTC settings move (withdrawn in PIStage v2.7 at the user's request; the Mercury iTC box is as in v1.4), and the Rotary1 default serial 27255354 (an in-place PIStage v2.3 change for PIStage's hardware; v1.5 keeps 27004364).
  - Stage1 is not touched: every new hook is in the flip mount, data file, queue, status bar and dimming code. The Stage1 move with its read-back is as in v1.4.
  - Deviations from PIStage v2.7: the version strings and the recipe version; the settings org; the old-recipe comment; the Rotary1 default serial; Stage1 as in v1.4. Everything else is line for line PIStage v2.7.
  - Window (native platform, window off screen, PySide6 6.11):
    - opening size 1661 x 994 (unchanged); minimum size 1509 x 994 (v1.4: 1551 x 994), as PIStage v2.7.
    - All named widgets have PIStage v2.7's geometry at the opening size, the minimum size and 1920 x 1032, apart from two older ThorlabsStage differences: the Stage1 jog row sits 1 px further left (Stage1 ranges), and the Instrument Connections column is 4 px wider ("Stage1 (Thorlabs)").
    - Text fit of every visible label, button and check box, and of long values in the step boxes (-99.990), the Record boxes (600, 1000) and the Stage1 boxes (219.999, -219.999), at the three sizes on both tabs: 438 checks, nothing clipped (PIStage v2.7 the same). In v1.4, 600 and 1000 did not fit the 28 px Record boxes.
    - In v1.4 the minimum width also follows the Block/Pass text: 1551 px with "Block / Pass", 1514 with "Blocked", 1547 with "Pass". In v1.5 it stays 1509 px with each, because the Flip Mount row has room since the Pass channel left it.
  - Found, NOT changed:
    1. The "Found, NOT changed" items of PIStage v2.4 - v2.7 apply here as well: coupled rotaries need equal state counts (filter + plate sets run with Rot. couple unticked); a failed positioning move before the first point is ignored; Manu. Cali. clamps Rotary2 targets outside the table; the "Notification mail sent" note can land in the next queued scan's block; X between queued scans ends the queue without a line or mail; the queue-stop mail on Exit can be cut off; a failed Block before a temperature ramp only warns; the FM_connect LED stays lit when the position read fails right after connecting; the Curr.NO boxes of Rot1 / Rot3 with several independent rotaries; `setup_dataFile_Name` sets the Save Name box from the scan thread; no overall, repeat or temperature progress in the strip; `Beam ?` without a flip mount; every box grey right after start-up; #A0A0A0 at about 2.3:1 contrast.
    2. The Block/Pass button now passes on press in PIStage v2.5 - v2.7 and in ThorlabsStage v1.5 (PIStage v2.5's item 1 no longer applies here). OPTP Imaging is not part of this round and still blocks on press.
    3. The Stage1 peak tracking in `_execute_scan_logic` runs only in a scan mode `1D_THz`, which THz Emission does not have (THz_Scan, 2D_THz, THz_pol), so it never runs, as in v1.4 and PIStage. A Ref. Block scan therefore cannot move iPos1 through it.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent; the existing tests ran with `SYS_COM_MAIL_DIR` pointed at an empty folder, so no account file was read):
  - New `OPTP_System/tests/test_thz_thorlabs_queue.py`: 98/98 on v1.5 (three runs), 5/56 on v1.4.
    - It is `test_thz_queue.py` adapted to this system: Stage1 is a fake Kinesis stage (`move_to()` returns nothing, `position()` reads back, travel 0 .. 220 mm); the window checks use this system's sizes (opening 1661 x 994, minimum width at start-up below v1.4's 1551 px, minimum not above 1551 x 994); an old recipe says "ThorlabsStage 1.4"; one new check that the settings org and the recipe version are this system's own.
    - The stop scenario waits until the strip shows "Beam PASS" before it reads the strip. In `test_thz_queue.py` the Pass is recorded by the fake before its signal reaches the strip, and with three test processes running the strip still said "Beam BLOCKED" in 2 of 65 runs.
    - On v1.4 the static checks fail (negative steps refused, 48 px boxes), and every scenario stops at the missing Queue Conf. button, Ref. Block, strip or dimming.
    - On PIStage v2.7 it gives 67/98: PIStage's `round(self.stage1.move_to(...), 3)` fails with a Kinesis stage at every point, so every scan has NaN points; and the settings org differs. The reference `test_thz_queue.py` with the path of v1.5: 97/97.
  - Line-removal variants of v1.5, 65 in all (the source string changed before exec, two on a copy of the .ui), each failing its own checks:
    - Queue Conf.: natural sort 91/98, readiness of every file 96/98, readiness read from the file 96/98, AutoBlock agreement 94/98, Pass channel agreement 95/98, 1.1 s gap 97/98, controls kept between scans 97/98, next scan held while a dialog is open 97/98, second queue refused 96/98;
    - stop rules: NaN points 96/98, the stop at a scan's end 93/98, a scan error 96/98, Stop 95/98, Exit 97/98, a scan that cannot start 89/98, "after" for a stop between scans 96/98, the controls back after it 74/98, its mail 96/98;
    - folder, ScanLog and files: one save folder 97/98, the line per queued scan 96/98, the end-of-queue line 97/98, the data file list 96/98; negative steps (the .ui minimum removed) 90/98;
    - beam history: the line of a confirmed move 97/98, of a move that does not arrive 97/98, the flag of a failed end Block 97/98, the queue stop on it 97/98, "beam NOT blocked" 97/98;
    - Ref. Block: at the Pass point 94/98, `beam_blocked` 95/98, old recipes 32/56 (v1.5's own exports with Ref. Block off then no longer load either, so most scenarios cannot start), field left out 97/98, queue refusal 96/98, Run handler 94/98, Run refusal 97/98, Run confirmation 95/98, no question before a refusal 97/98, ScanLog header 97/98;
    - order window and Scan Queue box: chosen order 97/98, Up / Down 96/98, box filled 93/98, running mark 97/98; Block/Pass button: pressed = Pass (move) 97/98 and (display) 97/98, unknown after a failed read 97/98, unknown between positions 97/98;
    - strip and save boxes: point numbers 96/98, totals 96/98, points reset per scan 97/98, one-second timer 97/98, beam state 92/98, last scan time 97/98, refresh with the queue marks 97/98, refresh at start-up 97/98, timer stop 97/98, pol number from the scan 97/98, Pol instead of rotary numbers 97/98, save boxes as high as the line edit 97/98;
    - Inst. Config. and dimming: dimming after a configuration 97/98, on a box change 96/98, at start-up 97/98, re-polish 97/98, the style rule (removed from a copy of the .ui) 97/98, the Pass channel message 97/98, Temperature Scan following ScanT 97/98.
    - They ran three at a time while other test processes ran. A first round, before the stop scenario waited for the strip, gave the same counts except for: the two variants hit by the race above (one more failure each); the beam-state variant (96/98; with the wait, the strip never shows the beam, so Stop comes only after the queue has ended: 4 more failures); and one variant that had to be rewritten with `pass` to stay valid Python.
  - With the path of v1.5 (v1.4 in parentheses):
    - `test_thz_thorlabs_stage1` 18/18 (18/18), `test_thz_v13_layout` 25/25 (25/25), `test_thz_main_live_process` 18/18 (18/18), `test_thz_lockin_leds` 19/19 (19/19);
    - `test_thz_v19_point_io` 44/44 (44/44), `test_rotary_coupling thz` 20/20 (20/20), `test_realtime_reader thz` 27/27 (27/27), `test_v43_live_process_file` 10/10 (10/10);
    - `test_thz_notify` 29/29 twice when run alone. In the batch it gave 28/29 on v1.5 and on v1.4 alike: its clipboard check read an empty clipboard while other test processes ran, a known effect.
  - Python compile passes; CRLF kept; the .ui parses as XML, loads in QUiLoader and has every `self.ui` name the .py uses; `git diff --check` is clean; no `currentIndex` or geometry change in the .ui.
  - Not checked: real instruments (a queue with the Kinesis Stage1 and the real flip mount); opening and saving the .ui in Designer; a second Qt version (the PATH python also has PySide6 6.11); `test_v43_itc_ethernet` (it has a live part that talks to the Mercury iTC when it answers). No independent review of this port: its change set is line for line PIStage v2.7's, which fresh agents reviewed for each PIStage version.

### ThorlabsStage v1.5 - review fixes (in place)
- Date: 2026-12-25
- Main change: a read-only Codex review of the port found defects in the code that v1.5 shares with PIStage v2.4 - v2.7. Four were fixed in v1.5 in place (the version strings did not change); PIStage v2.8 has the same fixes.
- Details:
  - F1, beam state after a failed flip mount move: before, the Block/Pass button and the strip kept the last confirmed state, e.g. BLOCKED after a Pass that failed. Now `set_flipmount_blocked` calls a nested `unknown()` after a move that raises or does not arrive: it clears `_fm_blocked_since` (Record then waits its full settle time) and emits `fm_block_led(None)` from the scan, or calls `show_flipmount_state(None)` without a thread. `ScanThread.fm_block_led` is `Signal(object)`: a `Signal(bool)` turns None into False, which shows "Beam PASS".
  - F2, no overwritten data file: when `<name>.h5` exists, `_2`, `_3` ... is added before `.h5`, before the ScanLog "Data file" line. A queue keeps its folder after midnight, where a time of day can come again.
  - F3, polarization total of the strip: `scan_status_totals` now follows the planner (`build_pol_states`). Independent mode multiplies the states of every rotary, ticked or not (an unticked rotary does not move, but its states still repeat the points); coupled mode uses the ticked rotaries; with a calibration table, Rotary2's states set the count. "Pol k/N" is shown when several ticked rotaries step, or when an unticked one adds states. Before, an unticked Rotary3 with 2 states showed "Rot2 k/2" for a scan of 4 polarization states, and a calibration table with Rot1 at 3 steps showed "Pol k/3" for 2 states.
  - F7, Queue Conf. tooltip: one scan per file (with temperature points, one data file per point); the order window lists the files in file-name order and takes a drag or Up / Down.
  - Found by the review, NOT changed:
    1. A queue whose files all have AutoBlock off can leave the beam passing: by design, the user runs such sets with a manual beam.
    2. A failed Record Block does not stop the queue, like the Block before a temperature ramp: a decision for the user.
    3. A Mercury iTC without a temperature UID passes the readiness check (older than v1.5).
    4. The next-scan timer is not cancelled when a queue stops: harmless now, because `start_next_queued_scan` checks the queue and the scan state, and F2 prevents same-name files.
    5. The NaN count counts each failed point once per active lock-in.
    6. v1.4 refuses v1.5 recipes with a negative rotary step (its step boxes start at 0); the compatibility sentence of the entry above is corrected.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - `test_thz_thorlabs_queue.py`: 109/109 on v1.5 (two runs), 5/61 on v1.4. On the v1.5 code before the fixes (rebuilt from the merge and run as a source-string variant, with the old .ui): 102/109; exactly the seven checks of the fixes fail.
  - New checks:
    - section 8 of `test_thz_queue.py`, split into four scenarios so that one failure does not skip the others: a read error shows unknown; the scan's signal carries None; an existing file name gives `name_2.h5` and the old file is kept; an unticked Rotary3 with 2 states doubles the total; coupled mode counts only the ticked rotaries; the tooltip. The coupled check is a guard: the old code already handled coupled mode, so it passes before the fix too.
    - three real scans compare the strip's total with the polarization axis of the data file: independent with an unticked Rot3 (4 and 4), a calibration table (2 and 2), coupled (2 and 2). Before the fix: 4 and 2, 2 and 3.
    - a real failed Pass: the beam states given to the button are False, True, None, True, so unknown arrives through the scan's signal.
    - the two test gaps the review found: the complete queue now checks the Stage1 targets of every recipe at the Kinesis fake (positioning, then 5 points of 1 um per plate angle), not only iPos1 in the data file; the third recipe starts at 14 mm, so a stale start position cannot pass. After a failed Pass and after a failed Ref. Block the fake's command history must show the end-of-scan Block (1,2 | 1,2 and 1,2 | 2,2); the final position could not show it, because the fake starts blocked.
    - the same-name check also requires names without `_2`: with F2 a suffix keeps two files apart even without the 1.1 s gap, and the gap's variant would no longer fail.
  - Variants, each failing its own checks: the code before the fixes 102/109; no `unknown()` after a move that raises 108/109, after a move that does not arrive 108/109; `Signal(bool)` 107/109; file overwritten 108/109; old strip totals 107/109; old tooltip (a copy of the .ui) 108/109; Stage1 targets 0.5 um off with the data file's iPos1 unchanged 108/109; Stage1 positioning to a fixed 10 mm 108/109; no end-of-scan Block after an abort 106/109, while the final-position checks still pass; the 1.1 s gap removed 108/109 (files `..._same.h5` and `..._same_2.h5`). The variant counts of the entry above were measured before these fixes.
  - `test_thz_queue.py` (PIStage's test, default now v2.8) with the path of v1.5: 104/104.
  - Not checked: real instruments (the real flip mount failing to arrive; a real file name collision after midnight); opening and saving the .ui in Designer.

### ThorlabsStage v1.5 - second review fixes (in place)
- Date: 2026-12-25
- Main change: two more fixes from the Codex review of PIStage v2.8, whose v2.4-v2.7 code ThorlabsStage v1.5 shares (R1, R5 in the PIStage v2.8 entry below): the data file is created exclusively, and the beam state and Record's settle time are reset whenever the flip mount is lost.
- Details: as R1 and R5 of PIStage v2.8.
- Verification (opto_test; native platform, window off screen; no hardware; temporary settings and data; no mail): `test_thz_thorlabs_queue.py` 109/109 on v1.5, `test_thz_queue.py` with the path of v1.5 104/104.

### PIStage v2.8 - review fixes; darker inactive grey; Flip Mount / Power Meter rows
- Date: 2026-12-25
- Main change:
  - Fixes from two read-only Codex reviews:
    - the review of the ThorlabsStage v1.5 port, whose v2.4-v2.7 code is PIStage's (F1, F2, F3, F7);
    - the review of v2.8 itself (R1, R5).
    - The user allowed reviews by Codex only.
  - The inactive grey is darker: #808080 instead of #A0A0A0 (user request). The contrast against the window background is about 3.6:1 instead of 2.3:1.
  - The Flip Mount and Power Meter rows no longer leave an empty patch at wide windows.
  - The user found the left half of the Scan tab (the instrument boxes) crowded. Two layout variants of it were made beside the v2.8 `.ui` for review in Qt Designer: A, compact tables; B, Setup | Live tabs. A command-line letter ran them. The user kept the original layout, so the variants were removed again before any commit (see "review follow-ups" below).
- Details:
  - **F1, beam state after a failed move.** A failed flip mount move now shows the beam state as unknown on the Block/Pass button and on the status strip. This covers an exception, a position that is not the target, a failed read and no mount at all. Before, the last confirmed state stayed, so the strip could read "Beam BLOCKED" while the mount might pass. Record's settle time restarts. `fm_block_led` is now `Signal(object)`, with None = unknown; a `Signal(bool)` turns None into False.
  - **F2 / R1, no overwritten data file.** A data file never overwrites an existing one: it is created with h5py mode `'x'`, and if the name exists, `_2`, `_3` ... are added. Its name is printed and logged after it was created. Since v2.4 a queue keeps its folder after midnight, where the time of day in the name can repeat a file from that day's morning; `h5py.File(..., 'w')` truncated such a file.
  - **F3, polarization total.** The status strip's polarization total follows `ScanPlanner.build_pol_states`:
    - coupled mode uses the ticked rotaries;
    - a calibration table uses Rotary2;
    - independent mode multiplied the states of every rotary, ticked or not. Since the follow-ups below, an unticked rotary adds no states, in the scan and on the strip.
    - "Pol k/N" is also shown when the rotaries' states combine. v2.6 showed "Rot2 k/2" during an 8-state scan.
  - **F7, Queue Conf. tooltip.** One scan per configuration, with one data file per temperature point; the order window, not only the file names, sets the order.
  - **R5, mount lost.** The beam state and Record's settle timestamp are also reset when the mount is closed or a connect fails. A failed connect also turns its LED off; it stayed lit when the read after a good connect failed (item 2 of "Found, NOT changed" in the v2.5 entry).
  - **Flip Mount / Power Meter rows.** The check box and LED columns no longer stretch (column stretch 0,0,1,1,1 and 0,0,1,1,1,0). The Zero / Record / Realtime buttons keep their old widths as minimum widths and share the extra width: no maximum width, and their size hint is ignored, so the row's preferred width does not change. At 1920 x 1032 the Power Meter row had a gap of about 97 px between the check box and the LED (found by the MO port).
  - **Found by the reviews, NOT changed in this entry** (for the user). Items 2 and 6, and the Reading boxes of item 8, were fixed later by the follow-ups below.
    1. A queue whose files all have AutoBlock off can stop with the beam passing. This is by design: such sets run with a beam set by hand.
    2. A failed Block for Record does not stop a queue, like the Block before a temperature ramp.
    3. A Mercury iTC without a temperature UID passes the readiness check, and the worker then skips the stabilization (older than v2.4).
    4. The 1.1 s timer of a stopped queue is not cancelled. This is harmless: the next start checks the queue and the scan state, and F2 keeps names apart.
    5. The NaN count counts a failed point once per active lock-in.
    6. In independent mode, an unticked rotary that keeps several states repeats every point that many times, because the planner multiplies all rotaries. F3 only shows it.
    7. The v2.5 entry says PIStage v2.4 and Thorlabs Stage1 v1.4 load recipes with Ref. Block off. Thorlabs Stage1 v1.4 refuses negative rotary steps.
    8. During a scan the lock-in Reading boxes keep their last Realtime value, and each rotary's Curr.NO uses `pol_idx % len`. Both are older than v2.8.
    9. `stage1CurrStep` / `stage2CurrStep` cannot show a negative step (minimum 0, older than v2.8).
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent), before the follow-ups:
  - `test_thz_queue.py` now defaults to v2.8: 104/104 on v2.8, 98/103 (exactly the five fix checks fail; the unknown state after a failed end Block is checked from v2.8 on) on v2.7.
    - New section 8: a failed move (read error) shows unknown; the scan's signal carries None; an existing file name gives `_2` with the old file kept; the polarization total with an unticked Rotary3; coupled mode counts the ticked rotaries; the tooltip.
    - The failed-end-Block scenario also checks the unknown state.
    - The stop scenario waits until the strip shows the Pass. This removes a race that the ThorlabsStage and MO ports found under load (2 of 65 and 11 of 67 runs).
  - With the path of v2.8: `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks passed.
  - `test_thz_notify.py` gives 28/29 on v2.8 and on v2.7 alike: only the clipboard check fails, because the session was locked and unattended.
  - The own layout (the rows, the grey) was also measured by the layout test of the variants: no clipped text and no widget overlapping a neighbour at three sizes.
  - Python compile passes; CRLF kept; the .ui parses as XML, loads in QUiLoader and compiles with `uic`.
  - Codex reviews (read-only, single engine by the user's order): the ThorlabsStage v1.5 port (12 findings) and v2.8 itself (10 findings). The fixes and the items not changed are listed above.
- Not checked: real instruments; a second Qt version.

### ThorlabsStage v1.6 - review follow-ups, darker inactive grey, Flip Mount / Power Meter rows (as PIStage v2.8)
- Date: 2026-12-25
- Main change: created from v1.5 (the port with its review fixes). It adds what PIStage v2.8 has beyond those fixes:
  - the review follow-ups of the last entry below;
  - the inactive grey #808080;
  - the Flip Mount / Power Meter rows without an empty patch.
  The A/B layout variants made for review were removed again (the user keeps the original layout).
- Details: the `.py` differs from v1.5 in the follow-ups and the version strings only; the `.ui` in the title, the grey and the two rows (10 lines).
- Verification: see the last entry below.

### PIStage v2.8, ThorlabsStage v1.5 / v1.6 - fixes from the OPTP and MO reviews (in place)
- Date: 2026-12-25
- Main change: the read-only Codex reviews of OPTP v4.9 and MO v3.5 found two more defects in code these versions share; fixed in place.
- Details:
  - The data file creation (R1 above) retried after any `OSError` whose path existed. A file that HDF5 created but could not initialize (a full disk, for example) would then be retried with `_2`, `_3` ... without end, and the scan would never reach its end Block. Now only `FileExistsError` (what h5py 3.16 raises for mode 'x' on an existing file, errno 17) is retried, at most 999 times; any other error ends the scan as before, so the end Block runs.
  - A queue that stops before its first scan ran (the file cannot be applied, or an instrument is lost between the checks and the start) left the beam as the alignment left it, because only a scan worker blocks at its end. With AutoBlock on, `block_if_queue_never_ran()` now blocks it there, confirmed by reading back. The queue's stop line (ScanLog, and the queue-stop mail) ends with "; the beam was blocked" or "; the beam could NOT be blocked". After a scan of the queue has run, its end Block has already done this.
  - The `queue_scan_configs` docstring: one scan per configuration, one data file per temperature point.
- Verification (as above): `test_thz_queue.py` 105/105 on v2.8, on ThorlabsStage v1.5 and on v1.6; 98/104 on v2.7, where the six review-fix checks fail. The new check: a queue whose first scan cannot start, with the fake mount passing at the start, ends with the mount blocked and the stop line saying so. `test_thz_thorlabs_queue.py` 109/109 on v1.5.

### PIStage v2.8 (in place), ThorlabsStage v1.6 - review follow-ups: a failed Block aborts the scan, an unticked rotary adds no points, the Lock-in readings during a scan; layout variants removed
- Date: 2026-12-25
- Main change: the user reviewed the layout variants and kept the original layout ("the layout suggestions are all mediocre"). The remaining review findings were to be fixed as suggested: items 2, 6 and the Reading boxes of item 8 in the v2.8 entry.
  1. **A failed Block aborts the scan.** With AutoBlock on:
     - The Block before a temperature change only printed a warning, and the ramp and the waits went on with the sample possibly exposed. The next cryostat test (TEST 3) needs the beam blocked through every ramp and wait.
     - A Block that failed for Record left the pump power unrecorded, and the scan went on to the Pass.
     - Both now abort the scan. The end Block still runs, and a queue stops.
  2. **Independent rotaries: an unticked rotary adds no points.** It keeps its start angle. Before, the states left in its step boxes multiplied the polarization states, so every point was measured that many times at the same angle.
  3. **Lock-in readings during a scan.** The Lock-in reading boxes show the scan's readings. Before, they kept a value from before the scan.
  - Also: the layout variants, their switch and their dimming were removed from v2.8 and ThorlabsStage v1.6.
- Details:
  - The aborts work like the other beam failures. `_scan_abort_reason` is set and the temperature loop ends; `auto_block_after_scan` still blocks at the end, and a Block that fails there too is reported as before. A queue stops with "scan aborted (AutoBlock could not block the beam before the change to 300.0 K)" or "scan aborted (Record could not block the beam)". The scan's ScanLog block ends with "Scan aborted: ..." and the same reason, which is also the result in its mail. No data file is written for that temperature point. `record_pump_power` sets the reason itself, its docstring says so, and the worker leaves the loop after it. A power meter that cannot be read still does not stop the scan.
  - The unticked rotary:
    - The scan's `build_pol_states` call gets NO = 0 for an unticked rotary; the planner then uses its start angle once.
    - `func_cores/scan_func_core.py` is shared with older versions and other systems, and was not changed.
    - Coupled mode and the calibration table already ignored unticked rotaries: no change there.
    - `scan_status_totals` multiplies only the ticked rotaries, so the strip still equals the planner.
    - A scan with such a rotary now writes the N_pol of the ticked rotaries (2 instead of 4 in the test). The travel check covers ticked rotaries only, as before, and an unticked rotary never moves.
  - The reading boxes: `update_lockin_charts` runs in the GUI thread on the scan's existing `lockin_update` signal. While a scan runs (`_scanning`), it now also writes Lock-in 1 / 2 X into `realDisChart1Num` / `realDisChart2Num`, the Realtime readouts; a failed read shows `nan`. A lock-in whose 'active' box is unticked keeps its box. Outside a scan the boxes stay Realtime's: `test_thz_v19_point_io` calls the slot outside a scan and expects that. There are no extra instrument reads, and Realtime stays off after the scan as before.
  - From the Codex review of these follow-ups: a Stop pressed while the mount moves to Block before a temperature change now ends the scan before the ramp (`_check_scan_stop` right after that Block). Before, the confirmed Block went on to the ramp and a new stabilization thread, which a Stop pressed earlier did not reach (an older race in this path).
  - This reverses an older choice: OPTP v3.x recorded "AutoBlock block failure still warns and continues, as requested" for the Block before a temperature change. The user's answer for TEST 3 now asks for the abort.
  - Ref. Block and peak tracking: no change here. THz Emission's scan-mode list (`_init_scanMode_combobox`) has no 1D_THz, so its Stage1 peak tracking never runs. OPTP v5.0 and MO v3.6 change their peak searches under Ref. Block; see their dev logs.
  - The variants removed:
    - `UI_FILE` and the command-line switch (with R7, its check), and the `dimWith` dimming. `update_inactive_dimming` is as in v2.7.
    - The files `..._v2.8_A.ui`, `_B.ui`, `ThorlabsStage_v1.6_A.ui`, `_B.ui` and `OPTP_System/tests/test_layout_variants.py`, all made the same night and never committed.
    - The own `.ui` keeps the darker grey and the two rows.
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - `test_thz_queue.py` 111/111 on v2.8 and `test_thz_thorlabs_queue.py` 115/115 on v1.6 (now its default).
  - New section 9 in both, 6 checks:
    - a temperature Run whose Block before the change does not arrive: no ramp, no data file, flip mount 2, 2 (the end Block sent), "Scan aborted: ..." in the ScanLog;
    - a queue of two Record recipes whose Record Block does not arrive: no file, the queue stops at 1/2 with the reason, flip mount 2, 2;
    - an unticked Rotary3 with 2 states: the data file has 2 polarization states, 10 reads, Rotary2 moves twice, the strip shows Rot2 k/2;
    - the reading boxes after a scan: Lock-in 1 '1.0000e+00', the unused Lock-in 2 keeps its text;
    - Stop pressed while the mount moves to Block before a temperature change: no ramp, no file, "Scan stopped by user";
    - both lock-ins used and Lock-in 1's last read failing: 'nan' and '1.0000e+00'; the slot called outside a scan leaves both boxes.
  - Changed: the section-8 strip check expects Rot2 k/2 for an unticked Rotary3 with 2 states, not Pol k/4. The Thorlabs test's real-scan comparison now expects (2, 2), not (4, 4).
  - Each fix, reverted on its own in memory (nothing written), fails its own checks on both programs:
    - the abort before a temperature change: the ramp runs and a file is written, flip mount 2, 1, 2;
    - Record's abort: both scans run, 2 files; without only its `break`: 1 file;
    - the planner call: 4 polarization states, 20 reads;
    - the strip: Pol k/4;
    - the reading boxes: 'stale1';
    - the Stop check after the Block: the ramp starts;
    - the `_scanning` condition: the slot outside a scan overwrites the boxes.
  - With the path of v2.8 and of v1.6: `test_thz_notify` 29/29, `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks passed, on both programs. Before the `_scanning` condition `test_thz_v19_point_io` gave 43/44 (its Clear Display check). Notify's clipboard check fails when two notify tests run at the same time; run alone, 29/29.
  - Python compile passes; CRLF kept.
  - Codex review of the follow-ups in all four systems (read-only, single engine by the user's order), 8 findings:
    - fixed: the Stop check after the Block before a temperature change (above); OPTP's and MO's own fixes are in their dev logs;
    - NOT changed (for the user):
      1. An unticked rotary's repeat box (Rot1 / Rot2 Rep.) still multiplies the polarization repeats. An unticked stage's repeat box does the same for its sweeps, and may be used on purpose; the follow-up concerned the step boxes.
      2. A data file saves every rotary's step array, but neither the active rotaries nor the rotation mode. The file alone does not say which rotary moved. It never did: coupled mode and the calibration table differ from the step arrays too. The ScanLog header lists the active rotaries and the mode.
- Not checked: real instruments (a flip mount that fails to block in the lab); opening and saving the `.ui` in Designer.

### PIStage v2.9 - the queue waits for Run, Del. Queue, soak after pass, lock-in settings in recipes, phase arrows, Settings box
- Date: 2026-12-26
- Main change (six user requests, made while TEST 1 runs on v2.8, which is not changed):
  1. Queue Conf. no longer starts the queue at once: it waits for Run.
  2. Del. Queue in the Scan Queue box deletes a queue that was added by mistake.
  3. Soak after pass (s) on Inst. Config. > PM config: with AutoBlock on, the scan waits this long after the beam pass, so the sample settles under the pump (heating, thermal expansion). Default 0 s.
  4. The PM config / Notify tabs sit in a group box, like the other boxes of that tab.
  5. Recipes carry the lock-in settings, for continuing and repeating measurements.
  6. The Phase boxes have arrows of 1 deg that apply at once, as OPTP v5.0.
- Details:
  - **Queue waits for Run.** `queue_scan_configs` sets up the queue and lists it as "waiting for Run (queued hh:mm)". The status bar says to press Run or Del. Queue.
    - `on_run_clicked` starts a waiting queue (`queue_waiting`, `start_scan_queue`): it validates all queued files and checks their instruments again (a calibration file or an instrument may have gone while it waited; it then warns and keeps waiting), the title then says "started" and the status bar "Scan queue of N scans started".
    - Each queued file brings its own settings, so the Ref. Block confirmation of a manual Run is not asked for the queue (the order window marks Ref. Block files, as before).
    - A second Queue Conf. while one waits is refused ("press Run ... or Del. Queue").
  - **Del. Queue** (`deleteQueue`, `delete_scan_queue`) deletes a waiting queue or clears the list of a queue that has ended.
    - It does nothing during a scan or between queued scans. The button is disabled then anyway, like the other buttons; Stop ends a running queue.
    - Stop (and Exit) with a queue waiting only delete it. Before, `stop_scan_queue` would have written "Queue stopped after scan 0/N" and sent its mail.
  - **Soak after pass** (`beamSoak`, 0-3600 s, `wait_beam_soak`): right after AutoBlock's confirmed Pass, before the data file and the first point. This is once per scan, or per temperature point of a temperature scan, where AutoBlock passes.
    - Not for a Ref. Block scan (beam blocked); no wait with AutoBlock off (the beam is not switched).
    - The wait runs in steps of 5 s with the stop check of `_sleep_unless_stopped`. Stop ends it within 0.5 s; the scan then ends without a data file and blocks the beam as for any stop.
    - ScanLog lines: "Beam soak: waiting N s after the beam pass", "Beam soak complete" or "Beam soak interrupted by stop request (n s left)". The header line "AutoBlock : on (...), soak N s after pass" appears when N > 0.
    - The soak is a recipe field written only when not 0. Recipes without it (v2.8 and earlier, the 2026-12-26 TEST 1 set) load with 0 s, and v2.8 still loads v2.9 recipes saved with 0 s. A recipe with a soak > 0 is refused by v2.8 (unknown field). This follows the Ref. Block field of v2.5.
  - **Lock-in settings in recipes**: sensitivity, time constant and phase of each connected lock-in (`collect_lockin_settings`).
    - They are exported as the boxes show them; the GUI reads them from the instrument at connection. The phase is the instrument's last confirmed phase, not an edit that was not applied.
    - They go in a top-level `lockin_settings` block, outside `parameters`. v2.8's validator only checks `parameters`, so it loads such files and ignores the block (checked with v2.8's own `validate_scan_config`).
    - `validate_lockin_settings`: known lock-ins and keys, labels from the boxes' lists, a finite phase in the box's range with at most 2 decimals (the lock-in takes 0.01 deg steps).
    - `apply_lockin_settings`, last in `apply_scan_config` (after the other parameters and the Pass channel note), runs at Imp. Conf. and at the start of every queued scan. It sends the settings to each lock-in that the recipe marks active and that is connected, reads all three back (`refresh_lockin_settings`, also after a failed command, without its dialog), and raises on a difference. The phase is compared to 0.01 deg, wrapped at +-180 deg as the SR830 shows it (PHAS 200 reads back -160).
      - A failed apply makes Imp. Conf. warn (the message says that the scan parameters were applied); a queue stops with its usual line, after blocking the beam if its first scan fails.
      - A disconnected active lock-in gets a warning at Imp. Conf. ("not applied"): its boxes would be overwritten from the instrument at connection. In a queue the instrument check stops the queue instead. When another lock-in fails, the failure message names the disconnected one too.
      - An inactive lock-in is not touched.
      - The Wait boxes keep the recipe's values: the time constant is sent directly, not through the box handler that recomputes the wait.
    - The filter slope (18 dB/oct in the lab) has no box in the GUI, so it is not saved.
  - **Phase arrows** (from OPTP v5.0):
    - `phase1` / `phase2` have `UpDownArrows` with a step of 1 deg, and the OPTP tooltip line "Arrows: +/-1°; apply and read back immediately".
    - A `valueChanged` connection to `apply_lockin_parameter(..., 'Phase')`: with keyboard tracking off, a step or Enter applies; typing does not. Instrument readbacks block signals, as before.
    - Layout: the windows11 arrows sit side by side (about 42 px). With OPTP's Expanding policy the boxes asked for 124 px each, and both Lock-in boxes sit side by side. The left half grew from 832 to 933 px at the opening size, and the plots shrank from 805 to 704 px.
    - Now the phase boxes have the Ignored policy and a minimum width of 94 px.
    - Auto Zero and Realtime have fixed widths of 72 and 62 px; before they were up to 80 and 88, with a style minimum of 81. Their texts still fit, Realtime also in its checked (shifted) look.
    - The row spacing stays 6 px: with 4 px the reading box left the column of the Sensitivity box (`test_thz_lockin_leds` failed 3/19, then passed again).
    - Measured (windows11 style, real fonts):

      | | v2.8 | v2.9 |
      | --- | --- | --- |
      | Scan page size hint | 826 px | 784 px |
      | tab area / plots at 1661 px | 832 / 805 px | 819 / 818 px |
      | reading box at 1661 / 1509 px (needs about 77) | 96 / 79 | 94 / 79 |
      | phase box, its edit field (needs 51) | 64 / 60 | 94 / 52 |
      | window minimum | 1509 x 994 | 1509 x 994 |

  - **Settings box**: `configTabs` is wrapped in a QGroupBox `configGroup` titled "Settings" (layout `configGroupLayout`); widget names are unchanged. The `.ui` diff without whitespace is +144 / -15 lines (with the two tooltips of the review round); with whitespace it is larger, because the tab subtree is indented by one level.
  - Version strings: `.ui` name, window title, `application_version` 2.9. The QSettings org is unchanged.
  - `test_thz_queue.py` (shared): from v2.9 a queue waits for Run.
    - The test connects a slot after the program's own one to the Queue Conf. button; it presses Run when `queue_waiting` exists and is true, and does nothing on earlier versions.
    - Its fake lock-in now answers SR830's settings commands (by index, phase in degrees). Without them, v2.9 stopped each queue at its first scan, because the recipes exported with the fake connected carry lock-in settings (70/111).
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - New `OPTP_System/tests/test_thz_v29.py`: 54/54 on v2.9 (46 before the review rounds). On v2.8 it gives 3/22: the static part stops at the first missing widget, and every later scenario fails.
    - Nine in-memory mutants of v2.9 (one line removed each) each failed the checks of their feature. This was run on the first 41 checks, before the layout checks were added:
      - no soak call: 3 checks;
      - no lock-in apply: 4;
      - no phase arrow apply: 1;
      - Stop not deleting a waiting queue: 1;
      - the soak always written: 2;
      - no soak default for old recipes: the exports fail;
      - Run ignoring the waiting queue: 4;
      - no lock-in export: 1;
      - no readback comparison: 1.
    - Eight more mutants for the review fixes (below), on all 52 checks, each failed its check: the stale timer, Run's instrument check, the readback dialog, the readback after a failed command, the phase comparison, the phase decimals, the Run status message: 1 each; the lock-in settings applied before the Pass channel note: 3.
    - Three more for round 2, on all 54 checks: Run without validating the files again: 1; Run checking only the first file: 2; the disconnected lock-in not named in a failure: 1.
  - `test_thz_queue.py`: 111/111 on v2.8 and on v2.9 (also after each review round).
  - With the path of v2.9 (after each review round) (v2.8 gives the same): `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks, `test_thz_notify` 29/29.
  - Python compile passes; CRLF kept; no whitespace errors; the .ui parses as XML and loads in QUiLoader.
  - Screenshots of the Inst. Config. & Log tab and of the Lock-in row at 1661 and 1509 px were checked by eye.
- Found, NOT changed:
  1. The status strip shows no position for a waiting queue (its "Queue k/N" starts with the first scan). The Scan Queue box and the status bar message show the waiting queue.
  2. A recipe's lock-in settings are applied without asking. A recipe exported with a lock-in connected changes that lock-in at the next Imp. Conf. or queue start.
  3. Thorlabs Stage1, OPTP, MO and OPTP Imaging do not have these changes (not requested).
  4. The beam-safety items deferred until TEST 1 ends are still open.
  5. In a queue, the suppressed "not applied" warning for a lock-in disconnected between two scans has no test (the instrument check right after it stops the queue, as before).
- Codex review, round 1 (read-only, static; 12 findings). Fixed:
  1. A recipe's lock-in settings were applied before the Pass channel note: a failed lock-in skipped the note and the reset of the flip mount state. They are now applied last.
  2. The 1.1 s timer of a queue stopped between scans could start a new queue set up within that time, without Run. `start_next_queued_scan(first=False)` now never starts a waiting queue; only Run passes `first=True`.
  4. A lock-in readback failure at a queue's first scan showed the readback dialog before the beam was blocked. The recipe readback now has no dialog (`refresh_lockin_settings(..., warn=False)`); the queue blocks the beam, then shows one warning that names the failure.
  6. A queue waiting for Run kept the instrument check of Queue Conf. time. Run checks again.
  7. A failed lock-in command (e.g. the time constant after the sensitivity) skipped the readback, so the boxes and a later export kept the old settings. The lock-in is now read back after a failed command too.
  8. The phase was accepted within 0.011 deg (one 0.01 deg step off), and a recipe phase with more decimals was accepted. Now 2 decimals at most and a comparison within 0.005 deg, wrapped at +-180 deg.
  9. The Imp. Conf. / Exp. Conf. tooltips, the comment above `SCAN_CONFIG_FIELDS` and the README still said that recipes hold no instrument settings; the README did not say that v2.8 refuses a recipe with a soak.
  10. The status bar kept "press Run ... or Del. Queue" for up to 15 s after Run.
  12. Tests made stricter: the arrow step must read the phase back, the queued time constant check needs lock-in reads in both scans, the soak Stop goes through the Stop button and its question, and a fixture replaces the TEST 1 recipe file of the data folder.
- Codex review, round 1, NOT changed (inherited, the same in v2.8):
  3. Closing the window with X bypasses Exit; it is on the beam-safety list (item 2). A soak makes the beam pass longer before such a close takes effect.
  5. The scan plan and the travel are checked after the Pass, so a rejected plan follows the soak; with a long soak the sample is pumped that long before the rejection. Moving the plan checks before the Pass belongs to the beam-safety work.
  11. `wait_beam_soak` reads its box from the scan thread, as the other waits there do.
- Codex review, round 2 (of the round-1 fixes; read-only, static; 6 findings). Fixed:
  1. A calibration file removed while the queue waited made the first scan fail at its validation, and the queue's protective Block then used the window's AutoBlock / Pass channel (beam-safety item 1, inherited). Run now validates every queued file again, before anything is applied.
  3. At Imp. Conf., a failure of one lock-in skipped the warning about another that is not connected. The disconnected lock-ins are now found before anything is sent, and a failure message names them.
  4. Tests: Run's check uses an instrument needed by the second file only, and a removed calibration file; the Block-before-dialog check counts information dialogs too.
  5. Tests: the file-dialog patches are undone after each scenario, and `setup` reads the new fake lock-in into the boxes, so no scenario exports the previous one's settings.
  6. README still named the TEST 1 recipe file in the test description.
- Codex review, round 2, NOT changed: 2. The 1.1 s timer of a stopped queue can still start the second scan of a new queue early, if that queue was started with Run and its first scan ended within the 1.1 s (beam-safety item 6; the data file name is still unique, as file creation never overwrites).
- Codex review, round 3 (of the round-2 fixes; 3 findings). Fixed (tests and text only):
  2. The calibration check now queues a recipe with a real temporary calibration file and removes the file while the queue waits (before, it edited the queued payload).
  3. README and the test said "the beam is blocked before any dialog"; the guarantee is before the lock-in failure warning (a changed Pass channel still shows its note first, before anything is sent).
- Codex review, round 3, NOT changed: 1. A calibration file removed in the milliseconds between Run's validation and the first scan's apply still makes the queue's Block use the window's AutoBlock / Pass channel (beam-safety item 1).
- Not checked: real instruments (SR830 commands and readback, the soak with the real flip mount); opening and saving the `.ui` in Designer; a second Qt version.

### PIStage v3.0 - beam-safety fixes for unattended queues
- Date: 2026-12-27
- Main change: the seven beam-safety problems listed as "Found, NOT changed" in the reviews of the queue features (OPTP Imaging v2.6, PIStage v2.9) are fixed. They were deferred on 2026-12-25 until LNO TEST 1 had ended (it ended on 2026-12-27 at 08:51, on v2.8). v2.9 is not changed.
  1. A queue whose first scan cannot start blocks the beam with the AutoBlock and Pass channel of its files, not of the window.
  2. The window's X goes through Exit: the Exit question, then the queue stops, the scan stops and blocks the beam, the instruments close.
  3. A rejected scan plan is reported after the end Block, so its ScanLog block and mail say when that Block failed.
  4. Stop (or Exit) confirmed while the flip mount opens ends the scan before the data file and any stage move.
  5. A queue that stops before any scan of the session writes its stop line to the day's ScanLog file.
  6. The timer between two queued scans can no longer start the next scan of a later queue early.
  7. The scan plan and the travel are checked before the Pass (and before the soak), so a rejected plan no longer lets the beam through or soaks the sample. A beam left passing after the alignment still passes until the end Block, as before.
- Details:
  - **1. A queue that never ran.** Before: `block_if_queue_never_ran` used the window's AutoBlock box and Pass channel box. A first file that fails to apply before it sets anything (e.g. its calibration file removed between Run's validation and the apply: Codex v2.9 round 3) leaves the window's settings. With the window on CH1 and the files on CH2, the "Block" moved the mount to the files' Pass position (position 2), and the stop line said "the beam was blocked". With AutoBlock off in the window, nothing was blocked.
    - Now: the first queued file's `AutoBlock` and `fmPassCh` decide (all queued files share them; checked at Queue Conf.). Files with AutoBlock off: no move, as before for a window with AutoBlock off.
    - If the files' Pass channel differs from the window's, the window takes it first (`fmPassCh.setCurrentText`, with its signals blocked, so the mount is not read before the Block), so the Block/Pass button, the status bar and later AutoBlock moves use the channel of this Block. The stop line, its mail and the warning add "the Pass channel was set to CH2, as in the queued files" and "the beam was blocked" (the warning did not have the beam note before).
  - **2. X goes through Exit.** Before: X closed the window; the program quit with the scan thread running and the instruments open (`aboutToQuit` only stops the Realtime readers and the Live Process mirror), and a queue ended without its stop line.
    - Now: an event filter `ExitOnClose` on the main window ignores the close and calls `exitApp` right after (`QTimer.singleShot(0)`), which asks "Exit the program and close all instruments?" as the Exit button does.
    - `_exit_state`: '' / 'asking' (X pressed; several clicks give one question; No sets it back) / 'stopping' (Exit confirmed, waiting for the workers; an X is ignored; back to '' when the exit is cancelled at the 30 s question) / 'quitting' (set right before `app.quit()`).
    - Qt 6.11's `quit()` sends a close event to the windows on screen (measured: none to a window shown off screen); 'quitting' lets that close through.
  - **3. Plan error after the end Block.** The repetition, polarization and travel errors of `_execute_scan_logic` set `thread.plan_error` and return. `ScanThread.run` emits `error_occurred` after `auto_block_after_scan`, then `scan_finished` as before. A failed end Block is now in the ScanLog before "Scan error", and the result reads "Scan error - beam NOT blocked: ...". Before, the error was emitted first, and with a slow mount the mail went without the failed Block.
  - **4. Stop after the Pass.** A `_check_scan_stop` right after the Pass and the soak (also after a Ref. Block move). Before, the next check came after the data file was created and the stages had moved to the first point.
    - The stop request has to reach the worker before this check: a Stop confirmed after it ends the scan at the next point, as before. Stop (`stopscan`) and Exit (`exitApp`) now set the scan's stop flag right after their question, before the queue's ScanLog line and Exit's first Live Process line: a slow write, or Exit disabling the whole window, could otherwise let the worker pass this check. A cancelled Exit leaves the stop request in place, as its wait question already says.
  - **5. ScanLog without a scan.** `_scan_log_path` was set only by `start_scan_log`. Now `stop_scan_queue` sets it when no scan block is open, to today's `ScanLog_<date>.txt` in the current data folder, as `start_scan_log` names it. The current folder is the one set at start-up or chosen with "..."; a queue that never ran does not move the date folder (as the Live Process file).
  - **6. One queue timer.** `_queue_timer` (single-shot `QTimer`) replaces `QTimer.singleShot(1100, ...)` in `on_scan_thread_finished` and the 200 ms retry of `start_next_queued_scan` while a dialog is open (`_queue_timer_first` carries `first`). Each start replaces a pending one, so the timer of a queue stopped between scans cannot start the second scan of a queue that was started with Run meanwhile (v2.9 round 2, NOT changed item 2). `delete_scan_queue` stops it: Run's retry (first=True) does not survive the deletion of its queue. `start_scan_queue` stops it too, before it validates the waiting files again, so a start still pending from an earlier Run cannot bypass that validation.
  - **7. Plan before the Pass.** In the temperature loop of `_execute_scan_logic`, the block that reads the scan parameters, checks the repetitions, generates the position sequences, builds the polarization plan and checks the travel moved from after the data file to before the AutoBlock Pass. It stays after the temperature change and settle, where an `iPos1` update from peak tracking has arrived. The data file and its parameter datasets (`iPos1` ... `rep_array`) are written after the Pass as before, so the files have the same datasets. A rejected plan leaves no data file now (before: a file with the parameters and no lock-in data).
    - Measured on fake instruments: Run to Pass 8 ms for 400 points x 3 with 4 Rot2 angles, 4 ms with 72 angles, on v2.9 and on v3.0 alike. A rotary sweep with thousands of targets beyond a full turn takes longer, because the Kinesis driver prints every wrapped target during the travel check (`resolve_target`; up to 10,000 steps per rotary).
  - Version strings: `.ui` name, window title, `application_version` 3.0. The QSettings org is unchanged; the `.ui` differs from v2.9 only in the title.
  - Shared tests changed for the new behaviour, with the same results on earlier versions:
    - `test_thz_queue.py`: the scan error in scan 2 leaves one data file on v3.0 (two before), when the program has `plan_error`.
    - `test_thz_v19_point_io.py`: the rejected-plan check waits for the slow end Block, not for the error, which v3.0 reports after it.
    - `test_thz_notify.py`: before it replaces its window, it sets `_exit_state = 'quitting'`, so v3.0 does not ask the Exit question (before this, the replacement asked it with a real dialog, which waited on screen for an answer; ignored by older versions).
- Verification (opto_test; native Qt platform with the window off screen; no hardware; temporary settings and data; no mail sent):
  - New `OPTP_System/tests/test_thz_v30.py`: 20/20 on v3.0. On v2.9 it gives 3/20: only the static checks pass; every beam-safety check fails, among them the queue that never ran moving the mount to the files' Pass position (2), the rejected plan after the Pass, a 2 s soak and a data file, Stop during the Pass followed by a data file and 4 stage moves, and the new queue's second scan 0.69 s after its first one ended.
  - 18 in-memory mutants of v3.0, one fix reverted each, each fail their checks: the window keeping its Pass channel, the window's AutoBlock deciding, no close filter, the filter asking in every state, no 'asking' state, No keeping 'asking', no 'stopping' state, no 'quitting' state, the plan error emitted before the Block, no Stop check after the Pass, the ScanLog path set only once, no ScanLog path without a scan, a new timer per scan as in v2.9, Del. Queue keeping a pending start, Stop and Exit logging before the stop flag (2), a mount read before the protective Block, Run keeping a pending start (1 to 4 checks each).
  - An explicit timer stop in `stop_scan_queue` was tried twice and removed: its mutant passed every check, because the restart of the one timer already replaces a pending start, and a waiting queue goes through `delete_scan_queue`.
  - With the path of v3.0: `test_thz_v29` 54/54, `test_thz_queue` 111/111, `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks, `test_thz_notify` 28/29.
  - The three changed shared tests on v2.9: `test_thz_queue` 111/111, `test_thz_v19_point_io` 44/44, `test_thz_notify` 28/29.
  - `test_thz_notify` failed only its clipboard check, on v3.0 and on v2.9 alike: the workstation was locked during the run, and Windows refuses clipboard access to every program then (as noted for OPTP Imaging v2.5). It gave 29/29 on v3.0 in the first run, with the session unlocked.
  - Python compile passes; CRLF kept; no whitespace errors; the .ui parses as XML and loads in QUiLoader.
- Codex review, round 1 (read-only, static; 10 findings). Fixed:
  1. After the protective Block with the files' Pass channel, the window kept its own channel, so the Block/Pass button and a later manual move used the other mapping. The window now takes the files' channel, and the warning says so.
  6. Run's retry while a dialog is open (first=True) survived the deletion of its queue and could start a replacement queue without Run (inherited from v2.9's `singleShot`). `delete_scan_queue` stops the timer.
  7. A second queue failing before its first scan wrote to the ScanLog path of the first (another folder, or the day before). The path is now set for each stop line outside a scan block.
  8. Two X clicks before the deferred question gave two questions ('asking' state).
  9. The exit test replaced `quit()`; it now runs a real event loop with the real `app.quit()` (aboutToQuit, loop end) and checks the close of the quit separately.
  10. The timer test measured from the last reading; it now measures from the end of the scan thread and checks that the new queue's first scan ended while the old timer was due.
- Codex review, round 1, NOT changed:
  2. The plan is now built before Record's or Ref. Block's Block, so with the beam passing from the alignment it passes a little longer: 4-8 ms measured from Run to the Pass (above), or seconds for a rotary sweep with thousands of wrapped targets (round 2). Only Record or Ref. Block scans with the beam left passing after the alignment are affected; a normal scan passed the beam before its plan until v2.9.
  3. Exit can wait without end when the Mercury iTC realtime updater was just started (its stop flag is reset in `run()`) or sleeps a long interval (inherited, the same in v2.9; not one of the seven items).
  4. A close during the nested wait of a stage connection lets the connection go on after Exit closed the instruments (inherited).
  5. An exception while a data file's datasets are created leaves the file open until the next scan (inherited).
- Codex review, round 2 (of the round-1 fixes; read-only, static; 9 findings). Fixed:
  1. Stop and Exit wrote the queue's ScanLog line (Exit also disabled the window) before they set the scan's stop flag, so with a slow write the worker could pass the new check after the Pass (inherited order). The flag is set first.
  4. Setting the files' Pass channel read the mount (the box's signal) before the protective Block. The box's signals are blocked for it.
  5. A start pending from Run's retry survived a second Run whose validation failed, and could start the queue after the warning that it still waits (inherited). `start_scan_queue` stops the timer first.
  7. The timer test needed 1.05 s; Qt may fire a coarse timer 5 % early, so it needs 1.0 s (v2.9 gives 0.66 s).
  9. README and dev log: a rejected plan no longer passes the beam or soaks, but a beam left passing still passes; 1D_THz cannot be chosen; the v2.9 result of the test.
- Codex review, round 2, NOT changed:
  2. A rotary sweep with thousands of targets beyond a full turn delays the protective Block of Record or Ref. Block by the driver's wrap messages (see round 1, item 2).
  3. A start angle outside the travel with Manu. Cali. (coupled targets inside it) makes the positioning move before the first point fail; that failure is ignored and the first point moves to its checked target, as before (inherited; not a beam problem).
  6. An X followed by the Exit button before the deferred question has run (0 ms) gives two questions; not reachable by hand.
  8. `test_thz_v19_point_io.py` lets the program list the mail accounts at start-up; the test runs use an empty `SYS_COM_MAIL_DIR` (inherited).
- Codex review, round 3 (of the round-2 fixes; read-only, static; 5 findings). Fixed:
  1. Exit printed its first Live Process line (written and flushed to the file) before it set the stop flag. The print comes after.
  2. In the test, the simulated Exit left v2.9's window disabled (no `_exit_state`), so the later v2.9 scenarios failed for that reason. The window is enabled again after it; the v2.9 result above is from after this fix.
  3. README and dev log: Stop or Exit has to be confirmed while the mount opens (before the check after the Pass).
  4. The cancelled-Exit check could pass when the fake scan ended by itself; it now checks the stop flag at the wait and "Scan stopped by user".
- Codex review, round 3, NOT changed: 5. After Run's retry (a dialog open at Run) and a failed second Run, the queue title still says "started" while the queue waits (inherited; not reachable by hand, display only).
- Found, NOT changed:
  - Thorlabs Stage1, OPTP, MO and OPTP Imaging still have these problems; the port follows the review.
  - A temperature scan still ramps to its first point before the plan is checked (beam blocked by AutoBlock during the change). The plan stays inside the temperature loop, where it reads the boxes: the code of 1D_THz peak tracking updates `iPos1` between points. 1D_THz itself cannot be chosen in the mode box or in a recipe, as in v2.9.
  - `wait_beam_soak` reads its box from the scan thread (v2.9 round 1, item 11).
- Not checked: real instruments (the flip mount moving during a Stop, a failed real Block); the window's X with the real Windows title bar (the test sends the same `QCloseEvent` with `QWidget.close()`); opening and saving the `.ui` in Designer; a second Qt version.

### PIStage v2.8, v2.9, v3.0 - Rotary3 default serial (in place)
- Date: 2026-12-27
- Main change: the default Kinesis serial of Rotary3 (`Rot3_res`, Inst. Config. tab) is now 27005004, the KDC101 that drives the 1300 nm quarter-wave plate for the LNO TEST 2 (was 27255894).
- Details:
  - One `<string>` in each `.ui`; nothing else changed. The serial saved in QSettings (`InstrumentConnections/Rot3_res`) still wins over the `.ui` default; on the lab PC it already was 27005004, so the programs behave as before there.
  - Found, NOT changed (Kinesis setting, not program code): Kinesis assigns the stage type MTS50-Z8 (a 50 mm linear stage, travel 0 .. 50) to controller 27005004 (`C:\ProgramData\Thorlabs\MotionControl\ThorlabsDeviceConfiguration.xml`), while Rotary2 (27005114) has PRM1-Z8. `RotaryStage` loads this stage type, so with a PRM1Z8 mount on that controller a target in degrees is scaled as millimetres and targets above 50 are refused by the travel check. The stage type is chosen in the Kinesis software. The user switched it to PRM1/M-Z8 and homed the axis (2026-12-27); v2.8 then reported travel 0 .. 360 for Rotary3, and moves to 45 and 135 turned the plate by 45 and 90 deg (checked by eye).
- Verification: the three `.ui` files parse as XML, CRLF kept, `git diff` shows one changed line per file.
- Not checked: opening the `.ui` in Designer; starting the programs with an empty QSettings.

### PIStage v3.0, ThorlabsStage v1.6 - the Live Process file is no longer held open (in place)
- Date: 2026-12-27
- Main change: `LiveProcess_YYYY-MM-DD.txt` is opened and closed at each write, as the ScanLog file. Before, it stayed open from the first write until the program quit, so after LNO TEST 2 the user could not move or zip it while v3.0 was open.
- Details:
  - `write_console_file` appends with `with open(path, 'a')`. `close_console_file` and `_console_file` are removed; `stop_console_mirror` no longer closes a file.
  - A session header is written when the data folder or the day changes (as before), and also when the file is new or empty, so after the file was moved away the next write starts a new file there with a header.
  - A failed write (also while another program holds the file, for example a zip tool that refuses other writers) drops that text and gives one warning per file until a write succeeds; the next write tries again. Before, after a failed write the file was not tried again until the folder or the day changed.
  - Cost: 0.38 ms per write, against 0.01 ms with the file kept open (4000 writes on the lab PC). The file of 27 December has 31852 lines from about 6 h of TEST 2, so about 1 ms per second.
- Verification (opto_test; no hardware; temporary settings and data; no mail sent):
  - New `OPTP_System/tests/test_live_process_release.py`: all 3 checks pass on v3.0: the file opens for reading with only readers shared (as 7-Zip opens files without its -ssw switch) and can be moved while the program runs; the next print starts a new file with a session header; a print while another handle holds the file gives one warning, and the next print goes in. On v2.9 it fails at the first check with Windows error 32 (sharing violation), the problem the user found.
  - `test_v43_live_process_file` reads `_console_file` with `getattr` in its quit check, as the attribute is gone; all checks pass on v3.0 and on v2.9.
  - With the path of v3.0: `test_thz_v29` 54/54, `test_thz_queue` 111/111 and `test_thz_main_live_process` 18/18 on the native Qt platform (window off screen); `test_thz_v30` 20/20, `test_thz_v19_point_io` 44/44 and `test_thz_notify` 29/29 with `QT_QPA_PLATFORM=offscreen`. With offscreen, the first three failed only layout and text-fit checks (other fonts), and passed on the native platform.
  - Python compile passes; CRLF kept.
  - ThorlabsStage v1.6 (the user asked for the other systems too; the function was byte-identical and is again): `test_live_process_release` all 3 checks (v1.5 fails at the first, Windows error 32), `test_v43_live_process_file` all checks, `test_thz_thorlabs_queue` 115/115 on the native platform; `test_thz_notify` 29/29 with offscreen and 28/29 on the native platform, only its clipboard check failed, as on OPTP v5.0, MO v3.6 and OPTP Imaging v2.6 in the same run (Windows refused clipboard access).
  - OPTP v5.0, MO v3.6 and OPTP Imaging v2.6 got the same change (their dev logs).
- Found, NOT changed: all earlier versions since OPTP v4.3, THz Emission v1.8, MO v2.9 and OPTP Imaging v2.0 still hold the file open.
- Not checked: Explorer's "Compressed (zipped) folder" and 7-Zip themselves (the test opens the file the way 7-Zip does); the v3.0 that was open on the lab PC during this change keeps the old code until it is restarted; real instruments.

### ThorlabsStage v1.7 - the queue waits for Run, Del. Queue, soak after pass, lock-in settings in recipes, phase arrows, Settings box, beam-safety fixes (from PIStage v2.9 / v3.0)
- Date: 2026-12-27
- Main change: created from v1.6 (Stage1 on the Thorlabs Kinesis stage, otherwise at the level of PIStage v2.8). It adds the six user requests of PIStage v2.9 and the seven beam-safety fixes of PIStage v3.0, with their review fixes. v1.6 is not changed.
  - From PIStage v2.9: Queue Conf. waits for Run; Del. Queue; Soak after pass (s) on Inst. Config. > PM config; the PM config / Notify tabs in a "Settings" group box; the lock-in settings (sensitivity, time constant, phase) in recipes; the Phase boxes with 1 deg arrows that apply and read back at once.
  - From PIStage v3.0: when the first scan of a queue started with Run cannot start (its file cannot be applied, or an instrument is not ready), the beam is blocked with the queued files' AutoBlock and Pass channel (with AutoBlock on in the files); the window's X goes through Exit; a rejected plan is reported after the end Block; Stop confirmed while the mount opens ends the scan before the data file and any stage move; the stop line of a queue that never ran goes to the day's ScanLog; one queue timer; the scan plan and the travel are checked before the Pass and the soak.
  - Behaviour, ScanLog lines, recipe fields and widgets are those of PIStage v3.0. The details and their review rounds are in the entries "PIStage v2.9 - ..." and "PIStage v3.0 - ..." above.
- Details:
  - Made by a 3-way merge (`git merge-file`) of the `.py` and the `.ui`: ThorlabsStage v1.6, with PIStage v2.8 as the base and PIStage v3.0 as the other side.
    - Three conflicts in the `.py` (the `.ui` name, the export with `application_version`, the import of old recipes) and one in the `.ui` (the title) were resolved with this system's values.
  - Not ported, as intended:
    - The Live Process file change of PIStage v3.0. v1.6 has it already (in place, byte-identical), so the merge took it from both sides without a change.
    - The Rotary3 default serial of the PIStage `.ui` files (27005004). This `.ui` keeps 27255894.
    - The other ThorlabsStage values stay too: the Stage1 box ranges (iPos1 0-220 mm, default 110 mm), serials 73854033 (Stage1) and 27004364 (Rotary1), the QSettings org `THz_emission_system_ThorlabsStage`.
  - Adapted:
    - The recipe's `application_version` is 'ThorlabsStage 1.7'. Format and schema are unchanged, so recipes stay exchangeable with PIStage v2.9 / v3.0 as far as the box ranges allow, as before.
    - The version tags in the comments of the ported code read v1.7 instead of v2.9 / v3.0 (34 places).
    - Three comments name this system's versions:
      - a recipe saved with soak 0 s leaves the field out, so v1.6 still loads it;
      - a recipe without the field was "saved before v1.7 (PIStage v2.9) or with 0 s";
      - a recipe without the lock-in block was "saved before v1.7, or without known lock-in settings" (no lock-in connected, or all its readbacks failed).
  - Nothing else differs from the reference. The added and removed lines of v1.6 -> v1.7 (`.py` +331 / -97) were compared with those of PIStage v2.8 -> v3.0 without the Live Process change, after normalising the version strings and tags: equal except these three comments. The `.ui` (+710 / -581, most of it the Settings box re-indenting the tab subtree) equals the reference except the title.
  - Nothing in the ported code depends on the Stage1 driver:
    - the plan block that moved before the Pass reads the travel through `travel_limits()`, which the Kinesis driver has too;
    - the Stage1 moves of the points (`move_to()`, then `position()`) are unchanged.
  - Layout (windows11 style, native platform, real fonts, window off screen). v1.6 measures as PIStage v2.8, v1.7 as PIStage v3.0. The left half of the Scan tab is not wider at any size:

    | | v1.6 | v1.7 |
    | --- | --- | --- |
    | Scan page size hint | 826 px | 784 px |
    | tab area / plots at 1661 x 994 (opening) | 832 / 805 px | 819 / 818 px |
    | tab area / plots at 1509 x 994 (minimum) | 790 / 695 px | 790 / 695 px |
    | tab area / plots at 1920 x 1032 | 948 / 948 px | 948 / 948 px |
    | phase box / its edit field at 1661 px (needs 51) | 64 / 60 px | 94 / 52 px |
    | window minimum | 1509 x 994 | 1509 x 994 |

  - Version strings: `.ui` name, window title, `application_version` 'ThorlabsStage 1.7'. The QSettings org is unchanged.
  - `test_thz_thorlabs_queue.py` (shared) was not changed. On v1.7 it fails, because a queue now waits for Run. It needs the three changes `test_thz_queue.py` got for PIStage v2.9 / v3.0:
    - press Run after Queue Conf. when the program has `queue_waiting`;
    - the fake lock-in answers the SR830 settings commands;
    - the scan-error scenario expects one data file when the program has `plan_error`.
- Verification (opto_test; native Qt platform with the window off screen, except where a test sets the offscreen platform itself; no hardware; temporary settings and data; empty `SYS_COM_MAIL_DIR`; no mail sent):
  - New `OPTP_System/tests/test_thz_thorlabs_v17.py`: 74/74 on v1.7. On v1.6 it gives 6/36: only the static checks of both parts pass (title, recipe version, `self.ui` names); every scenario fails, and both runs count as incomplete.
    - It runs `test_thz_v29.py` (54 checks) and `test_thz_v30.py` (20 checks), unchanged on disk, each in its own process. This system's adaptations are text replacements in memory, each required to match once:
      - a Kinesis Stage1 fake (`move_to()` returns nothing);
      - the recipe version 'ThorlabsStage 1.7';
      - ThorlabsStage v1.6 as the previous version whose validator must load a v1.7 recipe and refuse one with a soak;
      - the left half not wider than in v1.6 (826 px, as PIStage v2.8).
    - Each run must end with its RESULT line for the GUI file under test, agree with the counted PASS / FAIL lines, report at least the checks of a complete run (54, 20) and exit with an error exactly when a check failed.
    - Unadapted on v1.7: `test_thz_v29` 52/54 (the recipe version, and PIStage v2.8's validator, which refuses the Thorlabs iPos1 of 110 mm); `test_thz_v30` 19/20 (the recipe version).
  - 11 in-memory mutants of v1.7 (one ported line reverted each, nothing written) each fail their checks:
    - Run ignoring a waiting queue: 16 checks;
    - no soak call: 3;
    - no lock-in apply at Imp. Conf.: 9;
    - the phase arrow not applying: 1;
    - no lock-in export: 1;
    - no Stop check after the Pass: 5;
    - no X close filter: 4;
    - the window's AutoBlock deciding the protective Block: 1;
    - a new timer per scan, as in v1.6: 1;
    - the plan error emitted before the end Block: 1;
    - no ScanLog path without a scan: 6.
  - With the path of v1.7: `test_thz_queue` 111/111, `test_thz_v19_point_io` 44/44, `test_thz_main_live_process` 18/18, `test_thz_lockin_leds` 19/19, `test_thz_v13_layout` 25/25, `test_rotary_coupling thz` 20/20, `test_realtime_reader thz` 27/27, `test_v43_live_process_file` all checks, `test_live_process_release` all checks, `test_thz_thorlabs_stage1` 18/18, `test_thz_notify` 28/29. `test_thz_v19_point_io`, `test_rotary_coupling`, `test_realtime_reader` and `test_thz_thorlabs_stage1` set the offscreen platform themselves (logic only).
  - `test_thz_notify` failed only its clipboard check, on v1.7 and on v1.6 alike: the workstation was locked during the run, and Windows refuses clipboard access to every program then.
  - `test_thz_thorlabs_queue.py` on v1.7: its first queue scenario fails 12 checks (the queue waits for Run), and the later scenarios wait for their timeouts, so the run was stopped. With the three changes above applied in memory: 115/115 on v1.7 and on v1.6.
  - Python compile passes; CRLF kept; the .ui parses as XML and loads in QUiLoader; every `self.ui` name exists. `git diff --check` warns only about three moved lines that keep their old trailing spaces, as in PIStage v3.0.
  - Screenshots of the Scan tab and of the Inst. Config. & Log tab at the opening size were checked by eye.
  - The regression tests above ran before the comment-only edits of the review rounds; the new test ran again after the last one (74/74).
- Codex review, round 1 (read-only, static; 7 findings, and nothing found in the reference changes, the Kinesis moves, the settings org, the recipe version, the phase arrows, the queue timer, the exit filter, the plan error, the Live Process code and the `.ui`). Fixed (test only):
  5. The test counted a run as passed when it printed a RESULT line, whatever its exit code. Now the RESULT line must agree with the counted lines and the exit code.
  6. The recipe "as the previous version saves it" was still marked 2.8; it is marked 'ThorlabsStage 1.6' now, with its label. The label of the recipe version check names 'ThorlabsStage 1.7' too.
- Codex review, round 1, NOT changed (for the user):
  1. A Kinesis stage whose travel limits cannot be read (`travel_limits()` returns None, None) is left out of the travel check. A plan beyond its travel is then refused by each move, and those points are NaN, as in v1.6. A soak lengthens the time the beam passes before the first point. The skip is older than this port (the same code checks the Kinesis Stage2 of PIStage); refusing a plan whose travel is unknown would change this system's scan policy.
  2. Close Instr. processes events between the instruments it closes. A Run clicked in that time can start a scan, now also a waiting queue (inherited; the same in v1.6 and PIStage v3.0).
  3. Run validates the recipes as they were read at Queue Conf. A queued file edited or deleted while the queue waits is not read again; a removed calibration file is found. This is PIStage v2.9's design: the queue holds the files as the order window listed them.
  4. Two active lock-ins at the same SR830 address: the second's settings overwrite the first's, and each passes its own readback (inherited; PIStage the same).
  7. A soak stopped within a 5 s step reports the time left at the start of that step, in the ScanLog line and so in the scan mail. The wait itself is right (PIStage v2.9 / v3.0 the same).
- Codex review, round 2 (of the round-1 fixes and of this entry; read-only, static; 7 findings). Fixed:
  1. The test took the last RESULT line anywhere in a run's output. Now it must be the run's last line and name the GUI file under test.
  2. This entry said that a queue that never ran blocks the beam. The Block comes only when the first scan of a queue started with Run cannot start; a waiting queue deleted by Del. Queue, Stop or Exit moves nothing, as in PIStage v3.0.
  3. A run that reported 0/0, or one without whole scenarios, passed the test. Now each run must report at least the checks of a complete run.
  4. A recipe without the lock-in block also comes from an export without known lock-in settings. The comment in `apply_lockin_settings` and this entry say so.
  5. The Stage1 boxes have different ranges; this entry names iPos1's.
  6. Four of the tests listed set the offscreen platform themselves; this entry says so.
  7. The soak's time left goes to the ScanLog and the scan mail too, not only to the display; this entry says so.
- Codex review, round 3 (of the round-2 fixes; read-only, static; 5 findings). Fixed (text only):
  3. The lock-in block is also left out when a connected lock-in's readbacks all failed: the comment and this entry say "without known lock-in settings".
  4. The protective Block needs the first scan of a queue started with Run to fail at its start (its file cannot be applied, or an instrument is not ready); a Run whose validation fails leaves the queue waiting and moves nothing. This entry says so.
  5. The v1.6 result of the new test is 6/36 with the stricter count.
- Codex review, round 3, NOT changed (test only): 1. Upstream tests whose scenarios were swapped for duplicates with the same number of checks would still pass the count; the PIStage tests are pinned to their versions. 2. An exception in a Qt callback printed before an otherwise complete RESULT does not fail the test, as when the PIStage tests run directly.
- Found, NOT changed: the "Found, NOT changed" items of PIStage v3.0 apply here unchanged (a temperature scan ramps before the plan check; `wait_beam_soak` reads its box from the scan thread; the inherited items of its review rounds).
- Not checked: real instruments (SR830 commands and readback, the soak with the real flip mount, a failed real Block, the Kinesis Stage1 travel read before the Pass); the window's X with the real Windows title bar; opening and saving the `.ui` in Designer; a second Qt version.
