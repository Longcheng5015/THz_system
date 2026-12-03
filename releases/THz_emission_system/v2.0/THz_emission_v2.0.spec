# Build from this repository with PyInstaller on 64-bit Windows.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

root = Path(SPECPATH).parents[2]
system = root / "THz_emission_system"
stem = "THz_emission_system_PIStage_v2.0"
resources = [(str(system / name), ".") for name in
             (stem + ".ui", "mo_icon.png", "camera.svg")]

analysis = Analysis(
    [str(system / (stem + ".py"))],
    pathex=[str(system), str(root / "inst_libs"), str(root / "func_cores")],
    datas=resources + collect_data_files("pipython") + copy_metadata("PyVISA"),
    hiddenimports=["PySide6.QtSvg", "pyvisa.ctwrapper"],
)
archive = PYZ(analysis.pure)
exe = EXE(
    archive, analysis.scripts, analysis.binaries, analysis.datas, [],
    name="THz_emission_system_v2.0_win-x64",
    icon=str(system / "mo_icon.ico"), console=False, upx=False,
)
