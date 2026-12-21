# Taldoko macOS app handoff

Use the [repacking procedure](Repacking.md) for both passes when the DMG
was rebuilt. Use the [direct receipt check](README.md) only when the signer
received the original DMG unchanged. After the outer check, obtain a read-only
copy of the final `.app` with documented custody back to that exact DMG. Keep both
reports and the independent before-and-after payload inventory together. A passing
app check grants no release authority. The [signed release block](../../docs/15-release-signing.md)
still applies.

## Run offline

Use a disconnected, credential-free Mac, trusted Python 3.11+ and a reviewed copy
of `verify_macos_app.py` outside the app. Use an immutable local snapshot with
trusted parent directories. Set `APP` to the bundle path, `TEAM_ID` to the
independently approved ten-character Apple Team ID and `VERSION` to the reviewed
release version without a leading `v`. Never infer these pins from the return.

```sh
python3 -I -S -B verify_macos_app.py "$APP" \
  --apple-team-id "$TEAM_ID" --version "$VERSION"
```

**Stop on any nonzero exit.** Preserve the original and the diagnostic. An
unavailable local ticket or missing trust material can block verification.
Exit zero prints one JSON report. Record its UTC timestamp and main executable
SHA-256 with the receipt. That hash covers only the signed executable.

## What the check establishes

- The [Developer ID Application requirement](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements/)
  checks Apple's anchor, issuer and leaf extensions, Team ID and signing identifier.
  The signed plist must match the version, `com.anticsdecoded.clearsign` and
  `clearsign-desktop`. These machine identifiers stay fixed across the name change.
- Apple's [static validator](https://developer.apple.com/documentation/security/static-code-validation-flags)
  checks resources, strict bundle structure, symlink restrictions and nested code
  in standard locations with [network access disabled](https://developer.apple.com/documentation/security/seccsflags/nonetworkaccess).
  The current release uses one arm64 slice. Other layouts require separate review.
- The main signature must have a [secure timestamp](https://developer.apple.com/documentation/technotes/tn3161-inside-code-signing-certificates/)
  and the [hardened runtime flag](https://developer.apple.com/documentation/security/seccodesignatureflags).
  Ad hoc and linker signatures fail. Review helper identities and runtime exceptions separately.
- Apple's [notarized requirement](https://github.com/apple-oss-distributions/Security/blob/main/OSX/libsecurity_codesigning/lib/notarization.cpp)
  must recognize a ticket locally. A cached ticket can suffice. Check the
  [acceptance log and distribution staple](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)
  independently. Current revocation status, Gatekeeper and clean installation remain separate checks.

The verifier never launches, mounts, modifies, signs or submits the app.
Keep the snapshot immutable throughout. The extra file identity and executable
hash comparisons cannot detect every concurrent change.

## Tests

From the repository root run the existing discovery command.

```sh
python3 -B -m unittest discover -v -s scripts/signing-handoff
```

The new tests simulate successful responses. On macOS they also compile the
requirement with Apple's `csreq` and check native rejection of inert inputs.
A successful end-to-end check still requires a genuine Developer ID return.
