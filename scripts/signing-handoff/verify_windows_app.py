"""Check both installed Taldoko executables offline. See WINDOWS.md for custody requirements."""

import ctypes as c
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import stat
import struct
import sys


# Isolated Python omits the script directory. Never search the working directory.
if __name__ == "__main__":
    sys.dont_write_bytecode = True
HELPER = Path(__file__).resolve().with_name("verify_return.py")
if not HELPER.is_file() or HELPER.resolve() != HELPER:
    raise SystemExit("expected a local verify_return.py beside this verifier")
spec = spec_from_file_location("verify_return", HELPER)
handoff = module_from_spec(spec)
spec.loader.exec_module(handoff)

EXECUTABLE = "clearsign-desktop.exe"
require = handoff.require


def local_drive(path):
    require(path.is_absolute() and handoff.matches("[A-Za-z]:", path.drive)
            and all(":" not in part and not part.endswith((" ", ".")) for part in path.parts[1:]),
            "expected an absolute local drive path without traversal or streams")
    drive_type = handoff.bind(c.WinDLL("kernel32.dll", winmode=0x800), "GetDriveTypeW",
                              c.c_uint, c.c_wchar_p)
    # Removable, fixed, optical or RAM. Reject mapped shares and unknown drives.
    require(drive_type(path.anchor) in (2, 3, 5, 6), "expected a local drive")


def check_pe(stream):
    # Read only the DOS header, PE signature, COFF header and fixed PE32+ fields.
    dos = stream.read(64)
    require(len(dos) == 64 and dos[:2] == b"MZ", "invalid DOS header")
    offset = int.from_bytes(dos[60:64], "little")
    size = os.fstat(stream.fileno()).st_size
    require(64 <= offset <= size - 24, "invalid PE offset")
    stream.seek(offset)
    magic, machine, sections, optional_size, flags = struct.unpack("<4sHH12xHH", stream.read(24))
    # AMD64 executable image, excluding 32-bit, system and DLL images.
    require(magic == b"PE\0\0" and machine == 0x8664 and flags & 0x0002
            and not flags & (0x0100 | 0x1000 | 0x2000), "expected an x64 PE executable")
    optional = stream.read(112)
    require(1 <= sections <= 96 and len(optional) == 112 and optional[:2] == b"\x0b\x02"
            and 112 + 8 * int.from_bytes(optional[108:], "little") <= optional_size
            and offset + 24 + optional_size + 40 * sections <= size,
            "invalid PE32+ header or section table")


def inspect(path, digest):
    require(path.name == EXECUTABLE, f"expected {EXECUTABLE}")
    local_drive(path)
    for parent in reversed(path.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not handoff.is_reparse_point(info),
                "expected local directories without links or junctions")
    require(EXECUTABLE in os.listdir(path.parent), "missing executable or wrong filename case")
    identity = handoff.plain_file(path)
    handoff.check_artifact(path, digest)
    with handoff.open_input(path) as stream:
        check_pe(stream)
    return identity


def verify(msi_exe, nsis_exe, reviewed_exe_sha256, windows_thumbprint):
    require(sys.platform == "win32", "app verification requires Windows")
    digest = handoff.sha256_pin(reviewed_exe_sha256)
    require(handoff.matches("[0-9A-Fa-f]{40}", windows_thumbprint), "invalid Windows thumbprint")
    publisher = windows_thumbprint.upper()
    paths = (msi_exe, nsis_exe)
    before = [inspect(path, digest) for path in paths]
    require(before[0][:2] != before[1][:2], "expected distinct MSI and NSIS executable files")
    for path in paths:
        handoff.check_windows(path, publisher)
    # A change to the first file during the second check must also fail.
    require([inspect(path, digest) for path in paths] == before, "executable changed during verification")
    return {
        "executable": EXECUTABLE, "architecture": "x64",
        "installedExecutableSha256": {"msi": digest, "nsis": digest},
        "windowsCertificateThumbprint": publisher,
    }


def main(argv=None):
    parser = handoff.ReportParser(description=__doc__, allow_abbrev=False)
    for option, kind, help_text in (
        ("--msi-exe", Path, "installed EXE from the MSI"),
        ("--nsis-exe", Path, "installed EXE from NSIS"),
        ("--reviewed-exe-sha256", str, "approved signed EXE digest"),
        ("--windows-thumbprint", str, "approved publisher leaf thumbprint"),
    ):
        parser.add_argument(option, type=kind, required=True, action="append", help=help_text)
    args = vars(parser.parse_args(argv))
    if any(len(values) != 1 for values in args.values()):
        parser.error("supply each path and pin exactly once")
    try:
        report = verify(**{key: values[0] for key, values in args.items()})
    except OSError as error:
        parser.exit(1, f"app verification failed ({error.strerror or type(error).__name__}).\n")
    except (ValueError, AttributeError, OverflowError, struct.error, c.ArgumentError) as error:
        parser.exit(1, f"app verification failed ({error})\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
