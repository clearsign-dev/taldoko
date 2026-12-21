"""Compare the proposed 14 downloads with the original build and pinned reports. See Downloads.md."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tarfile
import zlib


# Review this checkout independently. No imports from the evidence directories.
HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent)]
try:
    import verify_cli_archives as archives
    import verify_macos_cli as cli
    import verify_repack as repack
finally:
    del sys.path[:2]

handoff = repack.handoff
require = handoff.require
manifest = repack.prepare_request.release_manifest
TARGETS = (cli.ARM, cli.INTEL)
PLATFORMS = {"mac": "macOS", "windows": "Windows"}
RECORDS = ("app-receipt", "packing", "receipt", "outer", "full")
REPORTS = {f"{key}-{record}.json" for key in PLATFORMS for record in RECORDS}
REPORTS.update({"cli-receipt.json", "cli-report.json", "windows-uninstaller.json"})


def exact(actual, expected, message):
    # Preserve JSON types. In particular True and 1 are different fields.
    require(json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True), message)


def read_pins(folder, pin):
    pins = handoff.record(folder / "review.json", handoff.sha256_pin(pin))
    require(set(pins) == {"format", "commit", "version", "reviewedSumsSha256", "finalSumsSha256",
                          "appleTeamId", "windowsCertificateThumbprint", "originalMainSha256",
                          "uninstallerSha256", "records"}
            and pins["format"] == "taldoko-download-review-v1", "unexpected review fields")
    require(handoff.matches("[0-9a-f]{40}", pins["commit"])
            and handoff.matches("[A-Z0-9]{10}", pins["appleTeamId"])
            and handoff.matches("[A-F0-9]{40}", pins["windowsCertificateThumbprint"]),
            "invalid review identity")
    require(isinstance(pins["version"], str) and handoff.product_name(pins["version"]) == "Taldoko",
            "expected Taldoko 0.1.8 or later")
    require(isinstance(pins["records"], dict) and set(pins["records"]) == REPORTS
            and isinstance(pins["originalMainSha256"], dict)
            and set(pins["originalMainSha256"]) == set(PLATFORMS), "wrong set of review pins")
    hashes = [pin, pins["reviewedSumsSha256"], pins["finalSumsSha256"],
              pins["uninstallerSha256"], *pins["originalMainSha256"].values(), *pins["records"].values()]
    require(len({handoff.sha256_pin(value) for value in hashes}) == len(hashes),
            "reused review pin")
    return pins


def timestamp(record):
    require(isinstance(record, dict), "missing Mac signature report")
    stamp = record.get("secureTimestamp")
    require(isinstance(stamp, str) and stamp.endswith("+00:00"), "expected UTC secure timestamp")
    parsed = datetime.fromisoformat(stamp)
    require(parsed.tzinfo == timezone.utc and parsed.isoformat() == stamp, "noncanonical timestamp")
    return stamp


def platform_reports(key, pins, request, reports, final, seen):
    host = PLATFORMS[key]
    publisher = pins["appleTeamId" if key == "mac" else "windowsCertificateThumbprint"]
    records = {k: reports[f"{key}-{k}.json"] for k in RECORDS}
    digests = {k: pins["records"][f"{key}-{k}.json"] for k in RECORDS}
    _, main, _ = repack.check_records(
        request, host, publisher, pins["originalMainSha256"][key], digests, records, seen)
    for name, pair in records["receipt"]["artifacts"].items():
        require(final[name] == pair["outputSha256"], "installer differs from returned file")
    common = {
        "appReceiptSha256": digests["app-receipt"], "packingSha256": digests["packing"],
        "receiptSha256": digests["receipt"], "packing": records["packing"],
        "receipt": records["receipt"], "custodyVerified": False, "releaseAuthorized": False,
    }
    exact(records["outer"], {**common, "format": "taldoko-outer-report-v1", "app": None},
          "wrong outer report")
    if key == "mac":
        app = {"appleTeamId": publisher, "bundleId": cli.apple.BUNDLE_ID, "version": pins["version"],
               "mainExecutableSha256": main, "hardenedRuntime": True,
               "notarization": "recognized locally", "secureTimestamp": timestamp(records["full"].get("app"))}
    else:
        app = {"windowsCertificateThumbprint": publisher, "architecture": "x64",
               "executable": repack.verify_windows_app.EXECUTABLE,
               "installedExecutableSha256": {"msi": main, "nsis": main}}
    exact(records["full"], {**common, "format": "taldoko-repacked-report-v1", "app": app},
          "wrong full report")


def cli_reports(pins, reports, before, after, seen):
    entries = reports["cli-report.json"].get("programs")
    require(isinstance(entries, dict) and set(entries) == set(TARGETS), "wrong Mac CLI targets")
    pairs, programs = {}, {}
    require(len(set(before.values())) == len(before) and not seen.intersection(before.values()),
            "reused unsigned CLI digest")
    seen.update(before.values())
    for target in TARGETS:
        value = after[target]
        require(value not in seen, "unchanged or reused Mac CLI program")
        seen.add(value)
        pairs[target] = {"inputSha256": before[target], "outputSha256": value}
        programs[target] = {"sha256": value, "secureTimestamp": timestamp(entries[target]),
                            "hardenedRuntime": True, "notarization": "recognized locally"}
    common = {"appleTeamId": pins["appleTeamId"], "identifier": cli.IDENTIFIER}
    exact(reports["cli-receipt.json"], {
        **common, "format": "taldoko-mac-cli-return-v1", "commit": pins["commit"],
        "version": pins["version"], "reviewedSumsSha256": pins["reviewedSumsSha256"],
        "programs": pairs,
    }, "Mac CLI receipt differs from programs or review")
    exact(reports["cli-report.json"], {**common, "format": "taldoko-mac-cli-report-v1",
          "programs": programs, "releaseAuthorized": False}, "wrong Mac CLI report")


def check_final(folder, pins, original, request):
    version = pins["version"]
    names = set(manifest.required_assets(version)) | {"BUILD-METADATA.json"}
    files = repack.inventory(folder, names | {"SHA256SUMS"})
    sums = pins["finalSumsSha256"]
    final = handoff.reviewed_hashes(folder, sums)
    require(set(final) == names, "wrong final checksum inventory")
    canonical = "".join(f"{final[name]}  {name}\n" for name in sorted(names)).encode("ascii")
    require(handoff.pinned_bytes(folder / "SHA256SUMS", sums) == canonical, "noncanonical final checksums")
    # Only these five payloads and the build metadata change after signing.
    changes = set(request["artifacts"]) | {f"clearsign-{t}.tar.gz" for t in TARGETS}
    changes.add("BUILD-METADATA.json")
    require({name for name in names if final[name] != original[name]} == changes,
            "unexpected set of changed downloads")
    require(len(set(final.values())) == len(names)
            and set(original.values()).isdisjoint(final[name] for name in changes),
            "reused download digest")
    for name in sorted(names):
        handoff.check_artifact(folder / name, final[name])
    meta = handoff.record(folder / "BUILD-METADATA.json", final["BUILD-METADATA.json"])
    team, leaf = pins["appleTeamId"], pins["windowsCertificateThumbprint"]
    exact(meta, {
        "commit": pins["commit"], "version": version, "referenceType": "tag", "releaseMode": "signed",
        "artifacts": sorted(names - {"BUILD-METADATA.json"}), "reproducibleTarget": archives.CANONICAL,
        "distributionSecurity": manifest.distribution_security("tag", "signed", team, leaf),
    }, "final metadata differs from independent review")
    manifest.verify(folder, version, pins["commit"], "tag", "signed", team, leaf)
    return files, final


def compare(reviewed, downloads, evidence, review_sha256):
    roots = (reviewed, downloads, evidence)
    repack.separate_directories(roots)
    proof = repack.inventory(evidence, REPORTS | {"review.json"})
    pins = read_pins(evidence, review_sha256)
    reports = {name: handoff.record(evidence / name, pin) for name, pin in pins["records"].items()}
    sums = pins["reviewedSumsSha256"]
    request = repack.prepare_request.prepare_request(reviewed, sums, pins["commit"])
    require(request["version"] == pins["version"] and request["referenceType"] == "branch",
            "wrong unsigned branch build")
    original = handoff.reviewed_hashes(reviewed, sums)
    snapshot, final = check_final(downloads, pins, original, request)
    # The platform checks consume per-host receipts, app hashes, packaging
    # evidence and installer bytes. Reserve all other roles first so a
    # report or a CLI archive cannot double as a packaging review.
    reserved = [*original.values(), review_sha256, sums, pins["finalSumsSha256"],
                pins["uninstallerSha256"], final["BUILD-METADATA.json"],
                *(final[f"clearsign-{target}.tar.gz"] for target in TARGETS)]
    reserved.extend(pin for name, pin in pins["records"].items()
                    if name.endswith(("-full.json", "-outer.json")) or name.startswith("cli-")
                    or name == "windows-uninstaller.json")
    seen = set(reserved)
    require(len(seen) == len(reserved), "reused evidence or payload digest")
    setup = f'Taldoko_{pins["version"]}_x64-setup.exe'
    exact(reports["windows-uninstaller.json"], {
        "format": "taldoko-uninstaller-report-v1", "setupSha256": final[setup],
        "uninstallerSha256": pins["uninstallerSha256"],
        "windowsCertificateThumbprint": pins["windowsCertificateThumbprint"],
        "custodyVerified": False, "releaseAuthorized": False,
    }, "uninstaller report differs from approved setup, program or publisher")
    for key in PLATFORMS:
        platform_reports(key, pins, request, reports, final, seen)
    cli_reports(pins, reports, archives.verify(reviewed), archives.verify(downloads), seen)

    # Recheck bytes after the archive and report comparisons. Inputs must
    # remain immutable. Metadata checks cannot establish operator custody.
    for name in sorted(final):
        handoff.check_artifact(downloads / name, final[name])
    handoff.pinned_bytes(downloads / "SHA256SUMS", pins["finalSumsSha256"])
    for name, pin in pins["records"].items():
        handoff.pinned_bytes(evidence / name, pin)
    handoff.pinned_bytes(evidence / "review.json", review_sha256)
    require(repack.prepare_request.prepare_request(reviewed, sums, pins["commit"]) == request,
            "original candidate changed")
    repack.separate_directories(roots)
    require(repack.inventory(evidence, REPORTS | {"review.json"}) == proof
            and repack.inventory(downloads, set(final) | {"SHA256SUMS"}) == snapshot,
            "evidence or downloads changed")
    return {
        "format": "taldoko-download-comparison-v1", "commit": pins["commit"], "version": pins["version"],
        "reviewSha256": review_sha256, "finalSumsSha256": pins["finalSumsSha256"],
        "filesCompared": len(final) + 1, "releaseAuthorized": False, "signaturesVerified": False,
        "custodyVerified": False, "provenanceVerified": False,
    }


def main(argv=None):
    parser = handoff.ReportParser(description=__doc__, allow_abbrev=False)
    for name in ("reviewed", "downloads", "evidence"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--review-sha256", action="append", required=True)
    args = parser.parse_args(argv)
    if len(args.review_sha256) != 1:
        parser.error("supply exactly one review pin")
    try:
        result = compare(args.reviewed, args.downloads, args.evidence, args.review_sha256[0])
    except OSError as error:
        parser.exit(1, f"Comparison stopped ({error.strerror or type(error).__name__}).\n")
    except (ValueError, OverflowError, RecursionError, EOFError, tarfile.TarError, zlib.error) as error:
        parser.exit(1, f"Comparison stopped ({error}).\n")
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
