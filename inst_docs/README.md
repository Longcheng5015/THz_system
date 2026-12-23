# Instrument notes

Notes on the lab instruments, one file per instrument: facts from the manuals, front panels and connectors, how
the instrument links to a PC, and what is still open before a module is written. The drivers themselves are in
[inst_libs/](../inst_libs/); vendor manuals (PDF) stay in the local `manuals/` folder, which git ignores.

| Instrument | Role | Link to a PC | Driver |
|---|---|---|---|
| [Gentec-EO TUNER](gentec_TUNER.md), S/N 253457 | laser power meter, head calibrated at 1064 nm | analog output only (0 to 1 V) | none |
| [New Focus Picomotor 8752 / 8753 / 8754](newfocus_Picomotor.md) | piezo Picomotor actuators, open loop | 8752: Telnet to 192.168.51.20, port 23, via the PC's "Ethernet 3" (also RS-232, COM A) | [NewFocus_stage.py](../inst_libs/NewFocus_stage.py) |

A new instrument: add its file here and a row to this table. When a driver is written, link it in the Driver
column and record the work in the dev log of the system that uses it.

## Adding facts from a manual

- Keep the manual (PDF) in the local `manuals/` folder; git ignores it, so vendor manuals are not committed.
- Add to the instrument's file what a module or a safe setup needs: the link to a PC and its settings (port, IP
  address, baud rate, terminator), the commands that will be used, ranges and limits, timing (settling, response),
  safety limits and known pitfalls - not the whole manual.
- Give the source with each addition: the manual's title, revision and page.
- Keep apart what comes from a manual, from the user's notes, and what was checked on the hardware (with the date).
- Photos of an instrument go to `images/`, named `<maker>_<model>_<view>`, without location data.
