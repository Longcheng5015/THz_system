# 测试系统发布程序

按 `系统名/版本/平台` 保存可运行的成品。每个版本的构建配置保存在版本目录，平台目录内提供程序和 SHA-256 校验值。

| 系统 | 版本 | 平台 | 程序 |
| --- | --- | --- | --- |
| THz Emission | v2.0 | Windows x64 | [THz_emission_system_v2.0_win-x64.exe](THz_emission_system/v2.0/windows-x64/THz_emission_system_v2.0_win-x64.exe) |
| OPTP | v4.7 | Windows x64 | [OPTP_system_v4.7_win-x64.exe](OPTP_System/v4.7/windows-x64/OPTP_system_v4.7_win-x64.exe) |

## 运行 THz Emission v2.0

把 EXE 复制到有写入权限的本地文件夹后双击启动。程序自带 Python、Qt、界面和扫描模块。默认数据及日志保存在 EXE 同级的 `THz_emission_Data/<月份>/<月份_日期>/`，也可以在界面中选择数据目录。

主机需要 64 位 Thorlabs Kinesis，安装位置为 `C:\Program Files\Thorlabs\Kinesis`。程序启动时就加载其 .NET 程序集。使用 PI E-861 的 USB 连接时还需要 PI GCS 驱动；使用 VISA 仪器时需要相应的 64 位 VISA 运行库和接口驱动。

这个 EXE 被 `.gitignore`（`releases/**/*.exe`）排除，不随 Git 同步；其他电脑上请直接复制 EXE，或按下面的方法重新构建，并用同目录的 `SHA256SUMS.txt` 核对。

## 运行 OPTP v4.7

把 EXE 复制到有写入权限的本地文件夹后双击启动。程序自带 Python、Qt、界面和扫描模块，不需要另装 Python。默认数据及 Live Process 日志保存在 EXE 同级的 `OPTP_Data/<月份>/<月份_日期>/`，也可以在界面中选择数据目录。仪器连接设置（地址、序列号）与从源码运行的 OPTP 共用（Windows 注册表中的 `OPTP_System`），按 Conn. Instr. 时保存。

主机需要 64 位 Thorlabs Kinesis，安装位置为 `C:\Program Files\Thorlabs\Kinesis`。程序启动时就加载其 .NET 程序集。使用 VISA 仪器（SR830、PM100D，以及用 VISA 地址连接的 Mercury iTC）时需要相应的 64 位 VISA 运行库和接口驱动。

这个 EXE 被 `.gitignore`（`releases/**/*.exe`）排除，不随 Git 同步；其他电脑上请直接复制 EXE，或按下面的方法重新构建，并用同目录的 `SHA256SUMS.txt` 核对。

## 重新构建

在仓库根目录使用独立的 64 位 Python 3.13 环境。以下 PowerShell 命令将新构建输出到临时目录，便于验证后再归档。

```powershell
$versionDir = 'releases/THz_emission_system/v2.0'
$output = Join-Path $env:TEMP ('thz-release-' + [guid]::NewGuid())
python -m pip install -r "$versionDir/requirements-build.txt"
python -m PyInstaller --distpath "$output/dist" --workpath "$output/work" "$versionDir/THz_emission_v2.0.spec"
```

OPTP v4.7 使用与实验室运行环境 opto_test 相同版本的 PySide6 6.11 和 pyqtgraph 0.14（见其 `requirements-build.txt`），建议另建一个环境：

```powershell
$versionDir = 'releases/OPTP_System/v4.7'
$output = Join-Path $env:TEMP ('optp-release-' + [guid]::NewGuid())
python -m pip install -r "$versionDir/requirements-build.txt"
python -m PyInstaller --distpath "$output/dist" --workpath "$output/work" "$versionDir/OPTP_v4.7.spec"
```
