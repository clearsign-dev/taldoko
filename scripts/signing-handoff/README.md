# Verify returned Taldoko installers offline

`verify_return.py` checks one platform's **outer installers** after an external
signing job. It answers two questions. Do the bytes match the approved build
and the signer's recorded return? Does the host OS verify the expected publisher
and report a timestamp on each returned file?

Run a separately reviewed copy of this single file on an isolated, credential-free
verification host with trusted Python 3.11+ and a trusted local temporary directory.
Use local, read-only handoff media or immutable snapshots with trusted parent
directories. Keep the verifier and its working directory outside both inputs.
The tool uses the standard library and system APIs. It never runs candidate
code, mounts images, installs software, signs, or changes release metadata.
The repository's [signed-mode block](../../docs/15-release-signing.md) stays in force.

If the signed app was packaged into new installers, use the
[repackaging checks](Repacking.md) instead. Keep the original review
records unchanged. Never treat a new installer as an original signing input.

The [Mac CLI programs](MAC-CLI.md) and [NSIS uninstaller](UNINSTALLER.md)
need their own checks. The [download comparison](Downloads.md) reconciles
these reports and the repackaged installers with the original build.

## Establish trust before running

1. **Reviewer** — Verify the complete original candidate with the existing
   `scripts/release_manifest.py verify` on the review host. Check the source,
   provenance, unsigned-build gates and intended run. Record the SHA-256 of the
   exact `SHA256SUMS` bytes in the independent approval record. Keep the original
   files unchanged. Use this same pin on both platforms. The optional
   [request planner](Request.md) lists the three reviewed inputs and hashes.
2. **External signer** — The separately administered service must restrict its
   job to those approved inputs. It must record each input and final output
   digest, including any changes from stapling, in the receipt below. Obtain the
   SHA-256 of the exact receipt bytes through an authenticated channel independent
   of the returned files. This receipt format is a proposed interface. No signer
   or authenticated delivery service is included here.
3. **Verifier** — Get the expected public Team ID or certificate thumbprint from
   independently approved publisher policy. Never derive either pin or the
   expected identity from the delivery being checked. A rewritten receipt and
   a matching hash beside it provide no authentication.

## Inputs

`reviewed/` contains the original `SHA256SUMS`, `BUILD-METADATA.json` and the
platform's original installer files. The rest of the candidate may remain there.
Only `branch` / `branch-candidate` and `tag` / `unsigned-evaluation` inputs qualify.

For 0.1.8 and later, each return directory contains exactly `receipt.json` and
the files for its host. Replace V with the complete version, including any
prerelease suffix. The full reviewed build uses `Taldoko.spdx.json` and
`taldoko.html`. CLI archive names still begin with `clearsign-`.

| Host | Required files for version V |
| --- | --- |
| macOS | `Taldoko_V_aarch64.dmg` |
| Windows | `Taldoko_V_x64_en-US.msi` and `Taldoko_V_x64-setup.exe` |

This macOS example uses fictitious values. Keep the existing receipt format ID
for every version. For Windows, include both filenames under `artifacts`,
each with its own digest pair.
Use a full lowercase commit ID, lowercase SHA-256 hex and UTF-8 JSON. Each
metadata, sums or receipt file is limited to 64 KiB. Preserve exact line endings.

```json
{
  "format": "clearsign-installer-return-v1",
  "version": "0.1.8",
  "commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "reviewedSumsSha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
  "artifacts": {
    "Taldoko_0.1.8_aarch64.dmg": {
      "inputSha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
      "outputSha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
    }
  }
}
```

## Run on each native host

Supply the public values above in the shell variables. Apple Team IDs use ten
uppercase letters or digits. Windows thumbprints use 40 hex digits without spaces.

```sh
python3 -I -S -B verify_return.py ./reviewed ./mac-return \
  --reviewed-sums-sha256 "$REVIEW_PIN" --receipt-sha256 "$MAC_RECEIPT_PIN" \
  --apple-team-id "$TEAM_ID"
```

```powershell
python -I -S -B .\verify_return.py .\reviewed .\windows-return `
  --reviewed-sums-sha256 $ReviewPin --receipt-sha256 $WindowsReceiptPin `
  --windows-thumbprint $Thumbprint
```

The tool checks the pinned records, source commit, version, filenames and bytes.
It checks signatures on private byte-only copies, then rechecks those copies
and both sets of original evidence before cleanup. Exit 0 prints one JSON record
with the verified identity, receipt and receipt digest. Archive both platform
results with their approvals. Any nonzero exit blocks acceptance. The result
covers only the listed digests. Recheck the exact bytes wherever they are consumed.

Supply every review pin once. The request and all three verifiers reserve
standard output for one UTF-8 JSON line ending in LF. Help and diagnostics
go to standard error. When saving reports, capture the original bytes without
shell transcoding or newline conversion. Keep the approved hashes with the
corresponding run and commit. A different build of the same version can
produce different installers.

- macOS uses [static code validation](https://developer.apple.com/documentation/security/secstaticcodecheckvalidity(_:_:_:))
  with [network access disabled](https://developer.apple.com/documentation/security/seccsflags/nonetworkaccess).
  The [Developer ID Application requirement](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements/)
  checks Apple's anchor, issuer and leaf extensions, and the certificate's Team ID.
  The [secure timestamp](https://developer.apple.com/documentation/security/kseccodeinfotimestamp) must be present.
- Windows requires [WinVerifyTrust](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-winverifytrust)
  success under Authenticode with [cache-only retrieval](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_data).
  It requires one publisher and one [timestamp countersigner](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-crypt_provider_sgnr)
  without provider errors. SHA-1 identifies the publisher leaf in the
  [verified chain](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/nf-wintrust-wthelpergetprovsignerfromchain).
  All file digests use SHA-256. Missing trust material can block offline verification.

## Historical builds

For 0.1.7 and earlier, retain the original `ClearSign_V_` installer names,
`ClearSign.spdx.json` and `clearsign.html`. The verifier selects the prefix from
the numeric version in the pinned metadata. It rejects mixed names on either
host. Leave the original files, checksums and receipts intact.

## What remains

The two hashes bind a review to the signer's statement. They cannot prove that
repackaging preserved the reviewed payload. The external service still has to
enforce input immutability and attest to the transformation. Independently check
the nested app and executables, notarization, stapling, Gatekeeper, timestamp
policy, current revocation status and clean-machine installation. Exercise the
full handoff with non-production identities on both platforms before considering
any stable release. This check grants no publication authority.

Run the return tests from this folder with
`python3 -I -S -B -m unittest discover -p test_verify_return.py -v`
(use `python` on Windows). They use temporary inert bytes, simulate native success
and failure, and exercise native rejection of unsigned bytes on macOS or Windows.
