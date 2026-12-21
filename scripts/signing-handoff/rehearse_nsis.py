r"""Inert, disposable Windows NSIS 3.11 finalizer rehearsal. Python 3.11+.

Run on a disposable test runner with a private local TEMP and trusted
Tauri tools. Use simple local paths. Spaces are fine. Example on Windows

    python -ISB rehearse_nsis.py "C:\Tools\NSIS\makensis.exe"

Only the successful, locally compiled setup runs, once, with /S. It writes
one uninstall.exe in a fresh capture directory. No registry or shortcut
instructions. The uninstaller is never launched. The ASCII trailer tests
byte preservation only. It cannot establish signing, trust, uninstaller CRC
validity or behavior in a real Tauri bundle. The scratch directory is removed on exit.
"""

import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


MARKER = b"\nNSIS-REHEARSAL-ONLY-3.11\n"

# Executed only by MakeNSIS in its own disposable directory.
CALLBACK = r'''
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
mode, name = sys.argv[1:]
p = Path(name)
if (mode not in ("refuse", "mark") or not p.is_absolute() or not p.is_file()
        or p.is_symlink() or p.stat().st_nlink != 1 or p.resolve().parent != root / "tmp"):
    raise SystemExit("unexpected finalizer input")
before = p.read_bytes()
if not before.startswith(b"MZ") or before.endswith(MARKER):
    raise SystemExit("unexpected uninstaller bytes")
with (root / "input.bin").open("xb") as record:
    record.write(before)
if mode == "refuse":
    raise SystemExit(37)
with p.open("ab") as output:
    output.write(MARKER)
(root / "returned.bin").write_bytes(p.read_bytes())
'''

NSI = r'''
Unicode true
RequestExecutionLevel user
SetCompressor /SOLID lzma
Name "NSIS byte rehearsal"
OutFile "rehearsal.exe"
InstallDir "$EXEDIR\capture"
SilentInstall silent
CRCCheck force
!uninstfinalize 'python.exe -ISB fixture.py {mode} "%1"' = 0

Section
  WriteUninstaller "$EXEDIR\capture\uninstall.exe"
  IfErrors 0 +2
    SetErrorLevel 1
SectionEnd

Section "Uninstall"
  Quit
SectionEnd
'''


def require(ok, message):
    if not ok:
        raise ValueError(message)


def local(path):
    drive_type = ctypes.WinDLL("kernel32.dll", winmode=0x800).GetDriveTypeW
    drive_type.argtypes = [ctypes.c_wchar_p]
    # The finalizer is interpreted by cmd.exe. Exclude shell and NSIS syntax.
    def check(item):
        require(re.fullmatch(r"[A-Za-z]:\\[A-Za-z0-9_.~() +\\-]+", str(item))
                and ".." not in item.parts, "use simple absolute local paths")
        require(drive_type(item.anchor) == 3, "use a local fixed drive")

    check(path)
    resolved = path.resolve(strict=True)
    check(resolved)
    return resolved


def run(args, cwd, env):
    return subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)


def compiler_result(result):
    # Limit failure logs to a single sanitized line from the local compiler.
    data = result.stdout.replace(b"\0", b"").decode("utf-8", errors="replace").splitlines()
    return " ".join(re.sub(r"[^ A-Za-z0-9_.:/\\+-]", "", x) for x in data[-4:])[:450]


def rehearse(compiler, python, base):
    system = local(Path(os.environ["SystemRoot"]))
    env = {"SystemRoot": str(system), "WINDIR": str(system),
           "COMSPEC": str(system / "System32" / "cmd.exe"), "PATH": str(python.parent) + os.pathsep + str(system / "System32"),
           "TMP": str(base), "TEMP": str(base)}
    version = run([compiler, "/VERSION"], base, env)
    raw = version.stdout.replace(b"\0", b"").strip().lstrip(b"\xef\xbb\xbf\xff\xfe")
    require(version.returncode == 0 and raw in (b"v3.11", b"3.11"), "expected MakeNSIS 3.11")

    # The two builds are independent. Never compare bytes between them.
    for mode in ("refuse", "mark"):
        work = base / mode
        work.mkdir()
        tmp = work / "tmp"
        tmp.mkdir()
        env.update(TEMP=str(tmp), TMP=str(tmp))
        callback = work / "fixture.py"
        callback.write_text(f"MARKER = {MARKER!r}\n" + CALLBACK, encoding="ascii")
        script = NSI.format(mode=mode)
        (work / "fixture.nsi").write_text(script, encoding="utf-8")
        result = run([compiler, "/NOCONFIG", "/INPUTCHARSET", "UTF8", "/OUTPUTCHARSET",
                      "UTF8", "/V2", "fixture.nsi"], work, env)
        setup = work / "rehearsal.exe"
        original = work / "input.bin"
        returned = work / "returned.bin"
        if mode == "refuse":
            require(result.returncode != 0 and original.is_file() and not returned.exists()
                    and b"UninstFinalize command returned 37, aborting" in result.stdout.replace(b"\0", b""),
                    "missing explicit refusal from !uninstfinalize. " + compiler_result(result))
            continue

        require(result.returncode == 0 and setup.is_file(), "fixture compilation failed. " + compiler_result(result))
        before, after = original.read_bytes(), returned.read_bytes()
        require(after == before + MARKER, "unexpected change in callback output")
        capture = work / "capture"
        capture.mkdir()
        installed = run([setup, "/S"], work, env)
        require(installed.returncode == 0, "silent fixture installation failed")
        require([p.name for p in capture.iterdir()] == ["uninstall.exe"], "wrong capture inventory")
        actual = (capture / "uninstall.exe").read_bytes()
        hashes = [sha256(data).hexdigest() for data in (before, after, actual)]
        require(actual == after and hashes[0] != hashes[1] == hashes[2],
                "installed bytes differ from the marked callback return")
        return {"compiler": "3.11", "callbackRefusalBlockedBuild": True,
                "inputSha256": hashes[0], "returnedSha256": hashes[1],
                "installedSha256": hashes[2], "byteIdentical": True, "signed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("makensis", type=Path, help="absolute path to the trusted Tauri NSIS 3.11 makensis.exe")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info < (3, 11):
        parser.error("requires Windows and Python 3.11+")
    try:
        compiler = local(args.makensis)
        require(compiler.name.lower() == "makensis.exe" and compiler.is_file(), "expected makensis.exe")
        python = local(Path(sys.executable))
        require(python.name.lower() == "python.exe", "run the test with python.exe")
        temp = local(Path(os.environ["TEMP"]))
        with tempfile.TemporaryDirectory(dir=temp, prefix="nsis-check-") as folder:
            report = rehearse(compiler, python, Path(folder))
    except subprocess.TimeoutExpired:
        parser.exit(1, "NSIS rehearsal timed out.\n")
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"NSIS rehearsal failed ({error}).\n")
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    main()
