# Verify both Mac command-line programs offline

Use this after a trusted operator has extracted the two signed `clearsign` programs separately. Keep these copies outside the release artifacts. The checker reads the files without executing them. It never opens an archive, signs, submits or approves a release.

## Prepare the verification Mac

- Use a disconnected Mac with trusted Python 3.11 or later. Keep `verify_macos_cli.py` beside `verify_macos_app.py` and keep `../verify_cli_archives.py` one directory above them. Run from the tools directory outside the inputs.
- Obtain the approved ten-character `TEAM` independently. Obtain `ARM_SHA` and `INTEL_SHA` from the separate signer’s authenticated record outside the delivery. Each is the lowercase SHA-256 of the **final signed program bytes** for that target. Check the release and target labels. The two pins must differ.
- Set `ARM` and `INTEL` to absolute paths on local read-only volumes or to local files with a macOS user or system immutable flag. Removing write permissions alone is insufficient. Use separate regular files with one link each and trusted parent directories without symlinks. Keep the paths and bytes fixed throughout.
- The proposed signing identifier for both targets is `com.taldoko.cli`. Confirm this policy before signing. The identifier makes no claim about domain ownership.

[Apple issues tickets for standalone binaries and does not support stapling them](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow). Before disconnecting, arrange for the verifier Mac to have the necessary trust material and a cached ticket for **each** exact signed program. A clean offline Mac may refuse both programs. Stop if local recognition fails.

## Run once for the pair

```sh
python3 -ISB verify_macos_cli.py \
  --apple-team-id "$TEAM" \
  --aarch64 "$ARM" --aarch64-sha256 "$ARM_SHA" \
  --x86-64 "$INTEL" --x86-64-sha256 "$INTEL_SHA"
```

Require exit 0 **and** one complete `taldoko-mac-cli-report-v1` JSON line. Preserve stdout exactly as compact UTF-8 with sorted keys and a final LF. Help and diagnostics use stderr. Any failure stops the pair. There is no partial report.

Both files must match their pins and thin Mach-O executable headers before and after the two [static signature checks](https://developer.apple.com/documentation/security/secstaticcodecheckvalidity(_:_:_:)). Each must satisfy the [Developer ID Application requirement](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements/), exact Team ID and identifier, hardened runtime, a certified signing timestamp and local notarization recognition. Times are UTC. The checks depend on immutable inputs and cannot rule out every concurrent change.

Keep the operator’s extraction record and independently compare both hashes with the final archive members. Arrange a fresh, separate online review of [Apple’s acceptance logs](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow), trust and revocation. Check Gatekeeper on a clean Mac. `releaseAuthorized` remains false.

## Test with inert files

```sh
python3 -ISB -m unittest discover -s . -p 'test_verify_macos_cli.py' -v
```

On Windows use `python`. Successful responses are simulated on every host. Only macOS runs native rejection checks.
