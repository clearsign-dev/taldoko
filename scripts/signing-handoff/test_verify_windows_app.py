"""Inert installed-file fixtures. All successful trust responses are simulated."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path, PureWindowsPath
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

import verify_windows_app as tool


LEAF = "AB" * 20
NAME = "clearsign-desktop.exe"


def image():
    # Minimal PE32+ headers with one empty section. No code or signature.
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    struct.pack_into("<4sHH12xHH", data, 128, b"PE\0\0", 0x8664, 1, 240, 0x22)
    struct.pack_into("<H", data, 152, 0x20B)
    struct.pack_into("<I", data, 152 + 108, 16)
    return bytes(data)


class Fixture(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.msi = root / "MSI copy" / NAME
        self.nsis = root / "NSIS copy" / NAME
        for path in (self.msi, self.nsis):
            path.parent.mkdir()
            path.write_bytes(image())
        self.digest = hashlib.sha256(image()).hexdigest()
        self.argv = ["--msi-exe", str(self.msi), "--nsis-exe", str(self.nsis),
                     "--reviewed-exe-sha256", self.digest, "--windows-thumbprint", LEAF.lower()]


class SimulatedTrust(Fixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(tool.sys, "platform", "win32"))
        self.enterContext(patch.object(tool, "local_drive"))
        self.native = self.enterContext(patch.object(tool.handoff, "authenticode_thumbprint",
                                                     return_value=LEAF))

    def reject(self, message, argv=None, code=1):
        out, err = StringIO(), StringIO()
        with self.assertRaises(SystemExit) as exit_, redirect_stdout(out), redirect_stderr(err):
            tool.main(self.argv if argv is None else argv)
        self.assertEqual(exit_.exception.code, code)
        self.assertEqual(out.getvalue(), "")
        self.assertIn(message, err.getvalue())
        self.assertNotIn("private-directory", err.getvalue())

    def test_file_errors_omit_private_paths(self):
        with patch.object(tool, "verify",
                          side_effect=FileNotFoundError(2, "file unavailable", "private-directory")):
            self.reject("file unavailable")

    def test_both_installed_copies_required_and_reported_without_paths(self):
        out = StringIO()
        with redirect_stdout(out):
            tool.main(self.argv)
        self.assertEqual(self.native.call_args_list, [call(self.msi), call(self.nsis)])
        self.assertEqual(json.loads(out.getvalue()), {
            "executable": NAME, "architecture": "x64", "windowsCertificateThumbprint": LEAF,
            "installedExecutableSha256": {"msi": self.digest, "nsis": self.digest},
        })

    def test_platform_and_external_pins(self):
        with patch.object(tool.sys, "platform", "linux"):
            self.reject("requires Windows")
        for i in range(0, len(self.argv), 2):
            self.reject("required", self.argv[:i] + self.argv[i+2:], code=2)
            self.reject("exactly once", self.argv + self.argv[i:i+2], code=2)
        self.reject("SHA-256", [*self.argv[:5], "A" * 64, *self.argv[6:]])
        self.reject("thumbprint", [*self.argv[:-1], "G" * 40])
        self.reject("mismatch", [*self.argv[:5], "0" * 64, *self.argv[6:]])
        self.native.assert_not_called()

    def test_no_installers_aliases_links_or_unreviewed_second_file(self):
        for name in ("Taldoko.exe", "clearsign-desktop.EXE", "setup.exe", "Taldoko.msi"):
            self.reject(NAME, [*self.argv[:3], str(self.nsis.with_name(name)), *self.argv[4:]])
        self.reject("distinct", [*self.argv[:3], str(self.msi), *self.argv[4:]])
        self.nsis.write_bytes(image() + b"changed")
        self.reject("mismatch")
        self.nsis.unlink()
        os.link(self.msi, self.nsis)
        self.reject("regular file")
        self.native.assert_not_called()

    @unittest.skipIf(os.name == "nt", "creating symlinks may require privileges")
    def test_linked_parent_and_executable(self):
        directory = self.nsis.parent
        saved = directory.rename(directory.with_name("saved"))
        directory.symlink_to(saved, target_is_directory=True)
        self.reject("without links")
        directory.unlink()
        directory.mkdir()
        self.nsis.symlink_to(self.msi)
        self.reject("regular file")
        self.native.assert_not_called()

    def test_invalid_pe_even_with_matching_pin(self):
        for offset, value in [(0, b"XX"), (60, b"\xff" * 4), (128, b"XX"), (132, b"\x64\xaa"),
                              (134, b"\0\0"), (148, b"\x70\0"), (150, b"\x02\x20"),
                              (150, b"\x02\x10"), (150, b"\x02\x01"), (150, b"\0\0"),
                              (152, b"\x0b\x01"), (260, b"\xff")]:
            with self.subTest(offset=offset, value=value):
                body = image()[:offset] + value + image()[offset+len(value):]
                self.msi.write_bytes(body)
                self.reject("invalid" if offset not in (128, 132, 150) else "x64",
                            [*self.argv[:5], hashlib.sha256(body).hexdigest(), *self.argv[6:]])
        for length in (1, 151, 263, 431):
            body = image()[:length]
            self.msi.write_bytes(body)
            self.reject("invalid", [*self.argv[:5], hashlib.sha256(body).hexdigest(), *self.argv[6:]])
        self.native.assert_not_called()

    def test_each_file_must_have_valid_publisher_and_timestamp(self):
        for result, reason in [("CD" * 20, "wrong Windows publisher"),
                               (ValueError("missing timestamp"), "missing timestamp"),
                               (OSError("trust unavailable"), "OSError")]:
            for answers in ([result], [LEAF, result]):
                self.native.side_effect = answers
                self.reject(reason)

    def test_change_to_first_file_during_second_check(self):
        def mutate(path):
            if path == self.nsis:
                self.msi.write_bytes(image() + b"changed")
            return LEAF
        self.native.side_effect = mutate
        self.reject("mismatch")

    def test_same_bytes_replaced_during_verification(self):
        def replace(path):
            if path == self.nsis:
                replacement = self.msi.with_suffix(".tmp")
                replacement.write_bytes(image())
                mtime = self.msi.stat().st_mtime_ns
                os.utime(replacement, ns=(mtime, mtime))
                replacement.replace(self.msi)
            return LEAF
        self.native.side_effect = replace
        self.reject("changed during verification")


class LocalPaths(unittest.TestCase):
    def test_no_shares_devices_relative_paths_or_streams(self):
        with patch.object(tool.c, "WinDLL", create=True) as dll:
            for name in ("//server/share/file", "//?/C:/file", "//./C:/file", "C:file",
                         "C:/dir/../file", "C:/dir:stream/file"):
                with self.assertRaisesRegex(ValueError, "absolute local"):
                    tool.local_drive(PureWindowsPath(name))
            dll.assert_not_called()
            drive = dll.return_value.GetDriveTypeW
            for kind in (0, 1, 4):
                drive.return_value = kind
                with self.assertRaisesRegex(ValueError, "local drive"):
                    tool.local_drive(PureWindowsPath("Z:/test/file"))
            drive.return_value = 3
            tool.local_drive(PureWindowsPath("C:/test/file"))
            drive.assert_called_with("C:\\")


@unittest.skipUnless(sys.platform == "win32", "requires Windows WinVerifyTrust")
class NativeRefusal(Fixture):
    def test_isolated_cli_rejects_unsigned_executable(self):
        run = subprocess.run([sys.executable, "-I", "-S", "-B", tool.__file__, *self.argv],
                             cwd=self.nsis.parent, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertIn("WinVerifyTrust failed", run.stderr)
