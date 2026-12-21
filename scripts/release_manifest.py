"""Validate release versions and hash every downloadable artifact."""

import hashlib
import json
from pathlib import Path
import re
import sys
import tomllib


def check_version(root, tag, ref_type):
    if ref_type == "tag" and not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", tag):
        raise ValueError("release tags must use vMAJOR.MINOR.PATCH")

    def source_text(name):
        return (root / name).read_text(encoding="utf-8")

    package = json.loads(source_text("desktop/package.json"))
    lock = json.loads(source_text("desktop/package-lock.json"))
    mobile_lock = json.loads(source_text("mobile/package-lock.json"))
    expected = tag[1:] if ref_type == "tag" else package["version"]
    versions = {
        "mobile/app.json": json.loads(source_text("mobile/app.json"))["expo"]["version"],
        "mobile/package.json": json.loads(source_text("mobile/package.json"))["version"],
        "mobile/package-lock.json": mobile_lock["version"],
        "mobile/package-lock.json root package": mobile_lock["packages"][""]["version"],
        "desktop/package.json": package["version"],
        "desktop/package-lock.json": lock["version"],
        "desktop/package-lock.json root package": lock["packages"][""]["version"],
        "desktop/src-tauri/tauri.conf.json": json.loads(source_text("desktop/src-tauri/tauri.conf.json"))["version"],
        "desktop/src-tauri/Cargo.toml": tomllib.loads(source_text("desktop/src-tauri/Cargo.toml"))["package"]["version"],
        "signing-core/Cargo.toml": tomllib.loads(source_text("signing-core/Cargo.toml"))["workspace"]["package"]["version"],
    }
    for name, actual in versions.items():
        if actual != expected:
            raise ValueError(f"{name}: {actual} does not match {expected}")
    if ref_type != "tag":
        return
    heading = next((line for line in source_text("CHANGELOG.md").splitlines()
                    if line.startswith(f"## {tag} ")), None)
    if heading is None:
        raise ValueError(f"CHANGELOG.md has no section for {tag}")
    if "unreleased" in heading.lower():
        raise ValueError(f"CHANGELOG.md still marks {tag} as unreleased")


def product_name(version):
    """Use exactly one set of installer names for each release line."""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version):
        raise ValueError("invalid release version")
    parts = tuple(map(int, version.partition("-")[0].split(".")))
    return "Taldoko" if parts >= (0, 1, 8) else "ClearSign"


def required_assets(version):
    product = product_name(version)
    return [
        "clearsign-aarch64-apple-darwin.tar.gz",
        "clearsign-x86_64-apple-darwin.tar.gz",
        "clearsign-x86_64-unknown-linux-musl.tar.gz",
        "clearsign-aarch64-unknown-linux-musl.tar.gz",
        f"{product.lower()}.html", "BINARY-SHA256", f"{product}.spdx.json",
        f"{product}_{version}_aarch64.dmg",
        f"{product}_{version}_x64_en-US.msi",
        f"{product}_{version}_x64-setup.exe",
        f"{product}_{version}_amd64.deb",
        f"{product}_{version}_amd64.AppImage",
    ]


def validate_assets(directory, version):
    required = required_assets(version)
    # Reject aliases before reading checksums or writing any generated files.
    # The input directory is private to this build. A path to a second file
    # outside the candidate must not let manifest generation overwrite it.
    for path in directory.iterdir():
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"expected an ordinary file with one link: {path.name}")
    for name in required:
        path = directory / name
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"missing or empty release artifact: {name}")
    sbom_file = f"{product_name(version)}.spdx.json"
    try:
        sbom = json.loads((directory / sbom_file).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError(f"{sbom_file} is not valid JSON") from error
    if (not isinstance(sbom, dict) or sbom.get("spdxVersion") != "SPDX-2.3"
            or sbom.get("SPDXID") != "SPDXRef-DOCUMENT"
            or not isinstance(sbom.get("packages"), list)
            or not sbom["packages"]):
        raise ValueError(f"{sbom_file} is not a populated SPDX 2.3 document")
    # Published Rust crate names are stable across the product rename.
    product_packages = [
        package for package in sbom["packages"]
        if isinstance(package, dict)
        and package.get("name") in ("clearsign", "clearsign-desktop", "clearsign-cli")
        and package.get("versionInfo") == version
    ]
    if not product_packages:
        raise ValueError(
            f"{sbom_file} does not identify a Taldoko crate at the release version"
        )
    # Per-archive sidecars are CI output, not published release assets.
    allowed = set(required) | {"SHA256SUMS", "BUILD-METADATA.json"} | {
        name + ".sha256" for name in required if name.endswith(".tar.gz")
    }
    unexpected = {p.name for p in directory.iterdir()} - allowed
    if unexpected:
        raise ValueError(f"unexpected release artifacts: {sorted(unexpected)}")
    return sorted(required)


TAG_RELEASE_MODES = {"signed", "unsigned-evaluation"}


def normalized_release_mode(ref_type, configured_mode=""):
    if ref_type not in {"branch", "tag"}:
        raise ValueError("release reference type must be branch or tag")
    if ref_type == "branch":
        return "branch-candidate"
    mode = configured_mode.strip()
    if mode not in TAG_RELEASE_MODES:
        choices = ", ".join(sorted(TAG_RELEASE_MODES))
        raise ValueError(
            f"tag release mode must be explicitly set to one of: {choices}"
        )
    return mode


def distribution_security(ref_type, release_mode="", apple_team_id="",
                          windows_thumbprint=""):
    mode = normalized_release_mode(ref_type, release_mode)
    signed_release = mode == "signed"
    apple_team_id = apple_team_id.strip()
    windows_thumbprint = re.sub(r"\s", "", windows_thumbprint).upper()
    if signed_release:
        if not re.fullmatch(r"[A-Z0-9]{10}", apple_team_id):
            raise ValueError("tag metadata requires a 10-character Apple Team ID")
        if not re.fullmatch(r"[0-9A-F]{40}", windows_thumbprint):
            raise ValueError("tag metadata requires a Windows certificate thumbprint")
    return {
        "macOS": {
            "publisherSigned": signed_release,
            "codeSignature": (
                "Developer ID" if signed_release else "identity-free ad-hoc or none"
            ),
            "notarized": signed_release,
            "teamId": apple_team_id if signed_release else None,
        },
        "Windows": {
            "publisherSigned": signed_release,
            "codeSignature": "Authenticode" if signed_release else None,
            "certificateSha1": windows_thumbprint if signed_release else None,
        },
        "Linux": {
            "publisherSigned": False,
            "verification": (
                "SHA-256 and GitHub artifact attestation"
                if ref_type == "tag" else "SHA-256"
            ),
        },
    }


def release_policy(ref_type, configured_mode="", apple_team_id="",
                   windows_thumbprint=""):
    mode = normalized_release_mode(ref_type, configured_mode)
    security = distribution_security(
        ref_type, configured_mode, apple_team_id, windows_thumbprint
    )
    return {
        "releaseMode": mode,
        "appleTeamId": security["macOS"]["teamId"] or "",
        "windowsCertificateThumbprint": (
            security["Windows"]["certificateSha1"] or ""
        ),
    }


def workflow_policy(ref_type, configured_mode="", apple_team_id="", windows_thumbprint=""):
    """Signing authority is outside the build. Reject it before writing job outputs."""
    mode = normalized_release_mode(ref_type, configured_mode)
    if mode not in {"branch-candidate", "unsigned-evaluation"}:
        raise ValueError("signed releases are disabled in this repository workflow")
    return release_policy(ref_type, configured_mode, apple_team_id, windows_thumbprint)


def manifest(directory, version, commit, ref_type="branch", release_mode="",
             apple_team_id="", windows_thumbprint=""):
    assets = validate_assets(directory, version)
    metadata = directory / "BUILD-METADATA.json"
    # Hash the same UTF-8 and LF bytes on every host.
    metadata.write_text(json.dumps({
        "version": version, "commit": commit,
        "artifacts": assets,
        "reproducibleTarget": "aarch64-unknown-linux-musl",
        "referenceType": ref_type,
        "releaseMode": normalized_release_mode(ref_type, release_mode),
        "distributionSecurity": distribution_security(
            ref_type, release_mode, apple_team_id, windows_thumbprint
        ),
    }, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = []
    for name in sorted([*assets, metadata.name]):
        path = directory / name
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {path.name}\n")
    (directory / "SHA256SUMS").write_text("".join(lines), encoding="ascii", newline="\n")


def verify(directory, version, commit, ref_type="branch", release_mode="",
           apple_team_id="", windows_thumbprint=""):
    """Check the candidate's existing manifest without rewriting its evidence."""
    assets = validate_assets(directory, version)
    expected_names = set(assets) | {"BUILD-METADATA.json"}
    entries = {}
    for line in (directory / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match or match[2] not in expected_names or match[2] in entries:
            raise ValueError("invalid, duplicate or unexpected checksum entry")
        entries[match[2]] = match[1]
    if set(entries) != expected_names:
        raise ValueError("checksum manifest is incomplete")
    for name, expected in entries.items():
        path = directory / name
        if path.is_symlink():
            raise ValueError(f"symlink in release: {name}")
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"checksum mismatch: {name}")
    metadata = json.loads((directory / "BUILD-METADATA.json").read_text(encoding="utf-8"))
    if (not isinstance(metadata, dict) or metadata.get("version") != version
            or metadata.get("commit") != commit
            or metadata.get("artifacts") != assets
            or metadata.get("reproducibleTarget") != "aarch64-unknown-linux-musl"
            or metadata.get("referenceType") != ref_type
            or metadata.get("releaseMode") != normalized_release_mode(
                ref_type, release_mode
            )
            or metadata.get("distributionSecurity") != distribution_security(
                ref_type, release_mode, apple_team_id, windows_thumbprint
            )):
        raise ValueError("candidate metadata does not match the release")


if __name__ == "__main__":
    if sys.argv[1] == "check-version":
        check_version(Path(__file__).resolve().parent.parent, *sys.argv[2:])
    elif sys.argv[1] == "check-mode":
        print(normalized_release_mode(*sys.argv[2:]))
    elif sys.argv[1] == "release-policy":
        print(json.dumps(release_policy(*sys.argv[2:])))
    elif sys.argv[1] == "workflow-policy":
        try:
            policy = workflow_policy(*sys.argv[2:])
        except ValueError as error:
            raise SystemExit(str(error))
        print("release_mode=" + policy["releaseMode"])
        print("apple_team_id=" + policy["appleTeamId"])
        print("windows_certificate_thumbprint=" + policy["windowsCertificateThumbprint"])
    elif sys.argv[1] == "manifest":
        manifest(Path(sys.argv[2]), *sys.argv[3:])
    elif sys.argv[1] == "verify":
        verify(Path(sys.argv[2]), *sys.argv[3:])
    else:
        raise SystemExit("unknown release command")
