"""Check a repackaged Taldoko installer return and captured app offline. See Repacking.md."""

import ctypes
import json
import os
from pathlib import Path
import stat
import struct
import sys


# Isolated Python excludes the script directory. Use reviewed sibling tools only.
HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
try:
    import prepare_request
    import verify_macos_app
    import verify_return as handoff
    import verify_windows_app
finally:
    del sys.path[0]

require = handoff.require


def local_directory(root):
    require(root.is_absolute() and ".." not in root.parts, "expected an absolute local path")
    if os.name == "nt":
        verify_windows_app.local_drive(root)
    lineage = []
    for part in (*reversed(root.parents), root):
        info = part.lstat()
        require(stat.S_ISDIR(info.st_mode) and not handoff.is_reparse_point(info),
                "expected local directories without links or junctions")
        lineage.append(handoff.file_identity(info)[:2])
    return lineage


def inventory(root, expected):
    require(not root.drive.startswith("\\\\") and not str(root).startswith("//"),
            "UNC and device paths are unsupported")
    info = root.lstat()
    require(stat.S_ISDIR(info.st_mode) and not handoff.is_reparse_point(info),
            "expected a local directory without links")
    require(set(p.name for p in root.iterdir()) == expected, "wrong handoff file set")
    return handoff.file_identity(info), {name: handoff.plain_file(root / name) for name in expected}


def separate_directories(roots):
    # Check physical directories before any scratch writes. Spelling alone
    # misses aliases on case-insensitive volumes and Windows short names.
    lineages = [local_directory(path) for path in roots]
    leaves = {line[-1] for line in lineages}
    require(len(leaves) == len(roots), "handoff roots must be distinct")
    require(all(leaves.isdisjoint(line[:-1]) for line in lineages), "handoff roots must be separate")


def check_records(request, platform, publisher, original_main, digests, records, distinct):
    """Check the three pinned records against one approved candidate and publisher."""
    version = request["version"]
    originals = {name: entry["inputSha256"] for name, entry in request["artifacts"].items()
                 if entry["host"] == platform}
    names = set(originals)
    app_receipt = records["app-receipt"]
    packing, receipt = records["packing"], records["receipt"]
    identity = "appleTeamId" if platform == "macOS" else "windowsCertificateThumbprint"
    context = {"commit": request["commit"], "version": version, "host": platform,
               "reviewedSumsSha256": request["reviewedSumsSha256"], identity: publisher}
    packaged = packing.get("packedInstallers")
    require(isinstance(packaged, dict) and set(packaged) == names, "wrong repackaged installer set")
    app_input = handoff.sha256_pin(original_main)
    app_output = handoff.sha256_pin(packing.get("signedMainSha256"))
    record = handoff.sha256_pin(packing.get("packagingReviewSha256"))
    require(app_receipt == {
        **context, "format": "taldoko-app-return-v1", "inputMainSha256": app_input,
        "signedMainSha256": app_output,
    }, "app receipt differs from the original app, signed app or publisher")
    require(packing == {
        **context, "format": "taldoko-packing-v1", "originalInstallers": originals,
        "packedInstallers": packaged, "inputMainSha256": app_input,
        "appReceiptSha256": digests["app-receipt"], "signedMainSha256": app_output,
        "packagingReviewSha256": record,
    }, "packing record differs from the original review or publisher")
    pairs = receipt.get("artifacts")
    require(receipt == {
        **context, "format": "taldoko-repacked-return-v1", "packingSha256": digests["packing"],
        "artifacts": pairs,
    }, "receipt differs from the approved packing record or publisher")
    require(isinstance(pairs, dict) and set(pairs) == names, "wrong returned installer set")
    stages = [digests["app-receipt"], digests["packing"],
              digests["receipt"], app_input, app_output, record]
    for name in sorted(names):
        pair = pairs[name]
        require(isinstance(pair, dict) and set(pair) == {"inputSha256", "outputSha256"}
                and pair["inputSha256"] == packaged[name], "unapproved outer signing input")
        stages.extend((handoff.sha256_pin(packaged[name]), handoff.sha256_pin(pair["outputSha256"])))
    for digest in stages:
        require(digest not in distinct, "unchanged or reused digest across packaging stages")
        distinct.add(digest)
    return app_input, app_output, record


def review(args, platform, publisher):
    """Recompute the original request. Never rewrite its installer checksums."""
    request = prepare_request.prepare_request(args.reviewed, args.reviewed_sums_sha256, args.commit)
    version = request["version"]
    require(handoff.product_name(version) == "Taldoko", "repacking requires Taldoko 0.1.8 or later")
    names = {name for name, entry in request["artifacts"].items() if entry["host"] == platform}
    packed = inventory(args.packed, names | {
        "packing.json", "packaging-review", "before.bin", "after.bin", "app-receipt.json",
    })
    returned = inventory(args.returned, names | {"receipt.json"})
    packing = handoff.record(args.packed / "packing.json", handoff.sha256_pin(args.packing_sha256))
    receipt = handoff.record(args.returned / "receipt.json", handoff.sha256_pin(args.receipt_sha256))
    app_receipt = handoff.record(args.packed / "app-receipt.json",
                                 handoff.sha256_pin(args.app_receipt_sha256))
    digests = {"app-receipt": args.app_receipt_sha256, "packing": args.packing_sha256,
               "receipt": args.receipt_sha256}
    records = {"app-receipt": app_receipt, "packing": packing, "receipt": receipt}
    distinct = set(handoff.reviewed_hashes(args.reviewed, args.reviewed_sums_sha256).values())
    require(args.reviewed_sums_sha256 not in distinct, "reused manifest digest")
    distinct.add(args.reviewed_sums_sha256)
    app_input, app_output, record = check_records(
        request, platform, publisher, args.original_main_sha256, digests, records, distinct)
    for name, digest in (("before.bin", app_input), ("after.bin", app_output), ("packaging-review", record)):
        handoff.check_artifact(args.packed / name, digest)
    return packed, returned, packing, receipt


def verify(args):
    mac = args.apple_team_id is not None
    platform = "macOS" if mac else "Windows"
    publisher, check = handoff.native_verifier(args.apple_team_id, args.windows_thumbprint)
    roots = (args.reviewed, args.packed, args.returned, args.scratch)
    if not args.outer_only:
        roots += (args.mac_app,) if mac else (args.msi_exe.parent, args.nsis_exe.parent)
    separate_directories(roots)
    before = review(args, platform, publisher)
    _, _, packing, receipt = before
    handoff.check_installers(args.packed, args.returned, receipt["artifacts"], check, publisher,
                             args.scratch)
    main = packing["signedMainSha256"]
    if args.outer_only:
        app = None
    elif mac:
        app = verify_macos_app.verify(args.mac_app, publisher, packing["version"])
        require(app["mainExecutableSha256"] == main, "macOS main differs from the approved app")
    else:
        app = verify_windows_app.verify(args.msi_exe, args.nsis_exe, main, publisher)

    # Check outer bytes again after inspecting the app. Review the fixed records
    # and the original candidate again too, independent of any filename in JSON.
    for name, pair in receipt["artifacts"].items():
        handoff.check_artifact(args.packed / name, pair["inputSha256"])
        handoff.check_artifact(args.returned / name, pair["outputSha256"])
    require(review(args, platform, publisher) == before, "handoff changed during verification")
    return {
        "format": "taldoko-outer-report-v1" if args.outer_only else "taldoko-repacked-report-v1",
        "appReceiptSha256": args.app_receipt_sha256, "packingSha256": args.packing_sha256,
        "receiptSha256": args.receipt_sha256, "packing": packing, "receipt": receipt, "app": app,
        "custodyVerified": False, "releaseAuthorized": False,
    }


def main(argv=None):
    parser = handoff.ReportParser(description=__doc__, allow_abbrev=False)
    for role in ("reviewed", "packed", "returned"):
        parser.add_argument(role, type=Path)
    parser.add_argument("--scratch", type=Path, required=True, action="append",
                        help="trusted absolute local directory for temporary installer snapshots")
    parser.add_argument("--outer-only", action="count", default=0,
                        help="check just the installers before obtaining app captures")
    for pin in ("commit", "reviewed-sums-sha256", "original-main-sha256",
                "app-receipt-sha256", "packing-sha256", "receipt-sha256"):
        parser.add_argument("--" + pin, required=True, action="append")
    platform = parser.add_mutually_exclusive_group(required=True)
    platform.add_argument("--apple-team-id", action="append")
    platform.add_argument("--windows-thumbprint", action="append")
    for path in ("mac-app", "msi-exe", "nsis-exe"):
        parser.add_argument("--" + path, type=Path, action="append")
    args = parser.parse_args(argv)
    for key, values in vars(args).items():
        if isinstance(values, list):
            if len(values) != 1:
                parser.error("supply each path and pin exactly once")
            setattr(args, key, values[0])
    paths = (args.mac_app is not None, args.msi_exe is not None, args.nsis_exe is not None)
    mac = args.apple_team_id is not None
    if args.outer_only > 1:
        parser.error("supply --outer-only once")
    expected = (False, False, False) if args.outer_only else (mac, not mac, not mac)
    if paths != expected:
        parser.error("supply only the macOS app or both Windows captures for the chosen publisher")
    try:
        result = verify(args)
    except OSError as error:
        parser.exit(1, f"Repackaging check failed ({error.strerror or type(error).__name__}).\n")
    except (ValueError, RecursionError, AttributeError, OverflowError,
            struct.error, ctypes.ArgumentError) as error:
        parser.exit(1, f"Repackaging check failed ({error})\n")
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
