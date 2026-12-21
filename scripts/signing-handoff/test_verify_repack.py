"""Exercise the offline handoff with inert files. Successful trust decisions are simulated."""

from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
import plistlib
from pathlib import Path
import subprocess
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

import verify_repack as tool
from test_verify_windows_app import image


COMMIT = "1234abcd" * 5
TEAM = "ABCDE12345"
LEAF = "ABCD" * 10
VERSION = "0.1.8"
DMG = "Taldoko_0.1.8_aarch64.dmg"
MSI = "Taldoko_0.1.8_x64_en-US.msi"
EXE = "Taldoko_0.1.8_x64-setup.exe"


def put(path, data):
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()


class Repacking(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.original, self.packed, self.returned = (self.root / name for name in
                                                     ("candidate", "packed", "returned"))
        self.original.mkdir()
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        self.mac_app = self.root / "Taldoko.app"
        self.mac_app.mkdir()
        self.msi = self.root / "MSI" / "clearsign-desktop.exe"
        self.nsis = self.root / "NSIS" / "clearsign-desktop.exe"
        self.msi.parent.mkdir()
        self.nsis.parent.mkdir()
        release = tool.prepare_request.release_manifest
        for name in release.required_assets(VERSION):
            put(self.original / name, b"candidate " + name.encode())
        put(self.original / "Taldoko.spdx.json", {
            "spdxVersion": "SPDX-2.3", "SPDXID": "SPDXRef-DOCUMENT",
            "packages": [{"name": "clearsign-desktop", "versionInfo": VERSION}],
        })
        release.manifest(self.original, VERSION, COMMIT)
        self.sums = sha256((self.original / "SHA256SUMS").read_bytes()).hexdigest()
        self.build(sys.platform != "win32")

    def build(self, mac):
        self.mac = mac
        self.names = [DMG] if mac else [MSI, EXE]
        self.packed = self.root / ("mac inputs" if mac else "win inputs")
        self.returned = self.root / ("mac returns" if mac else "win returns")
        self.packed.mkdir(exist_ok=True)
        self.returned.mkdir(exist_ok=True)
        self.common = {"commit": COMMIT, "version": VERSION, "reviewedSumsSha256": self.sums,
                       "host": "macOS" if mac else "Windows",
                       "appleTeamId" if mac else "windowsCertificateThumbprint": TEAM if mac else LEAF}
        packed, original, pairs = {}, {}, {}
        for name in self.names:
            original[name] = sha256((self.original / name).read_bytes()).hexdigest()
            packed[name] = put(self.packed / name, b"repacked " + name.encode())
            final = put(self.returned / name, b"inert outer " + name.encode())
            pairs[name] = {"inputSha256": packed[name], "outputSha256": final}
        self.app = put(self.packed / "after.bin", b"simulated publisher app")
        self.packing = {
            **self.common, "format": "taldoko-packing-v1", "originalInstallers": original,
            "packedInstallers": packed, "inputMainSha256": put(self.packed / "before.bin", b"original app"),
            "signedMainSha256": self.app,
            "packagingReviewSha256": put(self.packed / "packaging-review", b"inert packaging record"),
        }
        self.receipt = {**self.common, "format": "taldoko-repacked-return-v1", "artifacts": pairs}
        self.original_main = self.packing["inputMainSha256"]
        self.app_receipt = {**self.common, "format": "taldoko-app-return-v1",
                            "inputMainSha256": self.original_main, "signedMainSha256": self.app}
        self.repin()

    def repin(self):
        self.app_pin = put(self.packed / "app-receipt.json", self.app_receipt)
        self.packing["appReceiptSha256"] = self.app_pin
        self.pack_pin = put(self.packed / "packing.json", self.packing)
        self.receipt["packingSha256"] = self.pack_pin
        self.receipt_pin = put(self.returned / "receipt.json", self.receipt)

    def args(self):
        captures = (["--apple-team-id", TEAM, "--mac-app", str(self.mac_app)] if self.mac else
                    ["--windows-thumbprint", LEAF.lower(), "--msi-exe", str(self.msi), "--nsis-exe", str(self.nsis)])
        return [str(self.original), str(self.packed), str(self.returned), "--commit", COMMIT,
                "--reviewed-sums-sha256", self.sums, "--packing-sha256", self.pack_pin,
                "--receipt-sha256", self.receipt_pin, "--original-main-sha256", self.original_main,
                "--app-receipt-sha256", self.app_pin, "--scratch", str(self.scratch), *captures]

    def invoke(self, reason=None, args=None, side_effect=None):
        out, err = StringIO(), StringIO()
        mac = self.mac
        host, app_tool = (("darwin", tool.verify_macos_app) if mac else ("win32", tool.verify_windows_app))
        native = "check_macos" if mac else "check_windows"
        with (redirect_stdout(out), redirect_stderr(err), patch.object(sys, "platform", host),
              patch.object(tool.handoff, native) as outer,
              patch.object(app_tool, "verify", side_effect=side_effect,
                           return_value={"mainExecutableSha256": self.app}) as app):
            if reason:
                with self.assertRaises(SystemExit) as stop:
                    tool.main(self.args() if args is None else args)
                self.assertNotEqual(stop.exception.code, 0)
                self.assertEqual(out.getvalue(), "")
                self.assertRegex(err.getvalue(), reason)
                return
            tool.main(self.args() if args is None else args)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(outer.call_count, len(self.names))
            for call in outer.call_args_list:
                snapshot, identity = call.args
                self.assertEqual(identity, TEAM if mac else LEAF)
                self.assertNotEqual(snapshot.parent, self.returned)
                self.assertFalse(snapshot.exists())
            if args and "--outer-only" in args:
                app.assert_not_called()
            elif mac:
                app.assert_called_once_with(self.mac_app, TEAM, VERSION)
            else:
                app.assert_called_once_with(self.msi, self.nsis, self.app, LEAF)
            return json.loads(out.getvalue())

    def test_both_platforms_retain_every_link_without_approving_release(self):
        for mac in (True, False):
            self.build(mac)
            result = self.invoke()
            self.assertEqual(result["packing"], self.packing)
            self.assertEqual(result["receipt"], self.receipt)
            self.assertEqual(result["packingSha256"], self.pack_pin)
            self.assertEqual(result["receiptSha256"], self.receipt_pin)
            self.assertIs(result["custodyVerified"], False)
            self.assertIs(result["releaseAuthorized"], False)

    def test_pins_and_platform_captures_must_be_unambiguous(self):
        for mac in (True, False):
            self.build(mac)
            args = self.args()
            for index in range(3, len(args), 2):
                self.invoke("exactly once", args + args[index:index+2])
                self.invoke("required|captures", args[:index] + args[index+2:])
            self.invoke("captures", args + (["--msi-exe", "x"] if mac else ["--mac-app", "x"]))
            for index in (4, 6, 8, 10, 12, 14, 18):
                bad = args.copy()
                bad[index] = ("B" if index == 18 else "f") * len(bad[index])
                self.invoke("differs|mismatch", bad)

    def test_tampering_at_every_stage_stops_review(self):
        self.build(False)
        for p in (self.original / "taldoko.html", self.original / MSI, self.original / "BUILD-METADATA.json",
                  self.packed / "packaging-review", self.packed / "before.bin", self.packed / "after.bin",
                  self.packed / EXE, self.packed / MSI, self.packed / "packing.json",
                  self.packed / "app-receipt.json",
                  self.returned / EXE, self.returned / MSI, self.returned / "receipt.json"):
            with self.subTest(path=p.name):
                raw = p.read_bytes()
                put(p, raw + b"x")
                self.invoke("mismatch")
                put(p, raw)

    def test_cross_run_or_wrong_publisher_even_with_fresh_record_hashes(self):
        for record in (self.app_receipt, self.packing, self.receipt):
            for key in (*self.common, "format", "unexpected"):
                with self.subTest(key=key):
                    original = dict(record)
                    record[key] = "x"
                    self.repin()
                    self.invoke("differs")
                    record.clear()
                    record.update(original)
        self.packing["originalInstallers"][self.names[0]] = "f" * 64
        self.repin()
        self.invoke("differs")

    def test_mixing_original_and_repacked_installers_is_refused(self):
        self.build(False)
        original = self.packing["originalInstallers"][MSI]
        pair = self.receipt["artifacts"][MSI]
        pair["inputSha256"] = original
        self.repin()
        self.invoke("unapproved")
        self.packing["packedInstallers"][MSI] = original
        self.repin()
        self.invoke("reused")
        self.build(False)
        self.receipt["artifacts"][EXE]["outputSha256"] = self.receipt["artifacts"][MSI]["outputSha256"]
        self.repin()
        self.invoke("reused")

    def test_incomplete_return_and_duplicate_json_keys(self):
        self.build(False)
        del self.receipt["artifacts"][EXE]
        self.repin()
        self.invoke("wrong returned")
        path = self.packed / "packing.json"
        self.pack_pin = put(path, b'{"version":"x",' + path.read_bytes()[1:])
        self.invoke("duplicate JSON")

    def test_extra_missing_and_linked_inputs(self):
        for root in (self.packed, self.returned):
            extra = root / "surplus"
            put(extra, b"extra")
            self.invoke("file set")
            extra.unlink()
        self.build(False)
        (self.returned / MSI).unlink()
        self.invoke("file set")
        os.link(self.returned / EXE, self.returned / MSI)
        self.invoke("regular file")

    def test_wrong_original_and_repacked_app_bytes(self):
        self.build(True)
        self.invoke("main differs", side_effect=lambda *args: {"mainExecutableSha256": "c" * 64})
        self.packing["signedMainSha256"] = self.packing["inputMainSha256"]
        self.app_receipt["signedMainSha256"] = self.packing["inputMainSha256"]
        self.repin()
        self.invoke("reused")

    def test_reject_persistent_changes_during_app_verification(self):
        def changed(*args):
            put(self.returned / self.names[0], b"changed")
            return {"mainExecutableSha256": self.app}
        self.invoke("mismatch", side_effect=changed)

    def test_outer_check_never_implies_app_or_release_approval(self):
        for mac in (True, False):
            self.build(mac)
            outer = self.args()[:19] + ["--outer-only"]
            report = self.invoke(args=outer)
            self.assertEqual(report["format"], "taldoko-outer-report-v1")
            self.assertIsNone(report["app"])
            self.assertIs(report["releaseAuthorized"], False)
            self.assertIs(report["custodyVerified"], False)
            self.assertEqual(list(self.scratch.iterdir()), [])
            self.invoke("once", outer + ["--outer-only"])
            self.invoke("captures", self.args() + ["--outer-only"])

    def test_trusted_roots_and_scratch_must_be_distinct(self):
        args = self.args()
        for root in (self.packed, self.returned, self.original, self.root):
            args[16] = str(root)
            self.invoke("distinct|separate", args)
        args[16] = "./scratch"
        self.invoke("absolute", args)

    def test_scratch_cannot_touch_captures_even_before_installer_staging(self):
        for mac in (True, False):
            self.build(mac)
            for option in (["--mac-app"] if mac else ["--msi-exe", "--nsis-exe"]):
                for relation in ("equal", "inside", "contains"):
                    with self.subTest(option=option, relation=relation):
                        args = self.args()
                        index = args.index(option) + 1
                        captured = Path(args[index]) if mac else Path(args[index]).parent
                        if relation == "contains":
                            nested = self.scratch / captured.name
                            nested.mkdir()
                            args[index] = str(nested if mac else nested / Path(args[index]).name)
                        else:
                            scratch = captured if relation == "equal" else captured / "workspace"
                            scratch.mkdir(exist_ok=True)
                            args[args.index("--scratch") + 1] = str(scratch)
                        with patch.object(tool.handoff, "check_installers") as stage:
                            self.invoke("separate|distinct", args)
                            stage.assert_not_called()

    def test_capture_roots_must_be_independent(self):
        self.build(False)
        args = self.args()
        args[-1] = str(self.msi)
        with patch.object(tool.handoff, "check_installers") as stage:
            self.invoke("distinct", args)
            stage.assert_not_called()

    def test_unused_bytes_cannot_be_presented_as_packaging_evidence(self):
        self.build(True)
        for name, field in (("packaging-review", "packagingReviewSha256"),
                            ("before.bin", "inputMainSha256")):
            for original in ("SHA256SUMS", "taldoko.html"):
                self.build(True)
                digest = put(self.packed / name, (self.original / original).read_bytes())
                self.packing[field] = digest
                if name == "before.bin":
                    self.original_main = digest
                    self.app_receipt[field] = digest
                self.repin()
                with patch.object(tool.handoff, "check_installers") as called:
                    self.invoke("reused")
                    called.assert_not_called()

    def test_direct_and_repacked_receipts_are_never_interchangeable(self):
        self.build(True)
        with self.assertRaisesRegex(ValueError, "receipt does not match"):
            tool.handoff.validate_return(SimpleNamespace(
                reviewed=self.original, returned=self.returned, reviewed_sums_sha256=self.sums,
                receipt_sha256=self.receipt_pin), True)
        self.receipt = {key: self.receipt[key] for key in
                        ("commit", "version", "reviewedSumsSha256", "artifacts")}
        self.receipt["format"] = "clearsign-installer-return-v1"
        self.receipt["artifacts"][DMG]["inputSha256"] = self.packing["originalInstallers"][DMG]
        self.receipt_pin = put(self.returned / "receipt.json", self.receipt)
        self.invoke("receipt differs")

    def test_six_file_offline_copy_displays_help_to_stderr(self):
        folder = self.root / "trusted" / "signing-handoff"
        folder.mkdir(parents=True)
        for name in ("../release_manifest.py", "prepare_request.py", "verify_return.py",
                     "verify_repack.py", "verify_macos_app.py", "verify_windows_app.py"):
            put(folder / name, (Path(tool.__file__).parent / name).read_bytes())
        result = subprocess.run([sys.executable, "-ISB", folder / "verify_repack.py", "--help"],
                                cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertIn(b"--outer-only", result.stderr)

    def test_real_mac_app_checks_with_simulated_security_framework(self):
        self.build(True)
        contents = self.mac_app / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        main = bytes.fromhex("cffaedfe0c0000010000000002000000") + bytes(16)
        put(contents / "MacOS" / "clearsign-desktop", main)
        self.app_receipt["signedMainSha256"] = self.packing["signedMainSha256"] = put(
            self.packed / "after.bin", main)
        self.repin()
        info = dict(CFBundleIdentifier="com.anticsdecoded.clearsign", CFBundleShortVersionString=VERSION,
                    CFBundleExecutable="clearsign-desktop", CFBundlePackageType="APPL")
        put(contents / "Info.plist", plistlib.dumps(info))
        with (patch.object(sys, "platform", "darwin"),
              patch.object(tool.handoff, "check_static_code", return_value=True),
              patch.object(tool.verify_macos_app, "static_evidence") as native):
            native.return_value = (0x10000, 700000000.0)
            with redirect_stdout(StringIO()) as out:
                tool.main(self.args())
            result = json.loads(out.getvalue())
            self.assertEqual(result["app"]["mainExecutableSha256"], sha256(main).hexdigest())
            self.assertEqual(result["app"]["appleTeamId"], TEAM)
            self.assertTrue(result["app"]["hardenedRuntime"])
            self.assertEqual(result["app"]["notarization"], "recognized locally")
            self.assertEqual(result["app"]["secureTimestamp"], "2023-03-08T20:26:40+00:00")
            for reason, response in (("runtime", (0, 700000000.0)), ("timestamp", (0x10000, None)),
                                     ("notarization", ValueError("missing notarization"))):
                native.side_effect = response if isinstance(response, ValueError) else None
                native.return_value = response
                self.reject_cli(reason)
            native.side_effect = None
            put(contents / "Info.plist", plistlib.dumps(dict(info, CFBundleShortVersionString="0.1.7")))
            self.reject_cli("metadata")

    def reject_cli(self, reason, args=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stop:
            tool.main(self.args() if args is None else args)
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn(reason, err.getvalue())

    def test_windows_installed_copies_use_one_signed_hash(self):
        self.build(False)
        self.packing["signedMainSha256"] = self.app_receipt["signedMainSha256"] = put(
            self.packed / "after.bin", image())
        self.repin()
        args = self.args()
        for index in (-3, -1):
            path = self.root / str(index) / "clearsign-desktop.exe"
            path.parent.mkdir()
            put(path, image())
            args[index] = str(path)
        with (patch.object(sys, "platform", "win32"),
              patch.object(tool.handoff, "authenticode_thumbprint", return_value=LEAF) as outer,
              patch.object(tool.verify_windows_app, "local_drive"),
              patch.object(tool.verify_windows_app.handoff, "authenticode_thumbprint",
                           return_value=LEAF) as inner):
            with redirect_stdout(StringIO()) as out:
                tool.main(args)
            result = json.loads(out.getvalue())
            self.assertEqual(outer.call_count, 2)
            self.assertEqual(inner.call_count, 2)
            self.assertEqual(result["app"]["installedExecutableSha256"], {
                "msi": sha256(image()).hexdigest(), "nsis": sha256(image()).hexdigest()})
            put(Path(args[-1]), image() + b"changed")
            self.reject_cli("mismatch", args)

    def test_publisher_error_or_changed_installer_never_reaches_inner_code(self):
        self.build(True)
        with (patch.object(sys, "platform", "darwin"),
              patch.object(tool.handoff, "check_static_code", return_value=False) as outer,
              patch.object(tool.verify_macos_app, "verify") as inner):
            self.reject_cli("timestamp")
            outer.assert_called_once()
            inner.assert_not_called()
            self.assertFalse(any(self.scratch.iterdir()))
            outer.reset_mock()
            put(self.packed / DMG, b"substitute")
            self.reject_cli("mismatch")
            outer.assert_not_called()
            inner.assert_not_called()

    def test_missing_original_cannot_leave_a_partial_report(self):
        self.build(True)
        (self.packed / "before.bin").unlink()
        with patch.object(sys, "platform", "darwin"):
            self.reject_cli("file set")
        self.build(True)
        self.packing["inputMainSha256"] = "e" * 64
        self.repin()
        self.invoke("packing record differs")

    def test_full_run_rechecks_the_original_during_app_inspection(self):
        self.build(True)
        def changed(*args):
            put(self.original / "taldoko.html", b"not the original")
            return {"mainExecutableSha256": self.app}
        self.invoke("mismatch", side_effect=changed)

    def test_native_refusal_stops_the_report(self):
        self.invoke("app rejected", side_effect=ValueError("app rejected"))

    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "native rejection needs a supported host")
    def test_isolated_process_refuses_unsigned_outer_before_app_check(self):
        result = subprocess.run([sys.executable, "-ISB", tool.__file__, *self.args()],
                                cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"signature or Developer ID" if self.mac else b"WinVerifyTrust failed", result.stderr)


if __name__ == "__main__":
    unittest.main()
