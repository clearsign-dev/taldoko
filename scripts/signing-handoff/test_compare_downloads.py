"""Use only inert synthetic bytes. Native verifier responses are simulated."""

from contextlib import nullcontext, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
import plistlib
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import compare_downloads as tool
import verify_uninstaller as uninstall
import test_verify_repack as sample
from test_verify_macos_cli import simulated_file_identity


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import test_release_archives as tar
finally:
    del sys.path[0]

VERSION, COMMIT, TEAM, LEAF = sample.VERSION, sample.COMMIT, sample.TEAM, sample.LEAF


def pin(path):
    return sha256(path.read_bytes()).hexdigest()


class Downloads(unittest.TestCase):
    def setUp(self):
        self.work = sample.Repacking()
        self.addCleanup(self.work.doCleanups)
        self.work.setUp()
        self.original = self.work.original
        self.root = self.work.root
        self.evidence = self.root / "reports"
        self.evidence.mkdir()
        self.final = self.root / "final"
        self.source = tar.ArchiveTests()
        self.addCleanup(self.source.doCleanups)
        self.source.setUp()
        for path in self.source.dist.iterdir():
            shutil.copyfile(path, self.original / path.name)
        tool.manifest.manifest(self.original, VERSION, COMMIT)
        self.work.sums = pin(self.original / "SHA256SUMS")
        shutil.copytree(self.original, self.final)
        self.pins = {"format": "taldoko-download-review-v1", "version": VERSION, "commit": COMMIT,
                     "appleTeamId": TEAM, "windowsCertificateThumbprint": LEAF,
                     "reviewedSumsSha256": self.work.sums, "originalMainSha256": {}, "records": {}}
        self.make_return("mac")
        self.make_return("windows")
        self.make_cli()
        setup = self.final / sample.EXE
        captured = self.root / "uninstall.exe"
        self.pins["uninstallerSha256"] = sample.put(captured, sample.image() + b"uninstall")
        with (patch.object(sys, "platform", "win32"), patch.object(uninstall.windows, "local_drive"),
              patch.object(uninstall, "hold_read", side_effect=lambda _path: nullcontext()),
              patch.object(uninstall.handoff, "authenticode_thumbprint", return_value=LEAF)):
            self.report("windows-uninstaller.json", uninstall.verify(
                setup, captured, pin(setup), pin(captured), LEAF))
        self.make_final()
        verify = tool.archives.verify
        self.enterContext(patch.object(tool.archives, "verify", lambda folder: verify(folder, self.source.root)))

    def report(self, name, doc):
        self.pins["records"][name] = sample.put(self.evidence / name, doc)

    def load(self, name):
        return json.loads((self.evidence / name).read_bytes())

    def make_return(self, key):
        work = self.work
        mac = key == "mac"
        work.build(mac)
        work.app_receipt["inputMainSha256"] = work.packing["inputMainSha256"] = sample.put(
            work.packed / "before.bin", key.encode() + b" before")
        # Generate both full reports through the production parsers. Only
        # calls into platform trust and volume APIs are simulated.
        if mac:
            app = tar.header(tool.cli.ARM) + b"app"
            contents = work.mac_app / "Contents"
            (contents / "MacOS").mkdir(parents=True)
            (contents / "MacOS" / "clearsign-desktop").write_bytes(app)
            (contents / "Info.plist").write_bytes(plistlib.dumps({
                "CFBundleIdentifier": "com.anticsdecoded.clearsign", "CFBundleShortVersionString": VERSION,
                "CFBundleExecutable": "clearsign-desktop", "CFBundlePackageType": "APPL",
            }))
        else:
            app = sample.image()
            work.receipt["artifacts"][sample.EXE]["outputSha256"] = sample.put(
                work.returned / sample.EXE, sample.image() + b"setup")
            work.msi.write_bytes(app)
            work.nsis.write_bytes(app)
        work.app_receipt["signedMainSha256"] = work.packing["signedMainSha256"] = sample.put(
            work.packed / "after.bin", app)
        work.packing["packagingReviewSha256"] = sample.put(
            work.packed / "packaging-review", key.encode() + b" review")
        work.original_main = work.packing["inputMainSha256"]
        work.repin()
        self.pins["originalMainSha256"][key] = work.packing["inputMainSha256"]
        for name in work.names:
            shutil.copyfile(work.returned / name, self.final / name)
        for name in ("app-receipt.json", "packing.json", "receipt.json"):
            folder = work.returned if name == "receipt.json" else work.packed
            self.report(f"{key}-{name}", (folder / name).read_bytes())
        win = tool.repack.verify_windows_app
        for stage in ("outer", "full"):
            args = work.args()
            if stage == "outer":
                args = args[:args.index("--mac-app" if mac else "--msi-exe")] + ["--outer-only"]
            with (patch.object(sys, "platform", "darwin" if mac else "win32"),
                  patch.object(tool.handoff, "check_static_code", return_value=True),
                  patch.object(tool.cli.apple, "static_evidence", return_value=(0x10000, 700000000.0)),
                  patch.object(win, "local_drive"),
                  patch.object(tool.handoff, "authenticode_thumbprint", return_value=LEAF),
                  patch.object(win.handoff, "authenticode_thumbprint", return_value=LEAF),
                  redirect_stdout(StringIO()) as out):
                tool.repack.main(args)
            self.report(f"{key}-{stage}.json", out.getvalue().encode())

    def make_cli(self):
        pairs, programs = {}, []
        for target in tool.TARGETS:
            unsigned = tar.header(target)
            changed = unsigned + b"inert"
            archive = self.final / f"clearsign-{target}.tar.gz"
            archive.write_bytes(tar.pack(target, {**self.source.files, "clearsign": changed}))
            pairs[target] = {"inputSha256": sha256(unsigned).hexdigest(),
                             "outputSha256": sha256(changed).hexdigest()}
            program = self.root / target
            program.write_bytes(changed)
            programs.extend([program, sha256(changed).hexdigest()])
        base = {"appleTeamId": TEAM, "identifier": "com.taldoko.cli"}
        self.report("cli-receipt.json", {
            **base, "commit": COMMIT, "version": VERSION, "format": "taldoko-mac-cli-return-v1",
            "reviewedSumsSha256": self.work.sums, "programs": pairs,
        })
        with (patch.object(sys, "platform", "darwin"), simulated_file_identity(),
              patch.object(tool.cli, "mount_flags", return_value=0x1001),
              patch.object(tool.cli.apple, "static_evidence", return_value=(0x10000, 700000000.0))):
            self.report("cli-report.json", tool.cli.verify(TEAM, *programs))

    def make_final(self, team=TEAM):
        tool.manifest.manifest(self.final, VERSION, COMMIT, "tag", "signed", team, LEAF)
        self.pins["finalSumsSha256"] = pin(self.final / "SHA256SUMS")

    def args(self):
        digest = sample.put(self.evidence / "review.json", self.pins)
        return [str(self.original), str(self.final), str(self.evidence), "--review-sha256", digest]

    def invoke(self, reason=None, args=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            if reason:
                with self.assertRaises(SystemExit) as exit_:
                    tool.main(args or self.args())
                self.assertNotEqual(exit_.exception.code, 0)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(reason, err.getvalue())
                return
            tool.main(args or self.args())
            self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def test_checked_reports_are_consistency_evidence_only(self):
        argv = self.args()
        before = {p: pin(p) for p in self.root.rglob("*") if p.is_file()}
        result = self.invoke(args=argv)
        self.assertEqual({p: pin(p) for p in self.root.rglob("*") if p.is_file()}, before)
        self.assertEqual(result["filesCompared"], 14)
        self.assertEqual(result["finalSumsSha256"], self.pins["finalSumsSha256"])
        self.assertEqual(result["reviewSha256"], argv[-1])
        for field in ("signaturesVerified", "custodyVerified", "provenanceVerified", "releaseAuthorized"):
            self.assertIs(result[field], False)

    def test_unapproved_pin_or_multiple_inputs(self):
        argv = self.args()
        self.invoke("mismatch", argv[:-1] + ["c" * 64])
        self.invoke("exactly one", argv + argv[-2:])
        self.invoke("required", argv[:-2])
        self.pins["finalSumsSha256"] = self.pins["reviewedSumsSha256"]
        self.invoke("reused review pin")

    def test_changed_or_missing_record(self):
        path = self.evidence / "windows-outer.json"
        path.write_bytes(path.read_bytes() + b" ")
        self.invoke("mismatch")
        path.unlink()
        self.invoke("file set")

    def test_unexpected_sidecar_or_link(self):
        path = self.final / "clearsign-x86_64-apple-darwin.tar.gz.sha256"
        path.write_bytes(b"ineligible")
        self.invoke("file set")
        path.unlink()
        os.link(self.final / "taldoko.html", self.root / "copy")
        self.invoke("one link")

    def test_altered_download_with_new_manifest(self):
        for name in ("taldoko.html", "Taldoko_0.1.8_amd64.AppImage", "clearsign-x86_64-unknown-linux-musl.tar.gz"):
            with self.subTest(name=name):
                path = self.final / name
                path.write_bytes(b"changed")
                self.make_final()
                self.invoke("set of changed")
                shutil.copyfile(self.original / name, path)

    def test_unchanged_mac_program_in_a_new_archive(self):
        target = tool.TARGETS[0]
        parts = {"clearsign": tar.header(target), **self.source.files}
        (self.final / f"clearsign-{target}.tar.gz").write_bytes(tar.pack(target, parts))
        self.make_final()
        self.invoke("unchanged or reused Mac CLI")

    def test_wrong_installer_with_matching_checksum(self):
        (self.final / sample.MSI).write_bytes(b"another return")
        self.make_final()
        self.invoke("differs from returned")

    def test_metadata_identity_and_json_types(self):
        self.make_final("OTHER12345")
        self.invoke("final metadata")
        self.make_final()
        path = self.final / "BUILD-METADATA.json"
        data = json.loads(path.read_bytes())
        data["distributionSecurity"]["macOS"]["notarized"] = 1
        old = pin(path)
        new = sample.put(path, data)
        sums = self.final / "SHA256SUMS"
        sums.write_bytes(sums.read_bytes().replace(old.encode(), new.encode()))
        self.pins["finalSumsSha256"] = pin(sums)
        self.invoke("final metadata")

    def test_mixed_platform_and_cli_evidence(self):
        for file, path, change, expected in (
            ("windows-uninstaller.json", ["setupSha256"], "9" * 64, "uninstaller report"),
            ("windows-uninstaller.json", ["uninstallerSha256"], "f" * 64, "uninstaller report"),
            ("windows-uninstaller.json", ["windowsCertificateThumbprint"], "A" * 40, "uninstaller report"),
            ("windows-full.json", ["app", "installedExecutableSha256", "nsis"], "f" * 64, "full report"),
            ("mac-full.json", ["app", "hardenedRuntime"], 1, "full report"),
            ("mac-outer.json", ["app"], {}, "outer report"),
            ("windows-app-receipt.json", ["version"], "9.0.1", "app receipt"),
            ("mac-receipt.json", ["appleTeamId"], "ANOTHER001", "receipt differs"),
            ("cli-report.json", ["programs", tool.cli.ARM, "secureTimestamp"], "now", "UTC"),
            ("cli-report.json", ["programs", tool.cli.INTEL, "sha256"], "0" * 64, "CLI report"),
            ("cli-receipt.json", ["programs", tool.cli.ARM, "inputSha256"], "d" * 64, "CLI receipt"),
            ("cli-receipt.json", ["commit"], "0" * 40, "CLI receipt"),
        ):
            with self.subTest(file=file, path=path):
                saved = (self.evidence / file).read_bytes()
                record = self.load(file)
                parent = record
                for field in path[:-1]:
                    parent = parent[field]
                parent[path[-1]] = change
                self.report(file, record)
                self.invoke(expected)
                self.report(file, saved)

    def test_reuse_cannot_be_hidden_by_repinning_the_records(self):
        # Keep the other platform unrelated. A local check of the Mac
        # receipt alone cannot tell what belongs to the complete release.
        for value in (self.pins["records"]["cli-report.json"], self.pins["records"]["windows-full.json"],
                      pin(self.final / "BUILD-METADATA.json"), pin(self.final / "clearsign-aarch64-apple-darwin.tar.gz")):
            with self.subTest(value=value):
                packing = self.load("mac-packing.json")
                packing["packagingReviewSha256"] = value
                self.report("mac-packing.json", packing)
                receipt = self.load("mac-receipt.json")
                receipt["packingSha256"] = self.pins["records"]["mac-packing.json"]
                self.report("mac-receipt.json", receipt)
                for stage in ("mac-outer.json", "mac-full.json"):
                    doc = self.load(stage)
                    doc.update(packing=packing, receipt=receipt, packingSha256=receipt["packingSha256"],
                               receiptSha256=self.pins["records"]["mac-receipt.json"])
                    self.report(stage, doc)
                self.invoke("reused")

    def test_checkout_independently_pins_the_packaged_files(self):
        # Fixture roots stand in for the independently reviewed git checkout.
        (self.source.root / "LICENSE-MIT").write_bytes(b"other")
        self.invoke("README or license differs")

    def test_unsigned_original_or_extra_record_fails(self):
        shutil.copyfile(self.original / sample.MSI, self.final / sample.MSI)
        self.make_final()
        self.invoke("set of changed")
        self.report("extra.json", b"other")
        self.invoke("file set")

    def test_wrong_source_or_publisher_never_passes(self):
        self.pins["commit"] = "f" * 40
        self.invoke("commit differs")
        self.pins["commit"] = COMMIT
        self.pins["appleTeamId"] = "ABCDE00000"
        self.invoke("metadata")

    def test_wrong_signing_roles_and_bad_approval_record(self):
        self.pins["records"]["cli-report.json"] = self.pins["records"]["cli-receipt.json"]
        self.invoke("reused review pin")
        self.pins["releaseAuthorized"] = True
        self.invoke("review fields")

    def test_renamed_or_incomplete_download_set(self):
        (self.final / sample.MSI).rename(self.final / "different.msi")
        self.invoke("file set")

    def test_conflicting_keys_rejected_even_with_refreshed_hash(self):
        self.report("cli-report.json", b'{"format":"a","format":"b"}')
        self.invoke("duplicate JSON key")

    def test_changed_original_before_or_during_comparison(self):
        real = tool.cli_reports

        def change(*args):
            real(*args)
            (self.original / sample.DMG).write_bytes(b"different original")
        with patch.object(tool, "cli_reports", side_effect=change):
            self.invoke("checksum mismatch")
        self.invoke("checksum mismatch")

    def test_change_to_final_after_first_comparison(self):
        real = tool.cli_reports

        def change(*args):
            real(*args)
            (self.final / sample.MSI).write_bytes(b"late alteration")
        with patch.object(tool, "cli_reports", side_effect=change):
            self.invoke("mismatch")

    def test_wrong_target_and_manual_with_matching_archive_pins(self):
        target = tool.TARGETS[0]
        for binary, docs, reason in ((tar.header(tool.cli.INTEL), self.source.files, "architecture"),
                                     (tar.header(target), {**self.source.files, "README.md": b"stale"}, "README")):
            (self.final / f"clearsign-{target}.tar.gz").write_bytes(tar.pack(target, {**docs, "clearsign": binary}))
            self.make_final()
            self.invoke(reason)

    def test_cli_uses_isolated_imports(self):
        (self.root / "verify_macos_cli.py").write_text("raise RuntimeError()\n", encoding="ascii")
        result = subprocess.run([sys.executable, "-ISB", tool.__file__, "--help"],
                                cwd=self.root, capture_output=True, timeout=20)
        self.assertEqual((result.returncode, result.stdout), (0, b""))
        self.assertIn(b"--review-sha256", result.stderr)


if __name__ == "__main__":
    unittest.main()
