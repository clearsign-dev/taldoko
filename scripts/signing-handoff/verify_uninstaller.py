"""Check the final NSIS setup and captured uninstall.exe offline. See UNINSTALLER.md."""

from contextlib import contextmanager
import ctypes as c
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys


# Use the reviewed Windows helper and its own copy of the shared trust checks.
if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import verify_windows_app as windows
finally:
    del sys.path[0]

handoff = windows.handoff
require = handoff.require


def local_file(path):
    windows.local_drive(path)
    for parent in reversed(path.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not handoff.is_reparse_point(info),
                "expected local directories without links or junctions")
    require(path.name in os.listdir(path.parent), "missing executable or wrong filename case")
    return handoff.plain_file(path)


@contextmanager
def hold_read(path):
    # GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING. Keep other readers
    # (including WinVerifyTrust) working while denying ordinary writes and deletes.
    kernel = c.WinDLL("kernel32.dll", winmode=0x800)
    open_file = handoff.bind(kernel, "CreateFileW", c.c_void_p, c.c_wchar_p, c.c_uint32,
                             c.c_uint32, c.c_void_p, c.c_uint32, c.c_uint32, c.c_void_p)
    close = handoff.bind(kernel, "CloseHandle", c.c_int, c.c_void_p)
    handle = open_file(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    require(handle and handle != c.c_void_p(-1).value, "cannot hold executable for reading")
    try:
        yield
    finally:
        require(close(handle), "cannot close executable handle")


def check_pe(stream):
    # The x64 bundle can use an x86 NSIS stub. Check only the header layout.
    dos = stream.read(64)
    require(len(dos) == 64 and dos[:2] == b"MZ", "invalid DOS header")
    offset = int.from_bytes(dos[60:64], "little")
    size = os.fstat(stream.fileno()).st_size
    require(64 <= offset <= size - 24, "invalid PE offset")
    stream.seek(offset)
    magic, machine, sections, optional_size, flags = struct.unpack("<4sHH12xHH", stream.read(24))
    require(magic == b"PE\0\0" and flags & 0x0002 and not flags & (0x1000 | 0x2000),
            "expected a non-DLL PE executable")
    require(machine == 0x14C or (machine == 0x8664 and not flags & 0x0100),
            "expected x86 or x64 NSIS executable")
    kind, fixed = (0x10B, 96) if machine == 0x14C else (0x20B, 112)
    header = stream.read(fixed)
    require(len(header) == fixed and int.from_bytes(header[:2], "little") == kind
            and fixed + 8 * int.from_bytes(header[-4:], "little") <= optional_size
            and 1 <= sections <= 96 and offset + 24 + optional_size + 40 * sections <= size,
            "invalid PE optional header or section table")


@contextmanager
def checked_image(path, digest, publisher, check):
    before = local_file(path)
    with hold_read(path):
        handoff.check_artifact(path, digest)
        with handoff.open_input(path) as stream:
            check_pe(stream)
        check(path, publisher)
        yield before[:2]
        handoff.check_artifact(path, digest)
        require(local_file(path) == before, "executable changed during verification")


def verify(setup, uninstaller, setup_sha256, uninstaller_sha256, windows_thumbprint):
    publisher, check = handoff.native_verifier(None, windows_thumbprint)
    setup_pin = handoff.sha256_pin(setup_sha256)
    uninstall_pin = handoff.sha256_pin(uninstaller_sha256)
    require(setup_pin != uninstall_pin, "expected distinct setup and uninstaller pins")
    match = re.fullmatch(r"Taldoko_(.+)_x64-setup\.exe", setup.name)
    require(match and handoff.product_name(match[1]) == "Taldoko", "expected final Taldoko NSIS setup")
    require(uninstaller.name == "uninstall.exe", "expected uninstall.exe")

    # Authenticate setup first. Keep it held until both checks have finished.
    with checked_image(setup, setup_pin, publisher, check) as first:
        with checked_image(uninstaller, uninstall_pin, publisher, check) as second:
            require(first != second, "expected two distinct files")
    return {
        "format": "taldoko-uninstaller-report-v1",
        "windowsCertificateThumbprint": publisher,
        "setupSha256": setup_pin,
        "uninstallerSha256": uninstall_pin,
        "custodyVerified": False,
        "releaseAuthorized": False,
    }


def main(argv=None):
    parser = handoff.ReportParser(description=__doc__, allow_abbrev=False)
    for option, kind, description in (
        ("--setup", Path, "absolute path to the final signed NSIS setup EXE"),
        ("--uninstaller", Path, "absolute path to the captured uninstall.exe"),
        ("--setup-sha256", str, "approved final setup SHA-256"),
        ("--uninstaller-sha256", str, "approved signed uninstaller SHA-256"),
        ("--windows-thumbprint", str, "approved publisher leaf thumbprint"),
    ):
        parser.add_argument(option, type=kind, required=True, action="append", help=description)
    args = vars(parser.parse_args(argv))
    if any(len(values) != 1 for values in args.values()):
        parser.error("supply each path and pin exactly once")
    try:
        result = verify(**{key: values[0] for key, values in args.items()})
    except OSError as error:
        parser.exit(1, f"Uninstaller check failed ({error.strerror or type(error).__name__}).\n")
    except (ValueError, OverflowError, struct.error, c.ArgumentError) as error:
        parser.exit(1, f"Uninstaller check failed ({error}).\n")
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
