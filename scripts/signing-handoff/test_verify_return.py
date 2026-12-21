"""Benign offline fixtures. No build, signing, mounting or installer execution."""

from contextlib import redirect_stderr, redirect_stdout
import ctypes as c
import hashlib
from io import StringIO
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import verify_return as tool


TEAM = "ABCDE12345"
THUMBPRINT = "ABCD" * 10
DMG = "Taldoko_0.1.8_aarch64.dmg"
MSI = "Taldoko_0.1.8_x64_en-US.msi"
NSIS = "Taldoko_0.1.8_x64-setup.exe"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_bytes((json.dumps(value) + "\n").encode())


class ReturnTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.make_review("0.1.8", "Taldoko")
        self.make_return()

    def make_review(self, version, product):
        self.review = self.root / f"approved {product} {version}"
        self.review.mkdir()
        self.sums = self.review / "SHA256SUMS"
        self.metadata = self.review / "BUILD-METADATA.json"
        self.installers = [f"{product}_{version}_{suffix}" for suffix in
                           ("aarch64.dmg", "x64_en-US.msi", "x64-setup.exe")]
        self.meta = {"version": version, "commit": "a" * 40, "referenceType": "branch",
                     "releaseMode": "branch-candidate", "artifacts": sorted(self.installers)}
        for name in self.installers:
            (self.review / name).write_bytes(b"original " + name.encode())

    def make_return(self, mac=True):
        self.platform = "darwin" if mac else "win32"
        self.identity = ["--apple-team-id", TEAM] if mac else [
            "--windows-thumbprint", THUMBPRINT.lower()]
        self.returned = self.root / f"{self.review.name}-{self.platform}"
        self.returned.mkdir(exist_ok=True)
        self.receipt_file = self.returned / "receipt.json"
        write_json(self.metadata, self.meta)
        self.sums.write_bytes("".join(
            f"{digest(self.review / name)}  {name}\n"
            for name in (self.metadata.name, *self.installers)
        ).encode())
        self.review_pin = digest(self.sums)
        self.receipt = {
            "format": "clearsign-installer-return-v1",
            "version": self.meta["version"],
            "commit": "a" * 40,
            "reviewedSumsSha256": self.review_pin,
            "artifacts": {},
        }
        for name in (self.installers[:1] if mac else self.installers[1:]):
            path = self.returned / name
            path.write_bytes(b"inert return " + name.encode())
            self.receipt["artifacts"][name] = {
                "inputSha256": digest(self.review / name), "outputSha256": digest(path),
            }
        self.pin_receipt()

    def pin_receipt(self):
        write_json(self.receipt_file, self.receipt)
        self.receipt_pin = digest(self.receipt_file)

    def argv(self):
        return [str(self.review), str(self.returned), "--reviewed-sums-sha256",
                self.review_pin, "--receipt-sha256", self.receipt_pin, *self.identity]

    def invoke(self, error=None):
        out, err = StringIO(), StringIO()
        with (patch.object(sys, "platform", self.platform),
              redirect_stdout(out), redirect_stderr(err)):
            if error is None:
                tool.main(self.argv())
                self.assertEqual(err.getvalue(), "")
                return json.loads(out.getvalue())
            with self.assertRaises(SystemExit) as raised:
                tool.main(self.argv())
            self.assertNotEqual(raised.exception.code, 0)
            self.assertEqual(out.getvalue(), "")
            self.assertRegex(err.getvalue(), error)

    def reject_before_native(self, reason):
        with patch.object(tool, "check_macos") as mac, patch.object(tool, "check_windows") as win:
            self.invoke(reason)
            mac.assert_not_called()
            win.assert_not_called()

    def test_duplicate_review_pins_are_refused_before_native_checks(self):
        with patch.object(tool, "verify_return") as check:
            for mac in (True, False):
                self.make_return(mac)
                args = self.argv()
                for index in (2, 4, 6):
                    with self.subTest(host=self.platform, option=args[index]):
                        out, err = StringIO(), StringIO()
                        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as stop:
                            tool.main(args + args[index:index+2])
                        self.assertEqual(stop.exception.code, 2)
                        self.assertEqual(out.getvalue(), "")
                        self.assertIn("exactly once", err.getvalue())
            check.assert_not_called()

    def test_help_never_looks_like_a_report(self):
        for name in ("verify_return.py", "verify_macos_app.py", "verify_windows_app.py"):
            with self.subTest(name=name):
                script = Path(__file__).with_name(name)
                result = subprocess.run([sys.executable, "-I", "-S", "-B", script, "--help"],
                                        cwd=self.root, capture_output=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertIn(name.encode(), result.stderr)

    def test_current_and_historical_names_on_both_hosts(self):
        for version, product in [
            ("0.1.8", "Taldoko"), ("0.1.8-rc.1", "Taldoko"), ("0.1.10", "Taldoko"),
            ("0.2.0", "Taldoko"), ("1.0.0", "Taldoko"),
            ("0.1.7", "ClearSign"), ("0.1.7-rc.1", "ClearSign"), ("0.0.99", "ClearSign"),
        ]:
            if version != "0.1.8":
                self.make_review(version, product)
            for mac in (True, False):
                with self.subTest(version=version, mac=mac):
                    self.make_return(mac)
                    args = SimpleNamespace(reviewed=self.review, returned=self.returned,
                                           reviewed_sums_sha256=self.review_pin,
                                           receipt_sha256=self.receipt_pin)
                    self.assertEqual(tool.validate_return(args, mac), self.receipt)

    def test_alternate_prefix_is_never_a_fallback(self):
        for version, wrong in [("0.1.8", "ClearSign"), ("0.1.7", "Taldoko")]:
            self.make_review(version, wrong)
            for mac in (True, False):
                with self.subTest(version=version, mac=mac):
                    self.make_return(mac)
                    self.reject_before_native("wrong product")

    def test_no_mixed_prefix_in_review_directory_checksums_or_metadata(self):
        extra = self.review / "ClearSign_0.1.8_x64-setup.exe"
        extra.write_bytes(b"extra")
        self.reject_before_native("wrong product")
        extra.unlink()
        self.sums.write_bytes(self.sums.read_bytes() + b"b" * 64 + b"  ClearSign.spdx.json\n")
        self.receipt["reviewedSumsSha256"] = self.review_pin = digest(self.sums)
        self.pin_receipt()
        self.reject_before_native("wrong product")
        self.meta["artifacts"].append("clearsign.html")
        self.make_return()
        self.reject_before_native("wrong product")

    def test_mixed_windows_pair_in_receipt_or_on_disk_is_refused(self):
        self.make_return(mac=False)
        wrong = "ClearSign_0.1.8_x64-setup.exe"
        artifacts = self.receipt["artifacts"]
        artifacts[wrong] = artifacts.pop(NSIS)
        self.pin_receipt()
        self.reject_before_native("receipt artifact set")
        (self.returned / NSIS).rename(self.returned / wrong)
        self.reject_before_native("return file set")

    def test_mac_checks_exact_requirement_on_private_copy_without_changing_evidence(self):
        before = {p: p.read_bytes() for p in self.root.glob("*/*")}
        snapshots = []

        def check(path, requirement):
            self.assertNotEqual(path.parent, self.returned)
            self.assertEqual(path.name, DMG)
            self.assertEqual(path.read_bytes(), before[self.returned / DMG])
            self.assertEqual(requirement, (
                "anchor apple generic"
                " and certificate 1[field.1.2.840.113635.100.6.2.6] exists"
                " and certificate leaf[field.1.2.840.113635.100.6.1.13] exists"
                ' and certificate leaf[subject.OU] = "ABCDE12345"'))
            snapshots.append(path)
            return True

        with patch.object(tool, "check_static_code", side_effect=check):
            self.assertEqual(self.invoke(), {"verifiedReceiptSha256": self.receipt_pin,
                                            "receipt": self.receipt, "appleTeamId": TEAM})
        self.assertEqual(len(snapshots), 1)
        self.assertFalse(snapshots[0].parent.exists())
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.glob("*/*")})

    def test_tag_return_requires_both_windows_publishers(self):
        self.meta.update(referenceType="tag", releaseMode="unsigned-evaluation")
        self.make_return(mac=False)
        with patch.object(tool, "authenticode_thumbprint", return_value=THUMBPRINT) as check:
            self.assertEqual(self.invoke()["windowsCertificateThumbprint"], THUMBPRINT)
            self.assertCountEqual([call.args[0].name for call in check.call_args_list], [MSI, NSIS])
        for wrong in ([THUMBPRINT, "F" * 40], ["F" * 40, THUMBPRINT]):
            with patch.object(tool, "authenticode_thumbprint", side_effect=wrong):
                self.invoke("wrong Windows publisher")

    def test_macos_requires_signature_and_secure_timestamp(self):
        with patch.object(tool, "check_static_code", return_value=False):
            self.invoke("timestamp")
        with patch.object(tool, "check_static_code", side_effect=ValueError("wrong team")):
            self.invoke("wrong team")

    def test_no_cross_platform_or_missing_verifier_fallback(self):
        self.platform = "linux"
        self.reject_before_native("requires macOS")
        self.make_return(mac=False)
        self.platform = "darwin"
        self.reject_before_native("requires Windows")
        self.platform = "win32"
        with patch.object(tool.c, "WinDLL", create=True, side_effect=OSError("missing DLL")):
            self.invoke("OSError")

    def test_file_errors_omit_private_paths(self):
        with patch.object(tool, "verify_return",
                          side_effect=FileNotFoundError(2, "file unavailable", "private-directory")):
            self.invoke(r"\Averification failed \(file unavailable\)\.\n\Z")

    def test_invalid_or_absent_public_pins(self):
        for self.identity in ([], ["--apple-team-id", 'A" or true'],
                              ["--apple-team-id", TEAM, "--windows-thumbprint", THUMBPRINT]):
            self.reject_before_native("required|invalid|not allowed")
        self.make_return(mac=False)
        self.identity[-1] = "G" * 40
        self.reject_before_native("thumbprint")
        self.identity[-1] = THUMBPRINT
        self.receipt_pin = "a" * 63
        self.reject_before_native("SHA-256")

    def test_rewriting_both_installers_and_local_digests_cannot_replace_pins(self):
        (self.review / DMG).write_bytes(b"substituted input")
        self.reject_before_native("SHA-256 mismatch: Taldoko")
        original_pin = self.review_pin
        self.make_return()
        self.review_pin = original_pin
        self.reject_before_native("mismatch: SHA256SUMS")
        self.make_return()
        (self.returned / DMG).write_bytes(b"different return")
        self.reject_before_native("SHA-256 mismatch: Taldoko")
        self.receipt["artifacts"][DMG]["outputSha256"] = digest(self.returned / DMG)
        write_json(self.receipt_file, self.receipt)
        self.reject_before_native("mismatch: receipt.json")

    def test_receipt_is_bound_to_candidate_and_exact_input(self):
        for field, value in [("format", "v0"), ("reviewedSumsSha256", "1" * 64),
                             ("commit", "b" * 40), ("version", "0.1.9"), ("teamId", TEAM)]:
            with self.subTest(field=field):
                self.make_return()
                self.receipt[field] = value
                self.pin_receipt()
                self.reject_before_native("does not match")
        self.make_return()
        entry = self.receipt["artifacts"][DMG]
        entry["outputSha256"] = entry["inputSha256"]
        self.pin_receipt()
        self.reject_before_native("unchanged")
        entry["inputSha256"] = "c" * 64
        self.pin_receipt()
        self.reject_before_native("unreviewed")

    def test_wrong_or_unsafe_metadata(self):
        self.metadata.write_bytes(b"{}")
        self.reject_before_native("mismatch: BUILD-METADATA")
        original = self.meta.copy()
        for change in ({"releaseMode": "signed"}, {"referenceType": "tag"},
                       {"commit": "abcdef"}, {"version": "../0.1.8"}):
            self.meta = original | change
            self.make_return()
            self.reject_before_native("unsigned candidate|version or commit")

    def test_malformed_and_ambiguous_records(self):
        for raw in [b"[1]", b"{", b"\xff", b" " * 65537,
                    b'{"artifacts":{"x":0,"x":1}}', b'{"format":1,"format":2}']:
            with self.subTest(raw=raw[:20]):
                self.receipt_file.write_bytes(raw)
                self.receipt_pin = digest(self.receipt_file)
                self.reject_before_native("verification failed")
        for line in [b"bad", b"a" * 64 + b"  ../outside", b"b" * 64 + b"  " + DMG.encode()]:
            self.make_return()
            self.sums.write_bytes(self.sums.read_bytes() + line + b"\n")
            self.receipt["reviewedSumsSha256"] = self.review_pin = digest(self.sums)
            self.pin_receipt()
            self.reject_before_native("checksum entry")

    def test_exact_names_and_complete_windows_pair_before_any_native_calls(self):
        self.make_return(mac=False)
        (self.returned / NSIS).write_bytes(b"bad second file")
        self.reject_before_native("SHA-256 mismatch")
        (self.returned / NSIS).unlink()
        self.reject_before_native("return file set")
        self.make_return(mac=False)
        del self.receipt["artifacts"][MSI]
        self.pin_receipt()
        self.reject_before_native("receipt artifact set")
        self.receipt["artifacts"]["../" + MSI] = {}
        self.pin_receipt()
        self.reject_before_native("receipt artifact set")
        (self.returned / "extra.txt").write_bytes(b"unlisted")
        self.reject_before_native("return file set")

    def test_one_windows_installer_cannot_fill_both_slots(self):
        self.make_return(mac=False)
        (self.returned / MSI).write_bytes((self.returned / NSIS).read_bytes())
        self.receipt["artifacts"][MSI]["outputSha256"] = digest(self.returned / MSI)
        self.pin_receipt()
        self.reject_before_native("duplicate installer output")

    def test_changed_file_during_read_is_refused(self):
        target = self.returned / DMG
        with self.assertRaisesRegex(ValueError, "changed file"):
            with tool.open_input(target):
                target.write_bytes(b"changed while open")

    def test_originals_changed_during_signature_check_are_refused(self):
        for target in [self.receipt_file, self.sums, self.review / DMG, self.returned / DMG]:
            with self.subTest(target=target):
                original = target.read_bytes()

                def mutate(*_, path=target):
                    path.write_bytes(b"changed")

                with patch.object(tool, "check_macos", side_effect=mutate):
                    self.invoke("SHA-256 mismatch")
                target.write_bytes(original)

    def test_empty_files_hard_links_and_directories_are_refused(self):
        target = self.returned / DMG
        os.link(target, self.root / "alias")
        self.reject_before_native("regular file")
        target.unlink()
        target.touch()
        self.reject_before_native("regular file")
        target.unlink()
        target.mkdir()
        self.reject_before_native("regular file")

    def test_windows_share_is_refused_before_filesystem_access(self):
        args = Mock(reviewed=PureWindowsPath("//example.invalid/share/build"),
                    returned=self.returned, reviewed_sums_sha256=self.review_pin,
                    receipt_sha256=self.receipt_pin)
        with self.assertRaisesRegex(ValueError, "UNC"):
            tool.validate_return(args, mac=False)

    @unittest.skipIf(os.name == "nt", "Windows symlinks may require privileges")
    def test_symlinks_including_checksum_and_receipt_files_are_refused(self):
        for target in [self.receipt_file, self.sums, self.metadata,
                       self.review / DMG, self.returned / DMG, self.returned, self.review]:
            real = target.rename(self.root / "real")
            target.symlink_to(real)
            self.reject_before_native("regular file|without links")
            target.unlink()
            real.rename(target)

    def test_snapshot_changed_during_verification_fails_and_is_cleaned_up(self):
        def mutate(path, _):
            path.write_bytes(b"changed")

        with patch.object(tool, "check_macos", side_effect=mutate) as check:
            self.invoke("SHA-256 mismatch")
        self.assertFalse(check.call_args.args[0].parent.exists())

    @unittest.skipUnless(sys.platform in ("darwin", "win32"), "requires native signature APIs")
    def test_isolated_cli_rejects_unsigned_bytes_using_real_platform_api(self):
        self.make_return(mac=sys.platform == "darwin")
        standalone = self.root / "verify_return.py"
        standalone.write_bytes(Path(tool.__file__).read_bytes())
        result = subprocess.run([sys.executable, "-I", "-S", "-B", standalone, *self.argv()],
                                capture_output=True, text=True, cwd=self.root, timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn("signature or Developer ID" if sys.platform == "darwin"
                      else "WinVerifyTrust failed", result.stderr)


class WinTrustTests(unittest.TestCase):
    """Simulate only the three system DLL entry points on any host."""

    def setUp(self):
        self.dll = Mock()
        self.load = self.enterContext(
            patch.object(tool.c, "WinDLL", create=True, return_value=self.dll))
        self.dll.WinVerifyTrust.side_effect = self.verify
        self.dll.WTHelperProvDataFromStateData.return_value = 222
        self.dll.WTHelperGetProvSignerFromChain.side_effect = self.signer
        self.actions = []
        self.status = 0
        self.secondary = 0
        self.leaf = c.create_string_buffer(b"public signer fixture")
        self.primary = self.make_signer(self.leaf, 0)
        self.tsa = c.create_string_buffer(b"timestamp fixture")
        self.stamp = self.make_signer(self.tsa, 0x10)

    @staticmethod
    def make_signer(data, kind):
        cert = tool.Certificate(1, c.addressof(data), len(data.value))
        chain = tool.ProviderCert(c.sizeof(tool.ProviderCert), c.pointer(cert))
        return c.pointer(tool.Signer(c.sizeof(tool.Signer), chain_length=1,
                                     chain=c.pointer(chain), kind=kind, counters=1))

    def verify(self, window, action, raw):
        data = c.cast(raw, c.POINTER(tool.TrustData)).contents
        self.actions.append(data.action)
        self.assertEqual(window, -1)
        self.assertEqual(bytes(action).hex(), "6bc5aa0044cdd0118cc200c04fc295ee")
        self.assertEqual((data.ui, data.choice, data.flags), (2, 1, 0x3080))
        self.assertEqual(data.file.contents.path, MSI)
        self.assertEqual(data.settings.contents.flags, 2)
        if data.action == 2:
            self.assertEqual(data.state, 111)
            return 0
        data.state = 111
        data.settings.contents.secondary = self.secondary
        return self.status

    def signer(self, state, index, counter, counter_index):
        self.assertEqual((state, counter_index), (222, 0))
        if index != 0:
            return None
        return self.stamp if counter else self.primary

    def test_uses_verified_publisher_leaf_excludes_timestamp_cert_and_closes_state(self):
        actual = tool.authenticode_thumbprint(Path(MSI))
        self.assertEqual(actual, hashlib.sha1(self.leaf.value).hexdigest().upper())
        self.load.assert_called_once_with("wintrust.dll", winmode=0x800)
        self.dll.WTHelperProvDataFromStateData.assert_called_once_with(111)
        self.assertEqual(self.actions, [1, 2])

    def refused(self, reason):
        self.actions.clear()
        with self.assertRaisesRegex(ValueError, reason):
            tool.authenticode_thumbprint(Path(MSI))
        self.assertEqual(self.actions, [1, 2])

    def test_only_zero_trust_status_succeeds(self):
        for self.status in (-1, 1):
            self.refused("WinVerifyTrust failed")
        self.dll.WTHelperProvDataFromStateData.assert_not_called()

    def test_missing_provider_and_ambiguous_signature(self):
        self.secondary = 1
        self.refused("ambiguous")
        self.secondary = 0
        self.dll.WTHelperProvDataFromStateData.return_value = None
        self.refused("provider state")

    def test_additional_publisher_or_short_provider_structure(self):
        lookup = self.dll.WTHelperGetProvSignerFromChain
        lookup.side_effect = lambda *_: self.primary
        self.refused("ambiguous")
        lookup.side_effect = self.signer
        self.primary.contents.size = 1
        self.refused("signer")

    def test_missing_signer_or_leaf_and_provider_errors(self):
        self.primary.contents.error = 5
        self.refused("signer")
        self.primary.contents.error = 0
        self.primary.contents.chain.contents.cert = None
        self.refused("leaf")
        self.primary = None
        self.refused("signer")

    def test_missing_invalid_or_ambiguous_timestamp(self):
        self.primary.contents.counters = 2
        self.refused("timestamp")
        self.primary.contents.counters = 1
        self.stamp.contents.error = 1
        self.refused("timestamp")
        self.stamp.contents.error = 0
        self.stamp.contents.kind = 0
        self.refused("timestamp")
        self.stamp.contents.kind = 0x10
        self.stamp.contents.chain.contents.cert = None
        self.refused("timestamp leaf")
        self.stamp = None
        self.refused("timestamp")


if __name__ == "__main__":
    unittest.main()
