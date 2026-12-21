"""Verify two independently pinned macOS CLI programs offline. See MAC-CLI.md."""

import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys


# Isolated Python omits the reviewed tools from its search path.
HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent)]
try:
    import verify_macos_app as apple
    from verify_cli_archives import check_target
finally:
    del sys.path[:2]

require = apple.require
IDENTIFIER = "com.taldoko.cli"
ARM = "aarch64-apple-darwin"
INTEL = "x86_64-apple-darwin"
MNT_LOCAL = 0x1000
MNT_RDONLY = 1


def mount_flags(fd):
    # Darwin sys/attr.h and sys/mount.h. Query the open file's volume.
    query = apple.bind(c.CDLL("/usr/lib/libSystem.B.dylib"), "fgetattrlist", c.c_int,
                       c.c_int, c.c_void_p, c.c_void_p, c.c_size_t, c.c_uint)
    # ATTR_BIT_MAP_COUNT, reserved, common, ATTR_VOL_INFO | ATTR_VOL_MOUNTFLAGS, dir, file, fork
    attrs = struct.pack("=HH5I", 5, 0, 0, 0x80004000, 0, 0, 0)
    result = (c.c_uint32 * 2)()
    require(query(fd, attrs, result, c.sizeof(result), 0) == 0 and result[0] == c.sizeof(result),
            "cannot determine local volume flags")
    return result[1]


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns, getattr(info, "st_flags", 0))


def inspect(path, target, digest):
    require(path.is_absolute() and ".." not in path.parts
            and not str(path).startswith(("//", "\\\\")),
            "expected an absolute local file path without traversal")
    for parent in reversed(path.parents):
        require(stat.S_ISDIR(parent.lstat().st_mode), "expected directories without links")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size,
            "expected a nonempty regular file with one link")
    before = identity(info)
    changed = "program changed during inspection"
    flags = getattr(os, "O_NOFOLLOW_ANY", getattr(os, "O_NOFOLLOW", 0)) | getattr(os, "O_NONBLOCK", 0)
    with open(path, "rb", opener=lambda p, f: os.open(p, f | flags)) as stream:
        fd = stream.fileno()
        require(identity(os.fstat(fd)) == before, changed)
        volume = mount_flags(fd)
        require(volume & MNT_LOCAL, "expected a local volume")
        immutable = getattr(info, "st_flags", 0) & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE)
        require(volume & MNT_RDONLY or immutable,
                "expected a read-only volume or immutable file")
        check_target(stream.read(64), target)
        stream.seek(0)
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                f"SHA-256 mismatch for {target}")
        require(identity(os.fstat(fd)) == before == identity(path.lstat()), changed)
    return before


def verify(apple_team_id, aarch64, aarch64_sha256, x86_64, x86_64_sha256):
    require(sys.platform == "darwin", "CLI verification requires macOS")
    publisher = apple.developer_id_requirement(apple_team_id)
    policy = f'{publisher} and identifier "{IDENTIFIER}" and notarized'
    inputs = ((ARM, aarch64, aarch64_sha256), (INTEL, x86_64, x86_64_sha256))
    for _, _, pin in inputs:
        require(re.fullmatch("[0-9a-f]{64}", pin), "expected lowercase SHA-256")
    require(aarch64_sha256 != x86_64_sha256, "expected distinct program pins")

    def snapshot():
        return [inspect(path, target, pin) for target, path, pin in inputs]

    before = snapshot()
    require(before[0][:2] != before[1][:2], "expected two distinct programs")
    programs = {}
    for target, path, pin in inputs:
        evidence = apple.static_evidence(path, policy, is_directory=False)
        programs[target] = {
            "sha256": pin, "secureTimestamp": apple.secure_timestamp(*evidence),
            "hardenedRuntime": True, "notarization": "recognized locally",
        }
    # Also catch changes to the first file while the second was being checked.
    require(snapshot() == before, "program changed during verification")
    return {
        "format": "taldoko-mac-cli-report-v1", "appleTeamId": apple_team_id,
        "identifier": IDENTIFIER, "programs": programs, "releaseAuthorized": False,
    }


def main(argv=None):
    parser = apple.ReportParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--apple-team-id", required=True, action="append")
    for option in ("--aarch64", "--x86-64"):
        parser.add_argument(option, type=Path, required=True, action="append", metavar="PROGRAM")
        parser.add_argument(option + "-sha256", required=True, action="append", metavar="SIGNED_PIN")
    args = vars(parser.parse_args(argv))
    if any(len(values) != 1 for values in args.values()):
        parser.error("supply each path and pin exactly once")
    try:
        result = verify(**{key: values[0] for key, values in args.items()})
    except OSError as error:
        parser.exit(1, f"CLI verification failed ({error.strerror or type(error).__name__}).\n")
    except (ValueError, AttributeError, OverflowError, c.ArgumentError) as error:
        parser.exit(1, f"CLI verification failed ({error})\n")
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
