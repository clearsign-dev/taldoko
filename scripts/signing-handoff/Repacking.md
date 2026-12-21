# Verify installers rebuilt around a signed app

Taldoko 0.1.8 and later. This is an offline verification interface for a
separate signer. It provides no signing service or release permission.
[Production stays blocked](../../docs/15-release-signing.md).

An installer rebuilt with a signed application has different bytes from the
original unsigned installer. Keep the original [request](Request.md) and
checksums intact. Use this procedure when the app was signed before a new
DMG, MSI or setup EXE was packaged. The [direct verifier](README.md) only
accepts original inputs. Its receipts are incompatible with this procedure.

## Who approves each file

1. **Independent reviewer** — Check the original build, provenance and full
   commit. Freeze the SHA-256 of the exact original `SHA256SUMS`. Record the
   original main executable hash independently. On Windows, compare the
   pre-bundle program to both separate installs. On macOS, compare the app
   from the approved DMG against the full signing input, including resources.
2. **App signer** — On a separate system, sign and timestamp the approved
   app. Use one Windows executable for both installers. Record the app
   receipt digest in an authenticated channel. Independently verify the
   publisher, all app changes, nested code, entitlements and platform
   requirements before repackaging. Keep credentials away from builds.
   This handoff requires two Mac tickets. Submit the signed app to Apple,
   then staple and validate its ticket before packing the app into the DMG.
   Preserve the acceptance log and verify the app again after stapling.
3. **Packaging operator and reviewer** — Repackage on a keyless machine.
   Check the packaging tools, inputs, installer behavior, uninstaller, full
   app and every other payload. Preserve the review as a file. Approve the
   exact packing record digest *before* submitting new outer files to sign.
4. **Installer signer** — Authenticate that approval, verify the exact new
   inputs and sign each one. Record the final digests after timestamping and
   any stapling. On macOS, notarize the signed DMG, retain the acceptance
   log, then staple and validate the DMG ticket before recording its digest.
   Authenticate the receipt digest independently.
5. **Native verifier** — Run the outer check first. Separately check current
   online trust, revocation and the final DMG ticket where applicable.
   Only then obtain app captures on isolated machines. Validate the
   recovered Mac app's own staple again. Keep a separate record tying each
   capture to its final installer digest. Repeat the complete check.

Use independently authenticated pins for every step. A record supplied with
its own digest does not authenticate itself. Stop on any unapproved change.

## Evidence for one platform

Use separate absolute local directories on immutable media, trusted parent
directories with no links, and a separate private writable scratch directory.
Keep the Mac bundle or each installed Windows app in a separate directory.
None of these directories may be the same as or inside another, including
scratch. Keep the tools outside all inputs. Use trusted Python 3.11+ on a credential-free
native verifier with networking disabled. Keep `verify_repack.py`,
`prepare_request.py`, `verify_return.py`, `verify_macos_app.py`,
`verify_windows_app.py` and `../release_manifest.py` in the checkout layout.

| Directory | Exact contents |
| --- | --- |
| Reviewed | Complete original candidate as in [Request.md](Request.md) |
| Packed | Repacked outer signing inputs for this platform, `before.bin`, `after.bin`, `app-receipt.json`, `packaging-review`, `packing.json` |
| Returned | Final installers for this platform and `receipt.json` |

Use the original basenames in each directory. macOS has one DMG. Windows
has both the MSI and setup EXE. The two BIN files are separate copies of
the main executable before and after app signing. The packing review file is
an opaque record. Its contents and conclusions require independent review.

Each JSON record is a UTF-8 object of at most 64 KiB with exactly the
fields below. Use SHA-256 as 64 lowercase hex digits over exact bytes.
Preserve every record's original line endings. Use distinct digests for
the original and each new stage.

**Common fields** in all three records

- `version` without a leading `v`, `commit` as 40 lowercase hex digits,
  `reviewedSumsSha256`, and `host` equal to `macOS` or `Windows`.
- For macOS add `appleTeamId` as ten uppercase letters or digits. For
  Windows add `windowsCertificateThumbprint` as 40 uppercase hex digits.

| Record | Additional fields |
| --- | --- |
| `app-receipt.json` | `format` = `taldoko-app-return-v1`, `inputMainSha256`, `signedMainSha256` |
| `packing.json` | `format` = `taldoko-packing-v1`, `appReceiptSha256`, `inputMainSha256`, `signedMainSha256`, `packagingReviewSha256`, `originalInstallers`, `packedInstallers` |
| `receipt.json` | `format` = `taldoko-repacked-return-v1`, `packingSha256`, `artifacts` |

Both installer maps key exact basenames to SHA-256 values. The receipt's
`artifacts` maps the same basenames to objects with `inputSha256` for the
repacked file and `outputSha256` for the final file. See the
[inert examples](test_verify_repack.py) for the literal objects.

## Run twice

From this directory, run the appropriate command using the approved pins.
Keep stdout only on exit 0. Any failure blocks the next step.

```sh
python3 -ISB verify_repack.py "$REVIEWED" "$PACKED" "$RETURNED" \
  --scratch "$SCRATCH" --commit "$COMMIT" --reviewed-sums-sha256 "$SUMS" \
  --original-main-sha256 "$ORIGINAL_MAIN" --app-receipt-sha256 "$APP_RECEIPT" \
  --packing-sha256 "$PACKING" --receipt-sha256 "$RECEIPT" \
  --apple-team-id "$TEAM" --outer-only
```

```powershell
python -ISB .\verify_repack.py $Reviewed $Packed $Returned `
  --scratch $Scratch --commit $Commit --reviewed-sums-sha256 $Sums `
  --original-main-sha256 $OriginalMain --app-receipt-sha256 $AppReceipt `
  --packing-sha256 $Packing --receipt-sha256 $Receipt `
  --windows-thumbprint $Thumbprint --outer-only
if ($LASTEXITCODE) { throw "Stop the Windows handoff" }
```

Keep both exit codes and reports. The first pass must exit zero and return
`taldoko-outer-report-v1` with `app` set to null before opening any installer.
Use `verify_repack.py` for **both** passes with the same approved pins.
The second pass rechecks the installers. It cannot prove when they were opened.
For the second pass replace `--outer-only` with `--mac-app "$APP"` for
the [returned app](MACOS.md) or `--msi-exe $MsiExe --nsis-exe $NsisExe`
for the [two independent captures](WINDOWS.md). Preserve the complete
`taldoko-repacked-report-v1` result. Both results keep `custodyVerified`
and `releaseAuthorized` false.

The checks verify the outer signatures on private snapshots and compare
the captured app to the approved signed main. They do not extract an app,
validate the packaging review, prove capture origin or establish fresh
online trust. Check the final download inventory, metadata, provenance,
installation and rollback separately. Never substitute these reports for
independent approval or feed them into direct-return tooling.

Keep both reports for the [final download comparison](Downloads.md).
