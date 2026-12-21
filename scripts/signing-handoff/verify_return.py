"""Verify one offline Taldoko installer return. See README.md for the trust model."""

import argparse
from contextlib import ExitStack, contextmanager
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def sha256_pin(value):
    require(matches("[0-9a-f]{64}", value), "expected lowercase SHA-256")
    return value


def file_identity(info):
    # Reading may update atime. Check the open object and its directory entry.
    return info.st_dev, info.st_ino, info.st_nlink, info.st_size, info.st_mtime_ns


def plain_file(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not is_reparse_point(info) and info.st_size > 0,
            f"expected a nonempty regular file with one link: {path.name}")
    return file_identity(info)


def is_reparse_point(info):
    return getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


@contextmanager
def open_input(path):
    before = plain_file(path)
    flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with open(path, "rb", opener=lambda p, f: os.open(p, f | flags)) as stream:
        require(before == file_identity(os.fstat(stream.fileno())),
                f"replaced file: {path.name}")
        yield stream
        require(before == plain_file(path) == file_identity(os.fstat(stream.fileno())),
                f"changed file: {path.name}")


def pinned_bytes(path, expected):
    with open_input(path) as stream:
        data = stream.read(64 * 1024 + 1)
    require(len(data) <= 64 * 1024, f"oversized record: {path.name}")
    require(hashlib.sha256(data).hexdigest() == expected, f"SHA-256 mismatch: {path.name}")
    return data


def check_artifact(path, digest, snapshot=None):
    actual = hashlib.sha256()
    with open_input(path) as stream:
        while block := stream.read(1024 * 1024):
            actual.update(block)
            if snapshot is not None:
                snapshot.write(block)
    require(actual.hexdigest() == digest, f"SHA-256 mismatch: {path.name}")


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def record(path, expected):
    raw = pinned_bytes(path, expected)
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    require(isinstance(obj, dict), f"expected JSON object: {path.name}")
    return obj


def reviewed_hashes(directory, pin):
    # The complete candidate has already passed release_manifest.py verify.
    # Never use an entry from the manifest as a filesystem path.
    hashes = {}
    for line in pinned_bytes(directory / "SHA256SUMS", pin).decode("ascii").splitlines():
        entry = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9_.-]*)", line)
        require(entry and entry[2] not in hashes, "invalid or duplicate checksum entry")
        hashes[entry[2]] = entry[1]
    return hashes


def product_name(version):
    # Mirror release_manifest.product_name here so this verifier travels alone.
    require(matches(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version),
            "invalid candidate version or commit")
    numeric = tuple(map(int, version.partition("-")[0].split(".")))
    return "Taldoko" if numeric >= (0, 1, 8) else "ClearSign"


def installer_hosts(product, version):
    base = f"{product}_{version}_"
    return {
        base + "aarch64.dmg": "macOS",
        base + "x64_en-US.msi": "Windows",
        base + "x64-setup.exe": "Windows",
    }


def validate_return(args, mac):
    reviewed, returned = args.reviewed, args.returned
    review_pin = sha256_pin(args.reviewed_sums_sha256)
    receipt_pin = sha256_pin(args.receipt_sha256)
    for root in (reviewed, returned):
        require(not root.drive.startswith("\\\\"), "UNC and device paths are unsupported")
        info = root.lstat()
        require(stat.S_ISDIR(info.st_mode) and not is_reparse_point(info),
                "expected local directories without links")

    hashes = reviewed_hashes(reviewed, review_pin)
    metadata = record(reviewed / "BUILD-METADATA.json", hashes.get("BUILD-METADATA.json"))
    require((metadata.get("referenceType"), metadata.get("releaseMode")) in (
        ("branch", "branch-candidate"), ("tag", "unsigned-evaluation")),
        "expected an unsigned candidate")
    version = metadata.get("version")
    product = product_name(version)
    require(matches("[0-9a-f]{40}", metadata.get("commit")), "invalid candidate version or commit")

    host = "macOS" if mac else "Windows"
    names = {name for name, target in installer_hosts(product, version).items() if target == host}
    files = set(os.listdir(reviewed))
    listed = metadata.get("artifacts", [])
    require(isinstance(listed, list) and all(isinstance(name, str) for name in listed),
            "invalid reviewed artifact list")
    # A review directory may contain the rest of the build. Reject alternate
    # product names even alongside valid ones. CLI archives keep their own names.
    documents = {f"{product}.spdx.json", f"{product.lower()}.html"}
    for name in files | set(hashes) | set(listed):
        if name.lower().startswith(("taldoko_", "clearsign_", "taldoko.", "clearsign.")):
            require(name.startswith(f"{product}_{version}_") or name in documents,
                    "wrong product name or version in reviewed files")
    require(names | {"SHA256SUMS", "BUILD-METADATA.json"} <= files,
            "missing reviewed file or wrong filename case")
    require(set(os.listdir(returned)) == names | {"receipt.json"}, "wrong return file set")
    receipt = record(returned / "receipt.json", receipt_pin)
    artifacts = receipt.get("artifacts")
    require(receipt == {
        "format": "clearsign-installer-return-v1",
        "version": version,
        "commit": metadata["commit"],
        "reviewedSumsSha256": review_pin,
        "artifacts": artifacts,
    }, "receipt does not match the reviewed candidate")
    require(isinstance(artifacts, dict) and set(artifacts) == names,
            "wrong receipt artifact set")
    for name in names:
        pair = artifacts[name]
        require(isinstance(pair, dict) and set(pair) == {"inputSha256", "outputSha256"},
                f"invalid receipt entry: {name}")
        require(sha256_pin(pair["inputSha256"]) == hashes.get(name),
                f"unreviewed signing input: {name}")
        require(sha256_pin(pair["outputSha256"]) != pair["inputSha256"],
                f"unchanged signing input: {name}")
    require(len({pair["outputSha256"] for pair in artifacts.values()}) == len(names),
            "duplicate installer output")
    return receipt


def bind(library, name, result, *arguments):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments
    return function


# Apple Security.framework and CoreFoundation. Verify a requirement against the
# signature itself, never parse display strings or a candidate-supplied log.
PTR, DWORD = c.c_void_p, c.c_uint32


def check_static_code(path, requirement):
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    release = bind(cf, "CFRelease", None, PTR)
    make_url = bind(cf, "CFURLCreateFromFileSystemRepresentation", PTR,
                    PTR, c.c_char_p, c.c_ssize_t, c.c_ubyte)
    make_string = bind(cf, "CFStringCreateWithCString", PTR, PTR, c.c_char_p, DWORD)
    get_value = bind(cf, "CFDictionaryGetValue", PTR, PTR, PTR)
    validate = bind(sec, "SecStaticCodeCheckValidity", c.c_int32, PTR, DWORD, PTR)

    with ExitStack() as stack:
        def owned(obj):
            require(obj, "could not create Core Foundation object")
            stack.callback(release, obj)
            return obj

        def create(name, source, flags=0):
            result = PTR()
            call = bind(sec, name, c.c_int32, PTR, DWORD, c.POINTER(PTR))
            status = call(source, flags, c.byref(result))
            require(status == 0, f"{name} failed ({status})")
            return owned(result)

        raw = os.fsencode(path)
        url = owned(make_url(None, raw, len(raw), False))
        text = owned(make_string(None, requirement.encode("ascii"), 0x08000100))  # UTF-8
        req = create("SecRequirementCreateWithString", text)
        code = create("SecStaticCodeCreateWithPath", url)
        # kSecCSNoNetworkAccess | kSecCSStrictValidate | kSecCSCheckAllArchitectures
        status = validate(code, (1 << 29) | (1 << 4) | 1, req)
        require(status == 0, f"signature or Developer ID requirement failed ({status})")
        info = create("SecCodeCopySigningInformation", code, 1 << 1)  # kSecCSSigningInformation
        return bool(get_value(info, PTR.in_dll(sec, "kSecCodeInfoTimestamp")))


def check_macos(path, team):
    require(matches("[A-Z0-9]{10}", team), "invalid Apple Team ID")
    requirement = (
        "anchor apple generic"
        " and certificate 1[field.1.2.840.113635.100.6.2.6] exists"
        " and certificate leaf[field.1.2.840.113635.100.6.1.13] exists"
        f' and certificate leaf[subject.OU] = "{team}"'
    )
    require(check_static_code(path, requirement), "missing secure Apple timestamp")


# Windows SDK wintrust.h. Fixed-width fields also let tests exercise the ABI
# with in-memory provider state on non-Windows hosts.
class FileInfo(c.Structure):
    _fields_ = [("size", DWORD), ("path", c.c_wchar_p), ("file", PTR), ("subject", PTR)]


class SignatureSettings(c.Structure):
    _fields_ = [("size", DWORD), ("index", DWORD), ("flags", DWORD),
                ("secondary", DWORD), ("verified", DWORD), ("policy", PTR)]


class TrustData(c.Structure):
    _fields_ = [("size", DWORD), ("policy", PTR), ("client", PTR), ("ui", DWORD),
                ("revocation", DWORD), ("choice", DWORD), ("file", c.POINTER(FileInfo)),
                ("action", DWORD), ("state", PTR), ("url", PTR), ("flags", DWORD),
                ("context", DWORD), ("settings", c.POINTER(SignatureSettings))]


# Read only the leading fields of provider-owned objects. Never index an
# array of truncated structures or use these pointers after WTD_STATEACTION_CLOSE.
class Certificate(c.Structure):
    _fields_ = [("encoding", DWORD), ("encoded", PTR), ("length", DWORD)]


class ProviderCert(c.Structure):
    _fields_ = [("size", DWORD), ("cert", c.POINTER(Certificate))]


class Signer(c.Structure):
    _fields_ = [("size", DWORD), ("verify_time", DWORD * 2), ("chain_length", DWORD),
                ("chain", c.POINTER(ProviderCert)), ("kind", DWORD), ("info", PTR),
                ("error", DWORD), ("counters", DWORD)]


def verified_leaf(signer, role):
    require(signer and signer.contents.size >= c.sizeof(Signer)
            and not signer.contents.error and signer.contents.chain_length
            and signer.contents.chain, f"missing or invalid Authenticode {role}")
    leaf = signer.contents.chain.contents
    require(leaf.size >= c.sizeof(ProviderCert) and leaf.cert
            and leaf.cert.contents.encoded and leaf.cert.contents.length,
            f"missing Authenticode {role} leaf certificate")
    return leaf.cert.contents


def authenticode_thumbprint(path):
    # LOAD_LIBRARY_SEARCH_SYSTEM32 excludes the working directory and PATH.
    library = c.WinDLL("wintrust.dll", winmode=0x800)
    verify = bind(library, "WinVerifyTrust", c.c_int32, PTR, PTR, c.POINTER(TrustData))
    provider = bind(library, "WTHelperProvDataFromStateData", PTR, PTR)
    signer = bind(library, "WTHelperGetProvSignerFromChain", c.POINTER(Signer),
                  PTR, DWORD, c.c_int32, DWORD)
    # WINTRUST_ACTION_GENERIC_VERIFY_V2, WSS_GET_SECONDARY_SIG_COUNT
    policy = uuid.UUID("00aac56b-cd44-11d0-8cc2-00c04fc295ee")
    action = (c.c_ubyte * 16).from_buffer_copy(policy.bytes_le)
    file = FileInfo(c.sizeof(FileInfo), str(path))
    settings = SignatureSettings(c.sizeof(SignatureSettings), flags=2)
    # WTD_UI_NONE, WTD_CHOICE_FILE, WTD_STATEACTION_VERIFY. Cache-only URL
    # retrieval, chain revocation excluding root, disable MD2/MD4.
    data = TrustData(c.sizeof(TrustData), ui=2, choice=1, file=c.pointer(file),
                     action=1, flags=0x1000 | 0x80 | 0x2000, settings=c.pointer(settings))
    try:
        status = verify(-1, action, c.byref(data))
        require(status == 0 and data.state, f"WinVerifyTrust failed ({status:#x})")
        state = provider(data.state)
        require(state, "missing Authenticode provider state")
        require(not settings.secondary and not settings.verified
                and not signer(state, 1, False, 0), "ambiguous Authenticode signature")
        primary = signer(state, 0, False, 0)
        leaf = verified_leaf(primary, "signer")
        require(primary.contents.counters == 1, "expected one Authenticode timestamp")
        stamp = signer(state, 0, True, 0)
        verified_leaf(stamp, "timestamp")
        require(stamp.contents.kind == 0x10, "wrong timestamp signer type")  # SGNR_TYPE_TIMESTAMP
        der = c.string_at(leaf.encoded, leaf.length)
        # SHA-1 is the existing public Windows leaf identifier only.
        return hashlib.sha1(der).hexdigest().upper()
    finally:
        data.action = 2  # WTD_STATEACTION_CLOSE
        verify(-1, action, c.byref(data))


def check_windows(path, thumbprint):
    require(authenticode_thumbprint(path) == thumbprint, f"wrong Windows publisher: {path.name}")


def native_verifier(apple_team_id, windows_thumbprint):
    mac = apple_team_id is not None
    if mac:
        require(sys.platform == "darwin", "Apple verification requires macOS")
        publisher = apple_team_id
        require(matches("[A-Z0-9]{10}", publisher), "invalid Apple Team ID")
        check = check_macos
    else:
        require(sys.platform == "win32", "Authenticode verification requires Windows")
        require(matches("[0-9A-Fa-f]{40}", windows_thumbprint), "invalid Windows thumbprint")
        publisher = windows_thumbprint.upper()
        check = check_windows
    return publisher, check


def check_installers(reviewed, returned, artifacts, check, publisher, scratch=None):
    """Check byte-only snapshots of the approved outer signing inputs and returns."""
    with tempfile.TemporaryDirectory(prefix="clearsign-", dir=scratch) as tmp:
        # Never give the signature APIs a mutable handoff path or its sidecars.
        # Copy bytes only, without resource forks, ACLs or alternate data streams.
        for name, pair in artifacts.items():
            check_artifact(reviewed / name, pair["inputSha256"])
            with (Path(tmp) / name).open("xb") as snapshot:
                check_artifact(returned / name, pair["outputSha256"], snapshot)
        for name in artifacts:
            check(Path(tmp) / name, publisher)
        # Reject persistent changes during native verification as well. The
        # report still identifies bytes by digest, never a reusable pathname.
        for name, pair in artifacts.items():
            check_artifact(Path(tmp) / name, pair["outputSha256"])
            check_artifact(reviewed / name, pair["inputSha256"])
            check_artifact(returned / name, pair["outputSha256"])


def verify_return(args):
    mac = args.apple_team_id is not None
    publisher, check = native_verifier(args.apple_team_id, args.windows_thumbprint)
    receipt = validate_return(args, mac)
    check_installers(args.reviewed, args.returned, receipt["artifacts"], check, publisher)
    validate_return(args, mac)
    return {
        "verifiedReceiptSha256": args.receipt_sha256,
        "appleTeamId" if mac else "windowsCertificateThumbprint": publisher,
        "receipt": receipt,
    }


class ReportParser(argparse.ArgumentParser):
    def print_help(self, file=None):
        # A redirected stdout is reserved for one successful verification.
        super().print_help(sys.stderr if file is None else file)


def main(argv=None):
    parser = ReportParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("reviewed", type=Path, help="approved unsigned candidate directory")
    parser.add_argument("returned", type=Path, help="one platform's installers and receipt.json")
    parser.add_argument("--reviewed-sums-sha256", required=True, action="append",
                        help="reviewer's SHA256SUMS pin")
    parser.add_argument("--receipt-sha256", required=True, action="append",
                        help="external signer's receipt pin")
    identity = parser.add_mutually_exclusive_group(required=True)
    identity.add_argument("--apple-team-id", action="append")
    identity.add_argument("--windows-thumbprint", action="append")
    args = parser.parse_args(argv)
    for pin in ("reviewed_sums_sha256", "receipt_sha256", "apple_team_id", "windows_thumbprint"):
        values = getattr(args, pin)
        if values is not None:
            if len(values) != 1:
                parser.error("supply each pin exactly once")
            setattr(args, pin, values[0])
    try:
        result = verify_return(args)
    except OSError as error:
        parser.exit(1, f"verification failed ({error.strerror or type(error).__name__}).\n")
    except (ValueError, RecursionError, AttributeError, c.ArgumentError) as error:
        parser.exit(1, f"verification failed: {error}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
