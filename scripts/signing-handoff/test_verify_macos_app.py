"""Offline fixtures only. Successful native responses are simulated."""

from contextlib import redirect_stderr, redirect_stdout
import ctypes as c
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify_macos_app as tool


TEAM = "ABCDE12345"
VERSION = "0.1.8"
BUNDLE = "com.anticsdecoded.clearsign"


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / "Test copy.app"
        self.plist = self.app / "Contents/Info.plist"
        self.exe = self.app / "Contents/MacOS/clearsign-desktop"
        self.exe.parent.mkdir(parents=True)
        # Inert header only. No instructions, signature or load commands.
        self.exe.write_bytes(bytes.fromhex("cffaedfe0c0000010000000002000000") + bytes(16))
        self.meta = dict(CFBundleIdentifier=BUNDLE, CFBundleShortVersionString=VERSION,
                         CFBundleExecutable=self.exe.name, CFBundlePackageType="APPL")
        self.plist.write_bytes(plistlib.dumps(self.meta))
        self.argv = [str(self.app), "--apple-team-id", TEAM, "--version", VERSION]


class SimulatedResponses(Fixture):
    """Exercise policy and failure handling without calling macOS."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(tool.sys, "platform", "darwin"))
        self.native = self.enterContext(patch.object(tool, "static_evidence",
                                                     return_value=(0x10000, 700000000.0)))

    def reject(self, message, argv=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            tool.main(argv or self.argv)
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn(message, err.getvalue())
        self.assertNotIn("private-directory", err.getvalue())

    def test_file_errors_omit_private_paths(self):
        with patch.object(tool, "verify",
                          side_effect=FileNotFoundError(2, "file unavailable", "private-directory")):
            self.reject("file unavailable")

    def test_duplicate_version_or_publisher_is_refused_before_reading_app(self):
        for option in ("--version", "--apple-team-id"):
            with self.subTest(option=option):
                out, err = StringIO(), StringIO()
                with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stop:
                    tool.main(self.argv + [option, "unexpected"])
                self.assertEqual(stop.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("exactly once", err.getvalue())
        self.native.assert_not_called()

    def test_simulated_success_and_exact_apple_policy(self):
        out = StringIO()
        with redirect_stdout(out):
            tool.main(self.argv)
        result = json.loads(out.getvalue())
        self.assertEqual(result["appleTeamId"], TEAM)
        self.assertEqual(result["version"], VERSION)
        self.assertEqual(result["bundleId"], BUNDLE)
        self.assertTrue(result["hardenedRuntime"])
        self.assertEqual(result["secureTimestamp"], "2023-03-08T20:26:40+00:00")
        self.assertEqual(result["notarization"], "recognized locally")
        self.assertEqual(result["mainExecutableSha256"], hashlib.sha256(self.exe.read_bytes()).hexdigest())
        self.native.assert_called_once_with(self.app, (
            'anchor apple generic'
            ' and certificate 1[field.1.2.840.113635.100.6.2.6] exists'
            ' and certificate leaf[field.1.2.840.113635.100.6.1.13] exists'
            ' and certificate leaf[subject.OU] = "ABCDE12345"'
            ' and identifier "com.anticsdecoded.clearsign"'
            ' and info[CFBundleIdentifier] = "com.anticsdecoded.clearsign"'
            ' and info[CFBundleExecutable] = "clearsign-desktop"'
            ' and info[CFBundleShortVersionString] = "0.1.8"'
            ' and notarized'
        ))
        self.assertEqual(tool.VALIDATION, (1 << 29) | 0x99)

    def test_simulated_invalid_identity_resources_or_ticket(self):
        for reason in ("wrong Team ID", "wrong issuer", "resource mismatch", "ticket unavailable"):
            with self.subTest(reason=reason):
                self.native.side_effect = ValueError(reason)
                self.reject(reason)

    def test_simulated_adhoc_timestamp_and_runtime_failures(self):
        for flags, stamp, error in ((0x20002, None, "ad hoc"), (0x10002, 12, "ad hoc"),
                                    (0x30000, 12, "linker"), (0, 12, "runtime"),
                                    (0x10000, None, "timestamp")):
            with self.subTest(flags=flags):
                self.native.return_value = flags, stamp
                self.reject(error)

    def test_reject_invalid_inputs_before_native_validation(self):
        with patch.object(tool.sys, "platform", "linux"):
            self.reject("requires macOS")
        for team in ("abcde12345", "ABCDE1234", 'ABCDE1234"', "ABCDE12345\n"):
            self.reject("Team ID", [*self.argv[:2], team, *self.argv[3:]])
        for version in ("v0.1.8", "0.1", '0.1.8"', "0.1.8\n"):
            self.reject("version", [*self.argv[:-1], version])
        self.reject("app bundle", [str(self.root), *self.argv[1:]])
        self.native.assert_not_called()

    def test_metadata_must_match_independent_pins(self):
        for key, value in (("CFBundleIdentifier", "com.example.other"),
                           ("CFBundleShortVersionString", "0.1.9"),
                           ("CFBundleExecutable", "another"), ("CFBundlePackageType", "BNDL")):
            with self.subTest(key=key):
                self.plist.write_bytes(plistlib.dumps(self.meta | {key: value}))
                self.reject("metadata")
        for bad in (b"malformed", b'<?xml version="1.0"?><plist>'):
            self.plist.write_bytes(bad)
            self.reject("invalid Info.plist")
        self.plist.write_bytes(bytes(1024 * 1024 + 1))
        self.reject("oversized")
        self.native.assert_not_called()

    def test_wrong_or_universal_header(self):
        for header in (b"short", bytes.fromhex("cafebabe") + bytes(28)):
            self.exe.write_bytes(header)
            self.reject("thin arm64")
        self.native.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Windows links may require privileges")
    def test_links_on_bundle_and_input_paths(self):
        for target in (self.plist, self.exe, self.exe.parent, self.plist.parent, self.app):
            with self.subTest(name=target.name):
                saved = target.rename(self.root / "saved")
                target.symlink_to(saved)
                self.reject("link")
                target.unlink()
                saved.rename(target)
        self.native.assert_not_called()

    def test_changed_executable_refused(self):
        def mutate(*args):
            self.exe.write_bytes(self.exe.read_bytes() + b"different")
            return 0x10000, 700000000.0

        self.native.side_effect = mutate
        self.reject("changed during verification")


@unittest.skipUnless(sys.platform == "darwin", "requires macOS")
class AppleTools(Fixture):
    def test_simulated_signing_details_with_real_core_foundation_types(self):
        # Synthetic fields only. No signature validation is simulated here.
        cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
        ptr = c.c_void_p
        release = tool.bind(cf, "CFRelease", None, ptr)
        make_number = tool.bind(cf, "CFNumberCreate", ptr, ptr, c.c_long, ptr)
        make_date = tool.bind(cf, "CFDateCreate", ptr, ptr, c.c_double)
        make_dict = tool.bind(cf, "CFDictionaryCreate", ptr, ptr, ptr, ptr, c.c_long, ptr, ptr)

        def owned(obj):
            self.assertTrue(obj)
            self.addCleanup(release, obj)
            return obj

        flags = owned(make_number(None, 4, c.byref(c.c_int64(0x10000))))
        date = owned(make_date(None, 700000000.0))

        def details(time_key, value):
            keys = (ptr * 2)(ptr.in_dll(sec, "kSecCodeInfoFlags"), ptr.in_dll(sec, time_key))
            values = (ptr * 2)(flags, value)
            info = owned(make_dict(None, keys, values, 2, None, None))
            return tool.signing_details(cf, sec, info)

        self.assertEqual(details("kSecCodeInfoTimestamp", date), (0x10000, 700000000.0))
        with self.assertRaisesRegex(ValueError, "Timestamp"):
            details("kSecCodeInfoTime", date)  # signer-supplied time alone
        with self.assertRaisesRegex(ValueError, "Timestamp"):
            details("kSecCodeInfoTimestamp", flags)  # wrong native type

    def test_apple_can_compile_requirement(self):
        result = subprocess.run(["/usr/bin/csreq", "-r", "=" + tool.requirement(TEAM, VERSION), "-t"],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("notarized", result.stdout)

    def test_real_static_verifier_rejects_unsigned_inert_fixture(self):
        result = subprocess.run([sys.executable, "-I", "-S", "-B", tool.__file__, *self.argv],
                                cwd=self.root, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"SecStaticCodeCreateWithPath failed|static signature, identity")

    def test_apple_validation_flags_on_unsigned_data(self):
        # A malformed bundle can fail at creation. Plain data reaches validation.
        unsigned = self.root / "inert.txt"
        unsigned.write_bytes(b"unsigned inert text")
        with self.assertRaisesRegex(ValueError, r"static signature.*-67062"):  # errSecCSUnsigned
            tool.static_evidence(unsigned, tool.requirement(TEAM, VERSION))


if __name__ == "__main__":
    unittest.main()
