"""THz Emission ThorlabsStage v1.7: the PIStage v2.9 features and the PIStage v3.0 beam-safety fixes, ported to the
Thorlabs Stage1 system, checked with the scenarios of test_thz_v29.py and test_thz_v30.py.

Both PIStage tests take the GUI path and run here unchanged on disk, each in its own process (test_thz_v30.py ends
its process itself), with this system's adaptations applied to their text in memory:

- Stage1 is a fake Kinesis stage: move_to() returns nothing and position() reads back, as
  thorlabs_LinearStage_BBD202 (the PIStage fakes return the position, as the PI driver does).
- The recipe's application_version is 'ThorlabsStage <version>'.
- The previous version is ThorlabsStage v1.6: its own validator must load a v1.7 recipe (soak 0 s, lock-in block)
  and refuse one with a soak, and the recipe "as the previous version saves it" is marked with its version.
  PIStage v2.8 refuses this system's recipes anyway: its iPos1 range (-26 .. 26 mm) does not hold the Thorlabs
  default of 110 mm.
- The left half must not be wider than in ThorlabsStage v1.6, whose Scan page size hint is 826 px as in PIStage v2.8.

Each adaptation is a text replacement that must match exactly once, so a change of the PIStage tests makes this test
fail at once instead of checking something else. Each run must end with its RESULT line for this GUI file, agree
with the PASS / FAIL lines counted here, report at least the checks of a complete run of that test, and exit with an
error exactly when a check failed.

    python OPTP_System/tests/test_thz_thorlabs_v17.py [path to the GUI .py, default THz Emission ThorlabsStage v1.7]

No hardware, no mail. Native platform with the window off screen. QSettings and data go to temporary folders.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = (Path(sys.argv[1]).resolve() if len(sys.argv) > 1
       else ROOT / 'THz_emission_system/THz_emission_system_ThorlabsStage_v1.7.py')

KINESIS_STAGE1 = ("        self.pos = target\n        return target\n", "        self.pos = target\n")
RECIPE_VERSION = ('''check(f"export application_version is {version[1:]}", payload['application_version'] == version[1:],''',
                  '''check(f"export application_version is 'ThorlabsStage {version[1:]}'",
          payload['application_version'] == f'ThorlabsStage {version[1:]}',''')
PATCHES = {
    'test_thz_v29.py': [
        KINESIS_STAGE1, RECIPE_VERSION,
        ("old = SRC.with_name('THz_emission_system_PIStage_v2.8.py')",
         "old = SRC.with_name('THz_emission_system_ThorlabsStage_v1.6.py')"),
        ("check('PIStage v2.8 loads a v2.9 recipe", "check('ThorlabsStage v1.6 loads a v1.7 recipe"),
        ("check('PIStage v2.8 refuses a recipe", "check('ThorlabsStage v1.6 refuses a recipe"),
        ("v28 = {**p0, 'application_version': '2.8',", "v28 = {**p0, 'application_version': 'ThorlabsStage 1.6',"),
        ("check('a recipe as v2.8 saves it (no soak field)", "check('a recipe as v1.6 saves it (no soak field)"),
        ("the left half is not wider than in v2.8 (", "the left half is not wider than in ThorlabsStage v1.6 ("),
    ],
    'test_thz_v30.py': [KINESIS_STAGE1, RECIPE_VERSION],
}
CHECKS = {'test_thz_v29.py': 54, 'test_thz_v30.py': 20}  # checks of a complete run (a scenario that fails early has fewer)
# Runs the adapted text as the test file itself: ROOT and the default paths still follow its real location.
BOOT = ("import sys; path = sys.argv[1]; text = sys.stdin.read(); sys.argv = [path] + sys.argv[2:]; "
        "exec(compile(text, path, 'exec'), {'__file__': path, '__name__': '__main__'})")


def adapted(name):
    text = (HERE / name).read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    for old, new in PATCHES[name]:
        n = text.count(old)
        if n != 1:
            raise SystemExit(f'{name}: {n} matches instead of 1 for the adaptation {old!r}; update {Path(__file__).name}')
        text = text.replace(old, new)
    return text


passed = failed = 0
for name in PATCHES:
    print(f'---- {name} (adapted for Thorlabs Stage1) on {SRC.name}', flush=True)
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    proc = subprocess.Popen([sys.executable, '-c', BOOT, str(HERE / name), str(SRC)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, encoding='utf-8', errors='replace')
    proc.stdin.write(adapted(name))
    proc.stdin.close()
    last, p, f = '', 0, 0
    for line in proc.stdout:
        print(line, end='', flush=True)
        p += line.startswith('PASS ')
        f += line.startswith('FAIL ')
        last = line.strip() or last
    code = proc.wait()
    passed, failed = passed + p, failed + f
    result = re.fullmatch(rf'RESULT {re.escape(SRC.name)}: (\d+)/(\d+) passed', last)
    if (result is None or (int(result[1]), int(result[2])) != (p, p + f) or p + f < CHECKS[name]
            or (code != 0) != (f > 0)):
        print(f'FAIL {name}: last line {last[:120]!r}, {p} PASS / {f} FAIL lines (a complete run has {CHECKS[name]}), '
              f'exit code {code}', flush=True)
        failed += 1

print(f'RESULT {Path(__file__).name} on {SRC.name}: {passed}/{passed + failed} passed', flush=True)
sys.exit(0 if failed == 0 else 1)
