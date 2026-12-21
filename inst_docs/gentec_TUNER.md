# Gentec-EO TUNER laser power meter

Recorded 2026-12-21 from the user's notes and the analog-output section of the TUNER manual. No driver yet.

## The meter

- Gentec-EO TUNER, serial number 253457.
- Head: on the DB-15 connector; the head in use is calibrated at 1064 nm (head model not recorded here).
- Power: 9 VDC input (runs the meter and charges its internal battery), or 4 AA batteries.

## No digital interface

- No USB, RS-232 or Ethernet: a PC can neither read the display nor set the range or zero the meter.
- Full PC control needs another Gentec-EO meter with a PC interface: P-LINK or U-LINK (USB or RS-232 versions), or
  MAESTRO; these work with Gentec-EO's PC software or serial commands.

## Analog output - the only way to a PC

| Item | Value |
|---|---|
| Connector | female 1/8" (3.5 mm) jack |
| Maximum output voltage | 1 V |
| Output impedance | 2.5 kOhm |
| Scaling | 1 V = full scale of the range selected on the meter |

Manual: "The 1 V value corresponds to the full scale reading of the selected range. That provides the best
signal-to-noise ratio."

    Power = (V_output / 1 V) x (full scale of the selected range)

The manual's examples:

- 0.25 V on the 10 W range = 2.5 W
- 0.10 V on the 300 mW range = 30 mW

The output only gives the reading: the range and the zero are set by hand on the meter, and the PC cannot read
which range is selected.

## Reading it with a PC (open)

- A 3.5 mm cable to a DAQ / ADC card or an oscilloscope, read by the program, converted with the equation above.
- Which acquisition card: open (the user is looking for one in the lab).
- Consequences of the specifications above, to be checked on the hardware:
  - The program must be told the selected range, and it must match the meter's setting; a wrong range scales every
    reading wrongly. Keep the range with each recorded value.
  - The 2.5 kOhm output impedance and the input impedance R_in of the card form a divider:
    V_read = V_output x R_in / (R_in + 2.5 kOhm). With 1 MOhm the reading is 0.25 % low, with 10 MOhm 0.025 %;
    a 50 Ohm input (an oscilloscope set to 50 Ohm) would read only about 2 % of the voltage.
  - The signal is 0 to 1 V: the smallest input range of the card that covers 1 V gives the best resolution.
  - Zero: set on the meter; an offset of the card itself would need its own zero (a reading with the beam
    blocked).

The power meter the GUIs use so far is the Thorlabs PM100D ([inst_libs/thorlabs_PM100D.py](../inst_libs/thorlabs_PM100D.py), SCPI over
pyvisa): pump power display, Zero and Record with AutoBlock in OPTP, MO, OPTP Imaging and THz Emission.
