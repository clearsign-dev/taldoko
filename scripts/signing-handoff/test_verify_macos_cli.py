"""Inert header fixtures. Only simulated native checks can return success."""

from contextlib import nullcontext, redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import verify_macos_cli as tool


TEAM = "ABCDE12345"
POLICY = (
    'anchor apple generic'
    ' and certificate 1[field.1.2.840.113635.100.6.2.6] exists'
    ' and certificate leaf[field.1.2.840.113635.100.6.1.13] exists'
    ' and certificate leaf[subject.OU] = "ABCDE12345"'
    ' and identifier "com.taldoko.cli" and notarized'
)
GOOD = (0x10000, 700000000.0)


def simulated_file_identity():
    # These fixtures simulate Darwin on Windows. A path and an open handle
    # there can return different timestamps for a freshly written file.
    # Keep the real file ID, mode, links and length in the simulation.
    if os.name != "nt":
        return nullcontext()

    def windows_identity(info):
        return info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size

    return patch.object(tool, "identity", windows_identity)


class FileIdentity(unittest.TestCase):
    def test_native_identity_compares_all_fields(self):
        fields = dict(st_dev=1, st_ino=2, st_mode=3, st_nlink=1, st_size=70,
                      st_mtime_ns=100, st_ctime_ns=200, st_flags=0)
        original = tool.identity(SimpleNamespace(**fields))
        for name in fields:
            with self.subTest(field=name):
                changed = {**fields, name: fields[name] + 1}
                self.assertNotEqual(original, tool.identity(SimpleNamespace(**changed)))


class Pair(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.arm = self.root / "arm copy" / "clearsign"
        self.intel = self.root / "intel copy" / "clearsign"
        for path, cpu in ((self.arm, 0x0100000C), (self.intel, 0x01000007)):
            path.parent.mkdir()
            # No instructions, entry point, signature, or load commands.
            path.write_bytes(struct.pack("<8I", 0xfeedfacf, cpu, 0, 2, 0, 0, 0, 0) + bytes(32))
        self.a = hashlib.sha256(self.arm.read_bytes()).hexdigest()
        self.b = hashlib.sha256(self.intel.read_bytes()).hexdigest()
        self.args = ["--apple-team-id", TEAM, "--aarch64", str(self.arm), "--aarch64-sha256", self.a,
                     "--x86-64", str(self.intel), "--x86-64-sha256", self.b]

    def invoke(self, args=None, *, error=None, code=1):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            if error:
                with self.assertRaises(SystemExit) as stop:
                    tool.main(self.args if args is None else args)
                self.assertEqual(stop.exception.code, code)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(error, err.getvalue())
                self.assertNotIn(str(self.root), err.getvalue())
            else:
                tool.main(self.args if args is None else args)
                self.assertEqual(err.getvalue(), "")
                return out.getvalue()


class Simulated(Pair):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.enterContext(simulated_file_identity())
        self.volume = self.enterContext(patch.object(tool, "mount_flags", return_value=0x1001))
        self.native = self.enterContext(patch.object(tool.apple, "static_evidence", return_value=GOOD))

    def test_exact_report_requirements_and_file_urls(self):
        self.native.side_effect = [GOOD, (0x10000, 700000001.5)]
        output = self.invoke()
        self.assertEqual(self.native.call_args_list, [
            call(self.arm, POLICY, is_directory=False), call(self.intel, POLICY, is_directory=False)])
        self.assertTrue(tool.apple.VALIDATION & (1 << 29))
        self.assertEqual(self.volume.call_count, 4)
        shared = {"hardenedRuntime": True, "notarization": "recognized locally"}
        expected = {
            "format": "taldoko-mac-cli-report-v1", "appleTeamId": TEAM,
            "identifier": "com.taldoko.cli", "releaseAuthorized": False,
            "programs": {
                "aarch64-apple-darwin": dict(shared, sha256=self.a, secureTimestamp="2023-03-08T20:26:40+00:00"),
                "x86_64-apple-darwin": dict(shared, sha256=self.b, secureTimestamp="2023-03-08T20:26:41.500000+00:00"),
            },
        }
        self.assertEqual(output, json.dumps(expected, sort_keys=True, separators=(",", ":")) + "\n")

    def test_missing_duplicate_and_abbreviated_options(self):
        for i in range(0, len(self.args), 2):
            self.invoke(self.args[:i] + self.args[i+2:], error="required", code=2)
            self.invoke(self.args + self.args[i:i+2], error="exactly once", code=2)
        self.invoke(["--apple-team", *self.args[1:]], error="required", code=2)
        self.native.assert_not_called()

    def test_host_and_pins_before_reading(self):
        for host in ("win32", "linux"):
            with patch.object(sys, "platform", host):
                self.invoke(error="requires macOS")
        for index, value, message in ((1, TEAM.lower(), "Team ID"), (1, TEAM+"\n", "Team ID"),
                                      (5, self.a.upper(), "SHA-256"), (9, "f"*63, "SHA-256"),
                                      (9, self.a, "distinct")):
            args = self.args.copy()
            args[index] = value
            self.invoke(args, error=message)
        self.volume.assert_not_called()
        self.native.assert_not_called()

    def test_both_digests_checked_before_native(self):
        for index in (5, 9):
            args = self.args.copy()
            args[index] = "d" * 64
            self.invoke(args, error="mismatch")
        self.native.assert_not_called()

    def test_wrong_target_fat_short_or_non_executable(self):
        arm = self.arm.read_bytes()
        for bad in (arm, b"\xca\xfe\xba\xbe" + bytes(60), b"short",
                    self.intel.read_bytes()[:12] + bytes(52)):
            self.intel.write_bytes(bad)
            self.invoke(error="architecture")
        self.native.assert_not_called()

    def test_local_immutable_files_required(self):
        for flags, reason in ((1, "local volume"), (0x1000, "immutable")):
            self.volume.return_value = flags
            self.invoke(error=reason)
        self.native.assert_not_called()

    def test_relative_traversal_missing_empty_and_directory(self):
        for path, reason in (("relative", "absolute"), (self.root / ".." / "item", "absolute"),
                             (self.root, "regular"), (self.root / "missing", "failed")):
            self.invoke([*self.args[:3], str(path), *self.args[4:]], error=reason)
        self.arm.write_bytes(b"")
        self.invoke(error="regular")
        self.native.assert_not_called()

    def test_hard_link(self):
        os.link(self.arm, self.root / "other")
        self.invoke(error="one link")
        self.native.assert_not_called()

    @unittest.skipIf(os.name == "nt", "creating links may require Windows privileges")
    def test_links_and_special_file(self):
        for path in (self.arm, self.arm.parent):
            saved = path.rename(self.root / "saved")
            path.symlink_to(saved)
            self.invoke(error="link")
            path.unlink()
            saved.rename(path)
        self.arm.unlink()
        os.mkfifo(self.arm)
        self.invoke(error="regular")
        self.native.assert_not_called()

    def test_second_failure_never_reports_first_success(self):
        for response, reason in (((0x10002, 1), "ad hoc"), ((0x30000, 1), "linker"),
                                 ((0, 1), "runtime"), ((0x10000, None), "timestamp"),
                                 (ValueError("wrong publisher"), "publisher"),
                                 (ValueError("missing ticket"), "ticket")):
            self.native.side_effect = [GOOD, response]
            self.invoke(error=reason)

    def test_change_during_second_validation(self):
        def mutate(path, policy, *, is_directory):
            if path == self.intel:
                self.arm.write_bytes(self.arm.read_bytes() + b"changed")
            return GOOD

        self.native.side_effect = mutate
        self.invoke(error="mismatch")

    def test_replacement_even_with_same_bytes(self):
        def replace(path, policy, *, is_directory):
            fresh = self.root / "new"
            fresh.write_bytes(path.read_bytes())
            fresh.replace(path)
            return GOOD

        self.native.side_effect = replace
        self.invoke(error="changed during verification")


class Command(Pair):
    def setUp(self):
        super().setUp()
        folder = self.root / "tools" / "signing-handoff"
        folder.mkdir(parents=True)
        for name in ("verify_macos_cli.py", "verify_macos_app.py", "../verify_cli_archives.py"):
            (folder / name).write_bytes((Path(tool.__file__).parent / name).read_bytes())
        self.script = folder / "verify_macos_cli.py"

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-ISB", self.script, *args],
                              cwd=self.root, capture_output=True, timeout=20)

    def test_isolated_help_is_not_a_report(self):
        result = self.run_script("--help")
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertIn(b"--x86-64-sha256", result.stderr)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS")
    def test_native_refusal_of_immutable_unsigned_programs(self):
        for path in (self.arm, self.intel):
            flags = path.stat().st_flags
            self.addCleanup(os.chflags, path, flags)
            os.chflags(path, flags | stat.UF_IMMUTABLE)
        result = self.run_script(*self.args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        refusal = r"SecStaticCodeCreateWithPath failed|static signature, identity"
        self.assertRegex(result.stderr.decode(), refusal)
        # The CLI stops on the first rejection. Check Intel separately.
        with self.assertRaisesRegex(ValueError, refusal):
            tool.apple.static_evidence(self.intel, POLICY, is_directory=False)


if __name__ == "__main__":
    unittest.main()
