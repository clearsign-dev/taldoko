# Compare the proposed downloads with the reviewed build

This is an offline consistency check for a future Taldoko release. It reads
three snapshots without writing to them or running any candidate code. Use
it after separate native reviews. A match says the proposed files agree
with the pinned records. The [production release remains blocked](../../docs/15-release-signing.md).

## Collect the evidence

Use an independent, trusted checkout at the reviewed commit, with unchanged
licences, manual and hash records. Run Python 3.11 or later from outside the
inputs. Keep the three directories separate, local and immutable. Use
absolute paths under trusted parents without links or junctions. Put no
credentials, private keys or unrelated files in these directories.

1. **Reviewed** holds the complete original unsigned branch candidate,
   including its original manifest. The four intermediate CLI checksum files
   may be present. Keep its independent review record and workflow evidence.
2. **Downloads** holds exactly 14 proposed files. Include the 12 assets in
   the original inventory, the proposed `BUILD-METADATA.json` and the final
   `SHA256SUMS`. Omit intermediate checksums. Only the three signed installers,
   two Mac CLI archives, metadata and checksum list should have changed.
   All four CLI archives must contain the exact manual and licences from
   source. The Linux CLI pin is checked against the checkout.
3. **Evidence** holds `review.json` and the 13 records below. The independent
   reviewer authenticates the expected hashes through separate channels.
   Keep the original report bytes, including line endings. Each JSON file
   is a UTF-8 object no larger than 64 KiB. Never construct approvals by
   hashing an unexpected delivery.

Use the [repackaging procedure](Repacking.md) on each platform. Keep the
exit status, logs and independent chain of custody. Stop before opening an
installer if its first pass or current trust check fails. For each row,
replace `HOST` by `mac` and `windows`. These ten files are byte copies.

| Record | Source |
| --- | --- |
| `HOST-app-receipt.json` | App signer's `app-receipt.json` |
| `HOST-packing.json` | Approved `packing.json` |
| `HOST-receipt.json` | Installer signer's `receipt.json` |
| `HOST-outer.json` | Successful outer-only report with a null app |
| `HOST-full.json` | Successful second pass with the captured app |

Keep the [NSIS uninstaller check](UNINSTALLER.md) as
`windows-uninstaller.json`. Independently authenticate the signed
`uninstall.exe` hash before the capture. Confirm its origin and the setup
hash against the installed return.

For the last two records, keep both standalone CLI programs separate
from the Mac desktop app. The signer must approve an exact original and
output program for **each** target before the new archives are assembled.
Review the signing changes independently. For both programs, the signing
identifier in this proposed policy is `com.taldoko.cli`.

- `cli-receipt.json` is the Mac CLI signer's authenticated receipt. Use
  the fields below. Hash the raw programs, not the tarballs.
- `cli-report.json` is the successful [Mac CLI check](MAC-CLI.md) on
  separate copies of both final programs. The comparison reads each
  original and final archive in memory and checks those program hashes.

```json
{
  "format": "taldoko-mac-cli-return-v1",
  "commit": "<40 lowercase hex>",
  "version": "0.1.8",
  "reviewedSumsSha256": "<original manifest pin>",
  "appleTeamId": "<approved Team ID>",
  "identifier": "com.taldoko.cli",
  "programs": {
    "aarch64-apple-darwin": {"inputSha256": "<original Arm>", "outputSha256": "<signed Arm>"},
    "x86_64-apple-darwin": {"inputSha256": "<original Intel>", "outputSha256": "<signed Intel>"}
  }
}
```

## Authenticate the comparison

The reviewer supplies `review.json` and communicates its exact SHA-256
independently of these files. Use the agreed version without `v` and the
original full commit. Each SHA-256 is 64 lowercase hex characters. Obtain
the two original app hashes from the initial review. Confirm the Team ID
and Windows certificate independently. The placeholders below are invalid
until replaced with reviewed values.

```json
{
  "format": "taldoko-download-review-v1",
  "version": "0.1.8",
  "commit": "<full commit>",
  "reviewedSumsSha256": "<original manifest pin>",
  "finalSumsSha256": "<final manifest pin>",
  "appleTeamId": "<10 uppercase letters and digits>",
  "windowsCertificateThumbprint": "<40 uppercase hex>",
  "originalMainSha256": {"mac": "<original Mac main>", "windows": "<original Windows main>"},
  "uninstallerSha256": "<signed NSIS uninstaller>",
  "records": {
    "mac-app-receipt.json": "<pin>",
    "mac-packing.json": "<pin>",
    "mac-receipt.json": "<pin>",
    "mac-outer.json": "<pin>",
    "mac-full.json": "<pin>",
    "windows-app-receipt.json": "<pin>",
    "windows-packing.json": "<pin>",
    "windows-receipt.json": "<pin>",
    "windows-outer.json": "<pin>",
    "windows-full.json": "<pin>",
    "windows-uninstaller.json": "<pin>",
    "cli-receipt.json": "<pin>",
    "cli-report.json": "<pin>"
  }
}
```

Run from the root of the trusted checkout. Keep stdout outside all inputs.

```sh
python3 -ISB scripts/signing-handoff/compare_downloads.py \
  "$REVIEWED" "$DOWNLOADS" "$EVIDENCE" --review-sha256 "$REVIEW_PIN"
```

Require exit zero and a complete `taldoko-download-comparison-v1` object
matching the expected review and final checksum pins. Discard any output on
failure. The comparator checks consistency between records. It cannot prove
who authorized them, that the signer made only permitted changes, that a
capture came from an installer, or that the reports were run in order.

The proposed metadata must describe a signed tag. It cannot prove that a tag
or attestation exists. Check the exact tag, final build provenance, packaging
review, signatures, timestamping, online trust, notarization, clean installs,
upgrades and rollback separately. Use independent release approval.
`signaturesVerified`, `provenanceVerified`, `custodyVerified` and
`releaseAuthorized` all stay false.
