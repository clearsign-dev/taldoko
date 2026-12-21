"""Exercise the real manifest verifier on temporary, inert candidate bytes."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import prepare_request as tool


COMMIT = "1234abcd" * 5
VERSION = "0.1.8"
DMG = "Taldoko_0.1.8_aarch64.dmg"
MSI = "Taldoko_0.1.8_x64_en-US.msi"
EXE = "Taldoko_0.1.8_x64-setup.exe"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RequestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.candidate = self.root / "reviewed candidate"
        self.build()

    def build(self, version=VERSION, ref="branch", mode=""):
        self.candidate.mkdir()
        self.assets = tool.release_manifest.required_assets(version)
        for name in self.assets:
            (self.candidate / name).write_bytes(b"inert fixture " + name.encode())
        product = tool.release_manifest.product_name(version)
        self.sbom = self.candidate / f"{product}.spdx.json"
        self.sbom.write_text(json.dumps({
            "spdxVersion": "SPDX-2.3", "SPDXID": "SPDXRef-DOCUMENT",
            "packages": [{"name": "clearsign-desktop", "versionInfo": version}],
        }), encoding="utf-8")
        tool.release_manifest.manifest(self.candidate, version, COMMIT, ref, mode)
        self.metadata = self.candidate / "BUILD-METADATA.json"
        self.sums = self.candidate / "SHA256SUMS"
        self.pin = digest(self.sums)

    def repin_fixture(self):
        # Exercise policy failures even when all the synthetic hashes agree.
        self.sums.write_bytes("".join(
            f"{digest(self.candidate / name)}  {name}\n"
            for name in sorted(self.assets + [self.metadata.name])
        ).encode())
        self.pin = digest(self.sums)

    def args(self):
        return [str(self.candidate), "--reviewed-sums-sha256", self.pin, "--commit", COMMIT]

    def cli(self):
        return subprocess.run([sys.executable, "-I", "-S", "-B", tool.__file__, *self.args()],
                              cwd=self.root, capture_output=True, timeout=20)

    def reject(self, reason, args=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
            tool.main(self.args() if args is None else args)
        self.assertNotEqual(exit_.exception.code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertRegex(err.getvalue(), reason)

    def test_exact_deterministic_request_without_local_paths_or_writes(self):
        expected = {
            "format": "taldoko-installer-request-v1", "commit": COMMIT, "version": VERSION,
            "referenceType": "branch", "releaseMode": "branch-candidate",
            "reviewedSumsSha256": self.pin,
            "artifacts": {
                DMG: {"host": "macOS", "inputSha256": digest(self.candidate / DMG)},
                MSI: {"host": "Windows", "inputSha256": digest(self.candidate / MSI)},
                EXE: {"host": "Windows", "inputSha256": digest(self.candidate / EXE)},
            },
        }
        wire = (json.dumps(expected, sort_keys=True, separators=(",", ":")) + "\n").encode()
        before = {p.name: (digest(p), p.stat().st_mtime_ns) for p in self.candidate.iterdir()}
        for name in ["first", "elsewhere"]:
            self.candidate = self.candidate.rename(self.root / name)
            result = self.cli()
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            self.assertEqual(result.stdout, wire)
            self.assertEqual(before, {p.name: (digest(p), p.stat().st_mtime_ns)
                                      for p in self.candidate.iterdir()})
            self.assertEqual(list(self.root.iterdir()), [self.candidate])

    def test_manifest_and_request_use_identical_bytes_across_platforms(self):
        document = json.loads(self.sbom.read_bytes())
        document["name"] = "Taldoko \u2014 inventory"
        self.sbom.write_bytes(json.dumps(document, ensure_ascii=False).encode("utf-8"))
        tool.release_manifest.manifest(self.candidate, VERSION, COMMIT)
        self.assertNotIn(b"\r", self.metadata.read_bytes())
        self.assertNotIn(b"\r", self.sums.read_bytes())
        self.pin = digest(self.sums)
        result = self.cli()
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(json.loads(result.stdout)["reviewedSumsSha256"], self.pin)
        self.assertTrue(result.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r", result.stdout)

    def test_evaluation_tag_and_prerelease_basenames(self):
        self.candidate = self.root / "tag"
        self.build("2.0.0-rc.1", "tag", "unsigned-evaluation")
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        request = json.loads(result.stdout)
        self.assertEqual(request["releaseMode"], "unsigned-evaluation")
        self.assertEqual(request["referenceType"], "tag")
        self.assertEqual(request["version"], "2.0.0-rc.1")
        self.assertEqual(set(request["artifacts"]), {
            "Taldoko_2.0.0-rc.1_aarch64.dmg", "Taldoko_2.0.0-rc.1_x64-setup.exe",
            "Taldoko_2.0.0-rc.1_x64_en-US.msi",
        })

    def test_version_selects_one_product_for_the_complete_candidate(self):
        for version, product in [
            ("0.1.8", "Taldoko"), ("0.1.8-rc.1", "Taldoko"), ("0.1.10", "Taldoko"),
            ("0.2.0", "Taldoko"), ("1.0.0", "Taldoko"),
            ("0.1.7", "ClearSign"), ("0.1.7-rc.1", "ClearSign"), ("0.0.99", "ClearSign"),
        ]:
            with self.subTest(version=version):
                self.candidate = self.root / version
                self.build(version)
                self.assertIn(f"{product}.spdx.json", self.assets)
                self.assertIn(f"{product.lower()}.html", self.assets)
                self.assertIn(f"{product}_{version}_amd64.deb", self.assets)
                self.assertIn(f"{product}_{version}_amd64.AppImage", self.assets)
                self.assertIn("clearsign-aarch64-apple-darwin.tar.gz", self.assets)
                request = tool.prepare_request(self.candidate, self.pin, COMMIT)
                self.assertEqual(request["format"], "taldoko-installer-request-v1")
                self.assertEqual(set(request["artifacts"]), {
                    f"{product}_{version}_aarch64.dmg", f"{product}_{version}_x64_en-US.msi",
                    f"{product}_{version}_x64-setup.exe",
                })

    def test_alternate_prefix_rejected_even_if_metadata_and_checksums_agree(self):
        for version, product, wrong in [("0.1.8", "Taldoko", "ClearSign"),
                                        ("0.1.7", "ClearSign", "Taldoko")]:
            for suffix in ["_aarch64.dmg", "_x64_en-US.msi", "_x64-setup.exe", ".spdx.json", ".html"]:
                with self.subTest(version=version, suffix=suffix):
                    self.candidate = self.root / (version + suffix)
                    self.build(version)
                    if suffix == ".html":
                        original, alternate = product.lower() + suffix, wrong.lower() + suffix
                    else:
                        tail = f"_{version}{suffix}" if suffix.startswith("_") else suffix
                        original, alternate = product + tail, wrong + tail
                    (self.candidate / original).rename(self.candidate / alternate)
                    self.assets[self.assets.index(original)] = alternate
                    metadata = json.loads(self.metadata.read_bytes())
                    metadata["artifacts"] = sorted(self.assets)
                    self.metadata.write_bytes(json.dumps(metadata).encode())
                    self.repin_fixture()
                    self.reject("wrong checksum file set")

    def test_optional_ci_sidecars_are_checked_and_never_requested(self):
        expected = tool.prepare_request(self.candidate, self.pin, COMMIT)
        canonical = "clearsign-aarch64-unknown-linux-musl.tar.gz"
        for name in self.assets:
            if name.endswith(".tar.gz"):
                prefix = "signing-core/dist/" if name == canonical else "dist/"
                line = f"{digest(self.candidate / name)}  {prefix}{name}\n"
                (self.candidate / (name + ".sha256")).write_bytes(line.encode())
        self.assertEqual(tool.prepare_request(self.candidate, self.pin, COMMIT), expected)
        (self.candidate / (canonical + ".sha256")).write_bytes(b"wrong\n")
        self.reject("archive checksum")

    def test_cli_requires_both_independent_pins_exactly_once(self):
        args = self.args()
        for invalid in (args[:3], args[:1] + args[3:], args + args[1:3], args + args[3:],
                        args + ["--signed"], args + ["--output", "file"],
                        args[:3] + ["--comm", COMMIT]):
            with self.subTest(invalid=invalid):
                self.reject("required|exactly once|unrecognized", invalid)
        for value in ["a" * 63, "A" * 64, "0" * 65, "z" * 64, " " + self.pin]:
            self.reject("lowercase SHA-256", args[:2] + [value] + args[3:])
        for value in [COMMIT[:12], COMMIT.upper(), COMMIT + "0", "x" * 40, COMMIT + "\n"]:
            self.reject("lowercase commit", args[:-1] + [value])
        self.reject("commit differs", args[:-1] + ["b" * 40])

    def test_help_cannot_contaminate_a_request_file(self):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
            tool.main(["--help"])
        self.assertEqual(exit_.exception.code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("--reviewed-sums-sha256", err.getvalue())

    def test_replacing_local_checksums_cannot_replace_approval(self):
        pin = self.pin
        (self.candidate / DMG).write_bytes(b"replacement")
        self.repin_fixture()
        self.pin = pin
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"SHA-256 mismatch: SHA256SUMS", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    def test_pin_covers_exact_line_endings(self):
        raw = self.sums.read_bytes()
        ending = b"\n" if b"\r\n" in raw else b"\r\n"
        self.sums.write_bytes(ending.join(raw.splitlines()) + ending)
        self.reject("SHA-256 mismatch: SHA256SUMS")

    def test_missing_checksum_file(self):
        self.sums.unlink()
        self.reject("missing")

    def test_all_assets_required_and_rehashed_without_repair(self):
        for name in self.assets + [self.metadata.name]:
            with self.subTest(name=name):
                path = self.candidate / name
                saved = path.read_bytes()
                path.unlink()
                self.reject("missing")
                path.write_bytes(saved + b" ")
                self.reject("mismatch")
                self.assertEqual(path.read_bytes(), saved + b" ")
                self.assertEqual(digest(self.sums), self.pin)
                path.write_bytes(saved)

    def test_unlisted_or_renamed_files_are_rejected(self):
        extra = self.candidate / "ClearSign_0.1.8_aarch64.dmg"
        extra.write_bytes(b"stale")
        self.reject("unexpected release artifacts")
        extra.unlink()
        (self.candidate / EXE).rename(self.candidate / "Taldoko_0.1.9_x64-setup.exe")
        self.reject("missing")

    def test_exact_case_even_on_case_insensitive_filesystems(self):
        for name in ["SHA256SUMS", "BUILD-METADATA.json", DMG, MSI, EXE]:
            with self.subTest(name=name):
                path = self.candidate / name
                wrong = path.rename(self.root / "move").rename(self.candidate / name.lower())
                self.reject("wrong filename case")
                wrong.rename(self.root / "move").rename(path)

    def test_duplicate_installer_content_even_under_new_pin(self):
        (self.candidate / MSI).write_bytes((self.candidate / EXE).read_bytes())
        self.repin_fixture()
        self.reject("duplicate installer")

    def test_malformed_or_ambiguous_checksums_even_under_new_pin(self):
        raw = self.sums.read_bytes()
        first = raw.splitlines(keepends=True)[0]
        for value in [raw + first, raw[len(first):], raw + b"a" * 64 + b"  ../outside\n",
                      raw + b"b" * 64 + b"  unexpected\n", b"bad", b"\xff", b"x" * 65537]:
            with self.subTest(size=len(value)):
                self.sums.write_bytes(value)
                self.pin = digest(self.sums)
                self.reject("Request refused")

    def test_malformed_or_ambiguous_metadata_even_under_new_pin(self):
        raw = self.metadata.read_bytes()
        for value in [b"[]", b"{", b"\xff", b" " * 65537,
                      b'{"version":"9.9.9",' + raw[1:],
                      raw.replace(b'"teamId":', b'"teamId":"ignored","teamId":')]:
            with self.subTest(value=value[:30]):
                self.metadata.write_bytes(value)
                self.repin_fixture()
                self.reject("Request refused")

    def test_unsigned_policy_and_exact_metadata_are_required(self):
        original = json.loads(self.metadata.read_bytes())
        for change in [
            {"releaseMode": "signed"}, {"referenceType": "tag", "releaseMode": "signed"},
            {"referenceType": "tag"}, {"releaseMode": "unsigned-evaluation"},
            {"referenceType": "other"}, {"commit": "abc"}, {"version": "../1.2.3"},
            {"version": 1}, {"artifacts": self.assets[:-1]}, {"reproducibleTarget": "other"},
            {"distributionSecurity": {}}, {"extraJob": "unexpected"},
        ]:
            with self.subTest(change=change):
                self.metadata.write_bytes(json.dumps(original | change).encode())
                self.repin_fixture()
                self.reject("Request refused")

    def test_unsigned_flags_must_be_json_booleans(self):
        raw = self.metadata.read_bytes()
        for value in [b"0", b"true", b"null"]:
            with self.subTest(value=value):
                self.metadata.write_bytes(raw.replace(b"false", value))
                self.repin_fixture()
                self.reject("Request refused")

    def test_real_manifest_verifier_rejects_rehashed_invalid_sbom(self):
        self.sbom.write_bytes(b'{"spdxVersion":"SPDX-2.3","packages":[]}')
        self.repin_fixture()
        self.reject("populated SPDX")

    def test_empty_files_directories_and_hard_links(self):
        for path in [self.sums, self.metadata, self.candidate / MSI, self.sbom]:
            with self.subTest(name=path.name):
                alias = self.root / "alias"
                os.link(path, alias)
                self.reject("regular file")
                path.unlink()
                path.touch()
                self.reject("regular file")
                path.unlink()
                path.mkdir()
                self.reject("regular file")
                path.rmdir()
                alias.rename(path)

    @unittest.skipIf(os.name == "nt", "creating symlinks may require Windows privileges")
    def test_linked_evidence_artifacts_and_root(self):
        for path in [self.sums, self.metadata, self.candidate / DMG, self.sbom, self.candidate]:
            with self.subTest(name=path.name):
                original = path.rename(self.root / "original")
                path.symlink_to(original)
                self.reject("regular file|without links")
                path.unlink()
                original.rename(path)

    def test_unc_paths_rejected_before_access(self):
        with self.assertRaisesRegex(ValueError, "UNC"):
            tool.prepare_request(PureWindowsPath("//example.invalid/share/build"), self.pin, COMMIT)

    def test_persistent_change_after_real_verification_blocks_output(self):
        verify = tool.release_manifest.verify
        for name in [self.sums.name, self.metadata.name, *self.assets]:
            with self.subTest(name=name):
                path = self.candidate / name
                raw = path.read_bytes()

                def verify_then_change(*args):
                    verify(*args)
                    path.write_bytes(raw + b" ")

                with patch.object(tool.release_manifest, "verify", side_effect=verify_then_change):
                    self.reject("SHA-256 mismatch")
                self.assertEqual(path.read_bytes(), raw + b" ")
                path.write_bytes(raw)

    def test_replacement_with_identical_bytes_changes_file_identity(self):
        verify = tool.release_manifest.verify
        path = self.candidate / EXE
        replacement = self.root / "replacement"
        replacement.write_bytes(path.read_bytes())

        def verify_then_replace(*args):
            verify(*args)
            replacement.replace(path)

        with patch.object(tool.release_manifest, "verify", side_effect=verify_then_replace):
            self.reject("changed during verification")


if __name__ == "__main__":
    unittest.main()
