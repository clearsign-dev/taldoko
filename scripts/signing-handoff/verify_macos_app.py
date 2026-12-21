"""Check an immutable Taldoko macOS app offline. See MACOS.md for the handoff."""

import argparse
from contextlib import ExitStack
import ctypes as c
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import sys
from xml.parsers.expat import ExpatError


# Release identifiers stay fixed across the public name change.
BUNDLE_ID = "com.anticsdecoded.clearsign"
EXECUTABLE = "clearsign-desktop"

# Security.framework, SecStaticCode.h and CSCommon.h
ALL_ARCHITECTURES = 1 << 0
NESTED_CODE = 1 << 3
STRICT = 1 << 4
RESTRICT_SYMLINKS = 1 << 7
NO_NETWORK = 1 << 29
VALIDATION = ALL_ARCHITECTURES | NESTED_CODE | STRICT | RESTRICT_SYMLINKS | NO_NETWORK
ADHOC = 0x2
RUNTIME = 0x10000
LINKER_SIGNED = 0x20000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def developer_id_requirement(team):
    require(re.fullmatch("[A-Z0-9]{10}", team), "invalid Apple Team ID")
    # TN3127, Developer ID Application only.
    return (
        "anchor apple generic"
        " and certificate 1[field.1.2.840.113635.100.6.2.6] exists"
        " and certificate leaf[field.1.2.840.113635.100.6.1.13] exists"
        f' and certificate leaf[subject.OU] = "{team}"'
    )


def requirement(team, version):
    publisher = developer_id_requirement(team)
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", version),
            "invalid release version")
    return (
        f'{publisher} and identifier "{BUNDLE_ID}"'
        f' and info[CFBundleIdentifier] = "{BUNDLE_ID}"'
        f' and info[CFBundleExecutable] = "{EXECUTABLE}"'
        f' and info[CFBundleShortVersionString] = "{version}"'
        " and notarized"
    )


def inspect_bundle(app, version):
    require(app.suffix == ".app", "expected an app bundle")
    contents = app / "Contents"
    plist = contents / "Info.plist"
    executable = contents / "MacOS" / EXECUTABLE
    identities = []
    for path in (app, contents, executable.parent, plist, executable):
        info = path.lstat()
        if path in (plist, executable):
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size,
                    "expected nonempty regular files with one link")
        else:
            require(stat.S_ISDIR(info.st_mode), "expected bundle directories without links")
        identities.append((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    with plist.open("rb") as stream:
        data = stream.read(1024 * 1024 + 1)
    require(len(data) <= 1024 * 1024, "oversized Info.plist")
    try:
        metadata = plistlib.loads(data)
    except (ValueError, TypeError, IndexError, ExpatError, plistlib.InvalidFileException) as error:
        raise ValueError("invalid Info.plist") from error
    require(isinstance(metadata, dict) and metadata.get("CFBundlePackageType") == "APPL"
            and metadata.get("CFBundleIdentifier") == BUNDLE_ID
            and metadata.get("CFBundleShortVersionString") == version
            and metadata.get("CFBundleExecutable") == EXECUTABLE, "unexpected app metadata")
    # Signing information describes one slice. The current release has only arm64.
    with executable.open("rb") as stream:
        header = stream.read(32)
        require(len(header) == 32 and header[:8] == bytes.fromhex("cffaedfe0c000001")
                and header[12:16] == b"\x02\0\0\0", "expected a thin arm64 Mach-O executable")
        stream.seek(0)
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return identities, digest


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


def signing_details(cf, sec, info):
    """Read the runtime flags and certified time from validated signing information."""
    ptr = c.c_void_p
    lookup = bind(cf, "CFDictionaryGetValue", ptr, ptr, ptr)
    type_id = bind(cf, "CFGetTypeID", c.c_ulong, ptr)
    number = bind(cf, "CFNumberGetValue", c.c_ubyte, ptr, c.c_long, ptr)
    seconds = bind(cf, "CFDateGetAbsoluteTime", c.c_double, ptr)

    def field(key, kind):
        value = lookup(info, ptr.in_dll(sec, key))
        expected = bind(cf, kind + "GetTypeID", c.c_ulong)()
        require(value and type_id(value) == expected, f"missing or invalid {key}")
        return value

    flags = c.c_int64()
    require(number(field("kSecCodeInfoFlags", "CFNumber"), 4, c.byref(flags)),
            "invalid signature flags")  # kCFNumberSInt64Type
    return flags.value, seconds(field("kSecCodeInfoTimestamp", "CFDate"))


def static_evidence(app, policy, *, is_directory=True):
    """Use Apple's static verifier directly. Never interpret display output."""
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    ptr, uint = c.c_void_p, c.c_uint32
    release = bind(cf, "CFRelease", None, ptr)
    make_url = bind(cf, "CFURLCreateFromFileSystemRepresentation", ptr,
                    ptr, c.c_char_p, c.c_ssize_t, c.c_ubyte)
    make_string = bind(cf, "CFStringCreateWithCString", ptr, ptr, c.c_char_p, uint)
    validate = bind(sec, "SecStaticCodeCheckValidity", c.c_int32, ptr, uint, ptr)

    with ExitStack() as stack:
        def owned(obj):
            require(obj, "could not create Core Foundation object")
            stack.callback(release, obj)
            return obj

        def create(name, source, flags=0):
            result = ptr()
            call = bind(sec, name, c.c_int32, ptr, uint, c.POINTER(ptr))
            status = call(source, flags, c.byref(result))
            require(status == 0, f"{name} failed ({status})")
            return owned(result)

        raw = os.fsencode(app)
        url = owned(make_url(None, raw, len(raw), is_directory))
        text = owned(make_string(None, policy.encode("ascii"), 0x08000100))
        req = create("SecRequirementCreateWithString", text)
        code = create("SecStaticCodeCreateWithPath", url)
        status = validate(code, VALIDATION, req)
        require(status == 0, f"static signature, identity or local notarization check failed ({status})")
        info = create("SecCodeCopySigningInformation", code, 1 << 1)  # kSecCSSigningInformation

        return signing_details(cf, sec, info)


def secure_timestamp(flags, timestamp):
    require(not flags & (ADHOC | LINKER_SIGNED), "ad hoc or linker signature")
    require(flags & RUNTIME, "missing hardened runtime")
    require(timestamp is not None, "missing secure timestamp")
    signed = datetime(2001, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=timestamp)
    return signed.isoformat()


def verify(app, team, version):
    require(sys.platform == "darwin", "app verification requires macOS")
    policy = requirement(team, version)
    app = app.absolute()
    snapshot = inspect_bundle(app, version)
    signed = secure_timestamp(*static_evidence(app, policy))
    require(inspect_bundle(app, version) == snapshot, "bundle changed during verification")
    return {
        "appleTeamId": team, "bundleId": BUNDLE_ID, "version": version,
        "mainExecutableSha256": snapshot[1], "secureTimestamp": signed,
        "hardenedRuntime": True, "notarization": "recognized locally",
    }


class ReportParser(argparse.ArgumentParser):
    def print_help(self, file=None):
        # A redirected stdout is reserved for one successful verification.
        super().print_help(sys.stderr if file is None else file)


def main(argv=None):
    parser = ReportParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("app", type=Path, help="read-only copy of the returned .app")
    parser.add_argument("--apple-team-id", required=True, action="append",
                        help="independently approved Team ID")
    parser.add_argument("--version", required=True, action="append", help="reviewed release version")
    args = parser.parse_args(argv)
    if len(args.apple_team_id) != 1 or len(args.version) != 1:
        parser.error("supply each pin exactly once")
    try:
        report = verify(args.app, args.apple_team_id[0], args.version[0])
    except OSError as error:
        parser.exit(1, f"app verification failed ({error.strerror or type(error).__name__}).\n")
    except (ValueError, AttributeError, OverflowError, RecursionError, c.ArgumentError) as error:
        parser.exit(1, f"app verification failed ({error})\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
