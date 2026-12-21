"""Print a Taldoko installer request for an independently reviewed, unsigned build."""

import json
from pathlib import Path
import stat
import sys


# Isolated Python omits the script directory. Import only from the trusted tools
# tree, never from the candidate or the caller's working directory.
HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent)]
try:
    import release_manifest
    import verify_return as handoff
finally:
    del sys.path[:2]


def inventory(directory):
    handoff.require(not directory.drive.startswith("\\\\") and not str(directory).startswith("//"),
                    "UNC and device paths are unsupported")
    info = directory.lstat()
    handoff.require(stat.S_ISDIR(info.st_mode) and not handoff.is_reparse_point(info),
                    "expected a local candidate directory without links")
    files = {p.name: handoff.plain_file(p) for p in directory.iterdir()}
    handoff.require({"SHA256SUMS", "BUILD-METADATA.json"} <= files.keys(),
                    "missing review records or wrong filename case")
    return handoff.file_identity(info), files


def check_sidecars(directory, files, assets, hashes, target):
    # Match verify_cli_archives.py's CI paths without unpacking the archives.
    for name in assets:
        if not name.endswith(".tar.gz") or name + ".sha256" not in files:
            continue
        prefix = "signing-core/dist/" if name == f"clearsign-{target}.tar.gz" else "dist/"
        expected = f"{hashes[name]}  {prefix}{name}\n".encode("ascii")
        with handoff.open_input(directory / (name + ".sha256")) as stream:
            handoff.require(stream.read(len(expected) + 1) == expected,
                            f"archive checksum disagrees with {name}")


def read_metadata(path, hashes, commit):
    handoff.require(path.name in hashes, "missing metadata checksum")
    metadata = handoff.record(path, hashes[path.name])
    handoff.require(set(metadata) == {
        "version", "commit", "artifacts", "reproducibleTarget",
        "referenceType", "releaseMode", "distributionSecurity",
    }, "unexpected build metadata fields")
    handoff.require(metadata["commit"] == commit, "candidate commit differs from review")
    version = metadata["version"]
    handoff.require(isinstance(version, str) and version.isascii(), "invalid release version")
    ref, mode = metadata["referenceType"], metadata["releaseMode"]
    handoff.require((ref, mode) in (("branch", "branch-candidate"), ("tag", "unsigned-evaluation")),
                    "expected an unsigned branch candidate or evaluation tag")
    # Python considers 0 equal to False. Preserve the distinction in the JSON policy.
    expected = release_manifest.distribution_security(ref, mode)
    handoff.require(json.dumps(metadata["distributionSecurity"], sort_keys=True)
                    == json.dumps(expected, sort_keys=True), "unexpected distribution policy")
    return metadata


def prepare_request(directory, reviewed_sums_sha256, commit):
    pin = handoff.sha256_pin(reviewed_sums_sha256)
    handoff.require(handoff.matches("[0-9a-f]{40}", commit),
                    "expected a full lowercase commit ID")
    root, files = inventory(directory)
    hashes = handoff.reviewed_hashes(directory, pin)
    metadata_path = directory / "BUILD-METADATA.json"
    metadata = read_metadata(metadata_path, hashes, commit)
    version, ref, mode = metadata["version"], metadata["referenceType"], metadata["releaseMode"]
    assets = set(release_manifest.required_assets(version))
    product = release_manifest.product_name(version)
    handoff.require(product == handoff.product_name(version), "installer naming policies disagree")
    handoff.require(set(hashes) == assets | {metadata_path.name}, "wrong checksum file set")
    handoff.require(assets <= files.keys(), "missing candidate file or wrong filename case")
    # Bind the SBOM to the review before the manifest verifier parses it.
    sbom = f"{product}.spdx.json"
    handoff.require(sbom in assets, "unexpected SBOM filename")
    handoff.check_artifact(directory / sbom, hashes[sbom])
    release_manifest.verify(directory, version, commit, ref, mode)
    check_sidecars(directory, files, assets, hashes, metadata["reproducibleTarget"])

    # Match the return verifier's exact slots. No candidate-supplied paths or jobs.
    hosts = handoff.installer_hosts(product, version)
    handoff.require(hosts.keys() <= assets, "unexpected installer policy")
    handoff.require(len({hashes[name] for name in hosts}) == len(hosts),
                    "duplicate installer input")
    # The verifier reads SHA256SUMS itself. Recheck every asset against the
    # original pinned mapping, independent of anything reopened during verify.
    for name in sorted(assets):
        handoff.check_artifact(directory / name, hashes[name])
    handoff.pinned_bytes(metadata_path, hashes[metadata_path.name])
    handoff.pinned_bytes(directory / "SHA256SUMS", pin)
    handoff.require(inventory(directory) == (root, files), "candidate changed during verification")

    return {
        "format": "taldoko-installer-request-v1",
        "version": version,
        "commit": commit,
        "referenceType": ref,
        "releaseMode": mode,
        "reviewedSumsSha256": pin,
        "artifacts": {name: {"host": host, "inputSha256": hashes[name]}
                      for name, host in hosts.items()},
    }


def main(argv=None):
    parser = handoff.ReportParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("reviewed", type=Path, help="complete, read-only candidate directory")
    parser.add_argument("--reviewed-sums-sha256", required=True, action="append",
                        help="independently approved SHA-256 of the exact SHA256SUMS bytes")
    parser.add_argument("--commit", required=True, action="append",
                        help="independently approved full source commit")
    args = parser.parse_args(argv)
    if len(args.reviewed_sums_sha256) != 1 or len(args.commit) != 1:
        parser.error("supply each review pin exactly once")
    try:
        request = prepare_request(args.reviewed, args.reviewed_sums_sha256[0], args.commit[0])
    except OSError as error:
        parser.exit(1, f"Request refused. Cannot read candidate ({error.strerror}).\n")
    except (RecursionError, AttributeError):
        parser.exit(1, "Request refused. Malformed candidate JSON.\n")
    except ValueError as error:
        parser.exit(1, f"Request refused. {error}\n")
    print(json.dumps(request, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
