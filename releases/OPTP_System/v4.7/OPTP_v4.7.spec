# Build from this repository with PyInstaller on 64-bit Windows.
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH).parents[2]
system = root / "OPTP_System"
stem = "OPTP_system_iTC_v4.7"
resources = [(str(system / name), ".") for name in
             ("OPTP_iTC_main_v4.7.ui", "mo_icon.png", "camera.svg")]

analysis = Analysis(
    [str(system / (stem + ".py"))],
    pathex=[str(system), str(root / "inst_libs"), str(root / "func_cores")],
    datas=resources + copy_metadata("PyVISA"),
    hiddenimports=["PySide6.QtSvg", "pyvisa.ctwrapper"],
)
archive = PYZ(analysis.pure)
exe = EXE(
    archive, analysis.scripts, analysis.binaries, analysis.datas, [],
    name="OPTP_system_v4.7_win-x64",
    icon=str(system / "mo_icon.ico"), console=False, upx=False,
)
