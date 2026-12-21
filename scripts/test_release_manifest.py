import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from release_manifest import (
    check_version,
    distribution_security,
    manifest,
    normalized_release_mode,
    release_policy,
    required_assets,
    verify,
)


def platform_text_defaults():
    """Exercise ASCII reads and CRLF writes on any test host."""
    original = Path.open

    def local_open(path, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        if "b" not in mode:
            if encoding in (None, "locale"):
                encoding = "ascii"
            if "w" in mode and newline is None:
                newline = "\r\n"
        return original(path, mode, buffering, encoding, errors, newline)

    return patch.object(Path, "open", local_open)


class ReleaseTests(unittest.TestCase):
    def write_assets(self, root, version="0.1.2"):
        names = required_assets(version)
        for name in names:
            (root / name).write_bytes(name.encode())
        sbom = next(name for name in names if name.endswith(".spdx.json"))
        (root / sbom).write_text(json.dumps({
            "spdxVersion": "SPDX-2.3",
            "SPDXID": "SPDXRef-DOCUMENT",
            "packages": [{"name": "clearsign", "versionInfo": version}],
        }))
        return names

    def test_portable_review_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_assets(root, "0.1.8")
            sbom = root / "Taldoko.spdx.json"
            data = json.loads(sbom.read_bytes())
            data["name"] = "Taldoko \u2014 review"
            sbom.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))
            with platform_text_defaults():
                manifest(root, "0.1.8", "a" * 40)
                verify(root, "0.1.8", "a" * 40)
            for name in ("BUILD-METADATA.json", "SHA256SUMS"):
                raw = (root / name).read_bytes()
                self.assertTrue(raw.endswith(b"\n"))
                self.assertNotIn(b"\r", raw)

    def test_only_the_expected_product_name_is_allowed(self):
        for version, product, other in (
            ("0.1.7", "ClearSign", "Taldoko"),
            ("0.1.8-rc.1", "Taldoko", "ClearSign"),
            ("0.1.8", "Taldoko", "ClearSign"),
            ("0.1.10", "Taldoko", "ClearSign"),
            ("1.0.0", "Taldoko", "ClearSign"),
        ):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                assets = self.write_assets(root, version)
                self.assertIn(f"{product}.spdx.json", assets)
                self.assertIn(f"{product.lower()}.html", assets)
                self.assertEqual(sum(n.startswith(f"{product}_{version}_") for n in assets), 5)
                self.assertEqual(sum(n.startswith("clearsign-") for n in assets), 4)
                manifest(root, version, "f" * 40)
                verify(root, version, "f" * 40)
                stale = root / f"{other}_{version}_aarch64.dmg"
                stale.write_bytes(b"not for this release")
                with self.assertRaisesRegex(ValueError, "unexpected"):
                    manifest(root, version, "f" * 40)
                (root / f"{product}_{version}_aarch64.dmg").unlink()
                with self.assertRaisesRegex(ValueError, "missing"):
                    verify(root, version, "f" * 40)

    def test_draft_inventory_matches_the_current_manifest(self):
        import shlex
        repo = Path(__file__).resolve().parents[1]
        version = json.loads((repo / "desktop/package.json").read_text())["version"]
        publisher = (repo / ".github/workflows/publish-release.yml").read_text()
        expected = set(required_assets(version)) | {"BUILD-METADATA.json"}
        staged = expected | {"SHA256SUMS"} | {
            n + ".sha256" for n in expected if n.endswith(".tar.gz")
        }
        for key, names in (("manifest_files", expected), ("expected", staged)):
            block = publisher.split(f" {key}=(", 1)[1].split(")", 1)[0]
            actual = shlex.split(block.replace("${version}", version))
            self.assertCountEqual(actual, names)

    def make_candidate(self, root):
        names = self.write_assets(root)
        manifest(root, "0.1.2", "a" * 40)
        return names

    def test_manifest_covers_installers_page_archives_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = self.make_candidate(root)
            entries = dict(line.split("  ", 1)[::-1] for line in (root / "SHA256SUMS").read_text().splitlines())
            self.assertEqual(set(entries), set(names) | {"BUILD-METADATA.json"})
            for name, digest in entries.items():
                self.assertEqual(digest, hashlib.sha256((root / name).read_bytes()).hexdigest())
            self.assertEqual(json.loads((root / "BUILD-METADATA.json").read_text())["commit"], "a" * 40)
            verify(root, "0.1.2", "a" * 40)
            (root / "ClearSign_0.1.2_x64_en-US.msi").unlink()
            with self.assertRaises(ValueError):
                manifest(root, "0.1.2", "a" * 40)

    def test_old_or_extra_installer_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_candidate(root)
            (root / "ClearSign_0.1.0_x64-setup.exe").write_bytes(b"old installer")
            with self.assertRaisesRegex(ValueError, "unexpected"):
                manifest(root, "0.1.2", "a" * 40)
            (root / "ClearSign_0.1.2_x64-setup.exe").unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                manifest(root, "0.1.2", "a" * 40)

    def test_verification_does_not_rewrite_corrupted_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_candidate(root)
            before = (root / "SHA256SUMS").read_bytes()
            (root / "clearsign.html").write_bytes(b"changed after validation")
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                verify(root, "0.1.2", "a" * 40)
            self.assertEqual(before, (root / "SHA256SUMS").read_bytes())

    def test_wrong_source_commit_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_candidate(root)
            with self.assertRaisesRegex(ValueError, "metadata"):
                verify(root, "0.1.2", "b" * 40)

    def test_tag_metadata_requires_signed_macos_and_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_assets(root)
            manifest(root, "0.1.2", "a" * 40, "tag", "signed", "ABCDE12345", "b" * 40)
            metadata = json.loads((root / "BUILD-METADATA.json").read_text())
            self.assertTrue(metadata["distributionSecurity"]["macOS"]["publisherSigned"])
            self.assertEqual(metadata["distributionSecurity"]["macOS"]["codeSignature"], "Developer ID")
            self.assertTrue(metadata["distributionSecurity"]["macOS"]["notarized"])
            self.assertEqual(metadata["distributionSecurity"]["macOS"]["teamId"], "ABCDE12345")
            self.assertTrue(metadata["distributionSecurity"]["Windows"]["publisherSigned"])
            self.assertEqual(metadata["distributionSecurity"]["Windows"]["codeSignature"], "Authenticode")
            self.assertEqual(metadata["distributionSecurity"]["Windows"]["certificateSha1"], "B" * 40)
            self.assertFalse(metadata["distributionSecurity"]["Linux"]["publisherSigned"])
            self.assertEqual(metadata["releaseMode"], "signed")
            verify(root, "0.1.2", "a" * 40, "tag", "signed", "ABCDE12345", "b" * 40)
            with self.assertRaisesRegex(ValueError, "metadata"):
                verify(root, "0.1.2", "a" * 40, "branch")

    def test_unknown_reference_type_is_refused(self):
        with self.assertRaisesRegex(ValueError, "reference type"):
            distribution_security("pull_request")

    def test_tag_release_mode_must_be_explicit_and_known(self):
        for mode in ["", "SIGNED", "evaluation", "unsigned"]:
            with self.subTest(mode=mode):
                with self.assertRaisesRegex(ValueError, "explicitly set"):
                    normalized_release_mode("tag", mode)

    def test_release_policy_normalizes_and_freezes_public_values(self):
        policy = release_policy(
            "tag", "signed", "ABCDE12345", "aa bb cc dd ee ff 00 11 22 33 44 55 66 77 88 99 aa bb cc dd"
        )
        self.assertEqual(policy, {
            "releaseMode": "signed",
            "appleTeamId": "ABCDE12345",
            "windowsCertificateThumbprint": "AABBCCDDEEFF00112233445566778899AABBCCDD",
        })
        evaluation = release_policy(
            "tag", "unsigned-evaluation", "ignored", "also ignored"
        )
        self.assertEqual(evaluation["releaseMode"], "unsigned-evaluation")
        self.assertEqual(evaluation["appleTeamId"], "")
        self.assertEqual(evaluation["windowsCertificateThumbprint"], "")

    def test_unsigned_evaluation_tag_records_no_platform_signing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_assets(root)
            manifest(root, "0.1.2", "a" * 40, "tag", "unsigned-evaluation")
            metadata = json.loads((root / "BUILD-METADATA.json").read_text())
            self.assertEqual(metadata["releaseMode"], "unsigned-evaluation")
            self.assertFalse(metadata["distributionSecurity"]["macOS"]["publisherSigned"])
            self.assertEqual(
                metadata["distributionSecurity"]["macOS"]["codeSignature"],
                "identity-free ad-hoc or none",
            )
            self.assertFalse(metadata["distributionSecurity"]["macOS"]["notarized"])
            self.assertIsNone(metadata["distributionSecurity"]["macOS"]["teamId"])
            self.assertFalse(metadata["distributionSecurity"]["Windows"]["publisherSigned"])
            self.assertIsNone(metadata["distributionSecurity"]["Windows"]["codeSignature"])
            self.assertIsNone(metadata["distributionSecurity"]["Windows"]["certificateSha1"])
            self.assertEqual(
                metadata["distributionSecurity"]["Linux"]["verification"],
                "SHA-256 and GitHub artifact attestation",
            )
            verify(root, "0.1.2", "a" * 40, "tag", "unsigned-evaluation")

    def test_branch_candidates_are_unsigned_regardless_of_tag_mode_variable(self):
        self.assertEqual(normalized_release_mode("branch", "signed"), "branch-candidate")
        security = distribution_security("branch", "signed", "ABCDE12345", "b" * 40)
        self.assertFalse(security["macOS"]["publisherSigned"])
        self.assertFalse(security["Windows"]["publisherSigned"])

    def test_tag_metadata_requires_expected_publisher_identities(self):
        for team, thumbprint in [("", "a" * 40), ("short", "a" * 40),
                                 ("ABCDE12345", ""), ("ABCDE12345", "g" * 40)]:
            with self.subTest(team=team, thumbprint=thumbprint):
                with self.assertRaisesRegex(ValueError, "Team ID|thumbprint"):
                    distribution_security("tag", "signed", team, thumbprint)

    def test_malformed_or_empty_sbom_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_assets(root)
            for content in ["not json", '{"spdxVersion":"SPDX-2.3","packages":[]}']:
                with self.subTest(content=content):
                    (root / "ClearSign.spdx.json").write_text(content)
                    with self.assertRaisesRegex(ValueError, "SPDX|JSON"):
                        manifest(root, "0.1.2", "a" * 40)

    def test_sbom_must_name_clearsign_at_the_release_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_assets(root)
            path = root / "ClearSign.spdx.json"
            for package in [
                {"name": "unrelated", "versionInfo": "0.1.2"},
                {"name": "not-clearsign", "versionInfo": "0.1.2"},
                {"name": "clearsign-unrelated", "versionInfo": "0.1.2"},
                {"name": ["clearsign"], "versionInfo": "0.1.2"},
                {"name": "clearsign", "versionInfo": "0.1.1"},
                {"name": "clearsign"},
            ]:
                with self.subTest(package=package):
                    path.write_text(json.dumps({
                        "spdxVersion": "SPDX-2.3",
                        "SPDXID": "SPDXRef-DOCUMENT",
                        "packages": [package],
                    }))
                    with self.assertRaisesRegex(ValueError, "release version"):
                        manifest(root, "0.1.2", "a" * 40)

    def test_linked_candidate_files_are_refused_before_writing(self):
        for link in ("symlink_to", "hardlink_to"):
            for filename in ("SHA256SUMS", "BUILD-METADATA.json",
                             "clearsign-aarch64-apple-darwin.tar.gz.sha256", "taldoko.html"):
                with self.subTest(link=link, name=filename), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp) / "dist"
                    root.mkdir()
                    self.write_assets(root, "0.1.8")
                    manifest(root, "0.1.8", "f" * 40)
                    path = root / filename
                    original = Path(tmp) / "untouched"
                    original.write_bytes(path.read_bytes() if path.exists() else b"sidecar")
                    before = original.read_bytes()
                    path.unlink(missing_ok=True)
                    getattr(path, link)(original)
                    with self.assertRaisesRegex(ValueError, "ordinary"):
                        verify(root, "0.1.8", "f" * 40)
                    with self.assertRaisesRegex(ValueError, "ordinary"):
                        manifest(root, "0.1.8", "a" * 40)
                    self.assertEqual(original.read_bytes(), before)

    def test_bad_checksum_entries_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_candidate(root)
            path = root / "SHA256SUMS"
            lines = path.read_text().splitlines(keepends=True)
            for content in ["".join(lines[1:]), "".join(lines + lines[:1]),
                            "0" * 64 + "  ../outside\n", "not a checksum\n"]:
                with self.subTest(content=content[:80]):
                    path.write_text(content)
                    with self.assertRaises(ValueError):
                        verify(root, "0.1.2", "a" * 40)

    def test_missing_artifacts_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                manifest(Path(tmp), "0.1.2", "a" * 40)

    def test_malformed_tag_is_refused(self):
        with self.assertRaises(ValueError):
            check_version(Path('.'), "vnot-a-version", "tag")

    def test_checkout_versions_agree(self):
        check_version(Path(__file__).resolve().parents[1], "main", "branch")

    def test_versions_and_changelog_must_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "desktop/src-tauri").mkdir(parents=True)
            (root / "signing-core").mkdir()
            (root / "mobile").mkdir()
            (root / "mobile/app.json").write_text('{"expo":{"version":"0.1.2"}}')
            for name in ["desktop/package.json", "desktop/src-tauri/tauri.conf.json", "mobile/package.json"]:
                (root / name).write_text('{"version":"0.1.2"}')
            lock = {"version": "0.1.2", "packages": {"": {"version": "0.1.2"}}}
            (root / "desktop/package-lock.json").write_text(json.dumps(lock))
            (root / "mobile/package-lock.json").write_text(json.dumps(lock))
            (root / "desktop/src-tauri/Cargo.toml").write_text('[package]\nversion = "0.1.2"\n')
            (root / "signing-core/Cargo.toml").write_text('[workspace.package]\nversion = "0.1.2"\n')
            (root / "CHANGELOG.md").write_text('## v0.1.2 \u2014 2026-10-03\n', encoding="utf-8")
            with platform_text_defaults():
                check_version(root, "v0.1.2", "tag")
                check_version(root, "feature-branch", "branch")
            # Neither a branch candidate nor a tag should mix mobile versions.
            for name, member in [
                ("mobile/app.json", ("expo",)),
                ("mobile/package.json", ()),
                ("mobile/package-lock.json", ()),
                ("mobile/package-lock.json", ("packages", "")),
            ]:
                with self.subTest(name=name, member=member):
                    path = root / name
                    original = path.read_bytes()
                    document = json.loads(original)
                    entry = document
                    for part in member:
                        entry = entry[part]
                    entry["version"] = "0.1.1"
                    path.write_text(json.dumps(document))
                    for ref, ref_type in [("v0.1.2", "tag"), ("main", "branch")]:
                        with self.assertRaisesRegex(ValueError, "mobile/"):
                            check_version(root, ref, ref_type)
                    path.write_bytes(original)
            lock["packages"][""]["version"] = "0.1.0"
            (root / "desktop/package-lock.json").write_text(json.dumps(lock))
            with self.assertRaisesRegex(ValueError, "root package"):
                check_version(root, "feature-branch", "branch")
            lock["packages"][""]["version"] = "0.1.2"
            (root / "desktop/package-lock.json").write_text(json.dumps(lock))
            with self.assertRaises(ValueError):
                check_version(root, "v0.1.3", "tag")
            (root / "CHANGELOG.md").write_text('## v0.1.2 - Unreleased\n')
            with self.assertRaises(ValueError):
                check_version(root, "v0.1.2", "tag")
            (root / "CHANGELOG.md").write_text('## v0.1.1 - 2026-09-29\n')
            with self.assertRaises(ValueError):
                check_version(root, "v0.1.2", "tag")


if __name__ == "__main__":
    unittest.main()
