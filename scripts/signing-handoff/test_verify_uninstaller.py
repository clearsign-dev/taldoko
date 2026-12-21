"""Inert PE headers only. Successful Authenticode results are always simulated."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO, TextIOWrapper
import json
import os
from pathlib import Path, PureWindowsPath
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

import verify_uninstaller as tool


LEAF = "12AB" * 10


def image(x64=False):
    # Empty section, no instructions, entry point or signature.
    machine, kind, fixed, flags = (0x8664, 0x20B, 112, 0x22) if x64 else (0x14C, 0x10B, 96, 0x102)
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)
    struct.pack_into("<4sHH12xHH", data, 128, b"PE\0\0", machine, 1, fixed + 128, flags)
    struct.pack_into("<H", data, 152, kind)
    struct.pack_into("<I", data, 152 + fixed - 4, 16)
    return bytes(data)


def pin(path):
    return sha256(path.read_bytes()).hexdigest()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.setup = self.root / "final files" / "Taldoko_0.1.8_x64-setup.exe"
        self.uninstall = self.root / "NSIS capture" / "uninstall.exe"
        for path, data in ((self.setup, image(True)), (self.uninstall, image())):
            path.parent.mkdir()
            path.write_bytes(data)
        self.args = ["--setup", str(self.setup), "--uninstaller", str(self.uninstall),
                     "--setup-sha256", pin(self.setup), "--uninstaller-sha256", pin(self.uninstall),
                     "--windows-thumbprint", LEAF.lower()]

    def invoke(self, args=None, *, error=None, code=1):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            if error:
                with self.assertRaises(SystemExit) as stop:
                    tool.main(self.args if args is None else args)
                self.assertEqual(stop.exception.code, code)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(error, err.getvalue())
                return
            tool.main(self.args if args is None else args)
        self.assertEqual(err.getvalue(), "")
        return out.getvalue()

    def isolated(self, *args):
        return subprocess.run([sys.executable, "-ISB", tool.__file__, *args],
                              cwd=self.root, capture_output=True, timeout=30)


class Command(Fixture):
    def test_isolated_help_only_on_stderr(self):
        result = self.isolated("--help")
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertIn(b"--uninstaller-sha256", result.stderr)

    def test_entry_point_overrides_text_encoding_and_newlines(self):
        raw = BytesIO()
        with (TextIOWrapper(raw, encoding="utf-16", newline="\r\n") as out,
              redirect_stdout(out), redirect_stderr(StringIO()) as err,
              patch.object(sys, "argv", [tool.__file__, *self.args]),
              patch.object(sys, "dont_write_bytecode", True), patch.object(sys, "platform", "win32"),
              patch.object(tool.windows, "local_drive"), patch.object(tool.c, "WinDLL", create=True),
              patch.object(tool.handoff, "authenticode_thumbprint", return_value=LEAF)):
            runpy.run_path(tool.__file__, run_name="__main__")
            out.flush()
            line = raw.getvalue()
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(line, json.dumps(json.loads(line), separators=(",", ":")).encode("utf-8") + b"\n")


class Simulated(Fixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(sys, "platform", "win32"))
        self.drive = self.enterContext(patch.object(tool.windows, "local_drive"))
        self.hold = self.enterContext(patch.object(tool, "hold_read"))
        self.trust = self.enterContext(patch.object(tool.handoff, "authenticode_thumbprint",
                                                    return_value=LEAF))

    def test_exact_compact_report_and_order(self):
        expected = {"format": "taldoko-uninstaller-report-v1", "windowsCertificateThumbprint": LEAF,
                    "setupSha256": pin(self.setup), "uninstallerSha256": pin(self.uninstall),
                    "custodyVerified": False, "releaseAuthorized": False}
        self.assertEqual(self.invoke(), json.dumps(expected, separators=(",", ":")) + "\n")
        self.assertEqual(self.trust.call_args_list, [call(self.setup), call(self.uninstall)])
        self.assertEqual(self.hold.call_args_list, [call(self.setup), call(self.uninstall)])
        self.assertEqual(self.drive.call_args_list,
                         [call(self.setup), call(self.uninstall), call(self.uninstall), call(self.setup)])

    def test_x86_setup_and_x64_uninstaller(self):
        self.setup.write_bytes(image())
        self.uninstall.write_bytes(image(True))
        self.args[5], self.args[7] = self.args[7], self.args[5]
        self.assertEqual(json.loads(self.invoke())["uninstallerSha256"], pin(self.uninstall))

    def test_platform_options_and_pins(self):
        with patch.object(sys, "platform", "linux"):
            self.invoke(error="requires Windows")
        for i in range(0, len(self.args), 2):
            self.invoke(self.args[:i] + self.args[i+2:], error="required", code=2)
            self.invoke(self.args + self.args[i:i+2], error="exactly once", code=2)
        self.invoke(["--set", *self.args[1:]], error="required", code=2)
        for i, value, reason in ((5, "A"*64, "SHA-256"), (7, "a"*63, "SHA-256"),
                                 (7, self.args[5], "distinct"), (9, LEAF+" ", "thumbprint"),
                                 (9, "G"*40, "thumbprint"), (9, "a"*39, "thumbprint")):
            args = self.args.copy()
            args[i] = value
            self.invoke(args, error=reason)
        self.drive.assert_not_called()
        self.trust.assert_not_called()

    def test_wrong_names_and_case(self):
        for i, name, reason in ((1, "Taldoko_0.1.8_x64_en-US.msi", "NSIS"),
                                (1, "Taldoko_0.1.8_x64-setup.EXE", "NSIS"),
                                (3, "Uninstall.exe", "uninstall.exe"),
                                (3, "clearsign-desktop.exe", "uninstall.exe")):
            args = self.args.copy()
            args[i] = str(Path(args[i]).with_name(name))
            self.invoke(args, error=reason)
        self.trust.assert_not_called()
        self.uninstall.unlink()
        self.uninstall.with_name("UNINSTALL.EXE").write_bytes(image())
        self.invoke(error="filename case")

    def test_setup_must_pass_before_capture_is_opened(self):
        self.setup.write_bytes(image(True) + b"changed")
        self.invoke(error="mismatch")
        self.trust.assert_not_called()
        self.setup.write_bytes(image(True))
        self.trust.return_value = "F"*40
        self.invoke(error="publisher")
        self.assertNotIn(call(self.uninstall), self.drive.call_args_list)
        self.trust.assert_called_once_with(self.setup)

    def test_uninstaller_digest_before_its_signature(self):
        self.uninstall.write_bytes(image() + b"changed")
        self.invoke(error="mismatch")
        self.trust.assert_called_once_with(self.setup)

    def test_failure_of_either_signature_or_timestamp_stops_the_report(self):
        for response, reason in (("F"*40, "publisher"), (ValueError("missing timestamp"), "timestamp"),
                                 (OSError("unavailable"), "OSError")):
            for answers in ([response], [LEAF, response]):
                self.trust.side_effect = answers
                self.invoke(error=reason)

    def test_bad_pe_headers_despite_matching_hash(self):
        for offset, value, reason in ((0, b"NO", "DOS"), (60, b"\xff"*4, "offset"),
                                      (128, b"NO", "non-DLL"), (132, b"\x64\xaa", "x86"),
                                      (150, b"\x02\x20", "non-DLL"), (150, b"\x02\x10", "non-DLL"),
                                      (150, b"\0\0", "non-DLL"), (134, b"\0\0", "section"),
                                      (152, b"\x0b\x02", "optional"), (244, b"\xff", "optional"),
                                      (148, b"\xe0\x01", "section")):
            with self.subTest(offset=offset, value=value):
                data = bytearray(image())
                data[offset:offset+len(value)] = value
                self.uninstall.write_bytes(data)
                self.args[7] = pin(self.uninstall)
                self.trust.reset_mock()
                self.invoke(error=reason)
                self.trust.assert_called_once_with(self.setup)

    def test_missing_or_hard_linked_capture(self):
        os.link(self.uninstall, self.root / "copy")
        self.invoke(error="one link")
        self.uninstall.unlink()
        self.invoke(error="missing")

    @unittest.skipIf(os.name == "nt", "creating symlinks may require privileges")
    def test_linked_file_or_parent(self):
        real = self.uninstall.parent.rename(self.root / "saved")
        self.uninstall.parent.symlink_to(real, target_is_directory=True)
        self.invoke(error="junctions")
        self.uninstall.parent.unlink()
        self.uninstall.parent.mkdir()
        self.uninstall.symlink_to(real / self.uninstall.name)
        self.invoke(error="one link")

    def test_change_during_second_check(self):
        def change(path):
            if path == self.uninstall:
                target.write_bytes(target.read_bytes() + b"changed")
            return LEAF

        self.trust.side_effect = change
        for target in (self.setup, self.uninstall):
            original = target.read_bytes()
            self.invoke(error="mismatch")
            target.write_bytes(original)

    def test_replacement_with_identical_bytes(self):
        def replace(path):
            fresh = self.root / "new"
            fresh.write_bytes(path.read_bytes())
            fresh.replace(path)
            return LEAF

        self.trust.side_effect = replace
        self.invoke(error="changed during verification")


class LocalFiles(unittest.TestCase):
    def test_no_remote_paths_or_streams(self):
        with patch.object(tool.c, "WinDLL", create=True) as load:
            for path in ("//host/share/file", "//?/C:/file", "C:file", "C:/../file", "C:/file:stream"):
                with self.assertRaisesRegex(ValueError, "absolute local"):
                    tool.local_file(PureWindowsPath(path))
            load.assert_not_called()

    def test_read_only_sharing_and_cleanup(self):
        with patch.object(tool.c, "WinDLL", create=True) as library:
            kernel = library.return_value
            kernel.CreateFileW.return_value = tool.c.c_void_p(-1).value
            with self.assertRaisesRegex(ValueError, "cannot hold"), tool.hold_read("sample"):
                self.fail("invalid handle accepted")
            kernel.CloseHandle.assert_not_called()
            kernel.CreateFileW.return_value = 42
            with self.assertRaisesRegex(ValueError, "stopped"), tool.hold_read("sample"):
                raise ValueError("stopped")
            kernel.CreateFileW.assert_called_with("sample", 0x80000000, 1, None, 3, 0x00200000, None)
            kernel.CloseHandle.assert_called_once_with(42)


@unittest.skipUnless(sys.platform == "win32", "requires Windows WinVerifyTrust")
class NativeRefusal(Fixture):
    def test_unsigned_setup(self):
        result = self.isolated(*self.args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"WinVerifyTrust failed", result.stderr)

    def test_unsigned_uninstaller(self):
        native = tool.handoff.authenticode_thumbprint

        def trust(path):
            return LEAF if path == self.setup else native(path)

        with patch.object(tool.handoff, "authenticode_thumbprint", side_effect=trust):
            self.invoke(error="WinVerifyTrust failed")


if __name__ == "__main__":
    unittest.main()
