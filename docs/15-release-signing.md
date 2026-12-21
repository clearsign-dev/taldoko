# Release signing and verification

**Production distribution is blocked.** The repository builds and tests unsigned
candidates. A branch build creates Actions artifacts. A successful tag push can
stage an unpublished draft, labelled for evaluation. No job promotes that draft.

The [v0.1.7 downloads](https://github.com/clearsign-dev/taldoko/releases/tag/v0.1.7)
still carry the original ClearSign name. They are unsigned and predate payment
comparison. Earlier releases keep their original files. Taldoko builds from
0.1.8 use `Taldoko_` for installers, `Taldoko.spdx.json` for the software
inventory and `taldoko.html` for the standalone reviewer. See the
[upgrade guide](../desktop/UPGRADING.md) before installing over ClearSign.

## Sending installers to a separate signer

Build code must never run with access to a publisher's key. Use a separate
signing system with its own administration. It must accept only approved,
immutable files identified by digest. Keep repository builds, dependency
installation, app launches and installer tests outside that system.

1. Review the source and candidate on a trusted machine. Pin the commit and
   the SHA-256 of `SHA256SUMS` independently. Use the
   [offline request tool](../scripts/signing-handoff/Request.md) to check the
   candidate and list the three installers. It sends nothing.
2. Authenticate the signer's receipt separately. If the signed app was
   packaged into new installers, verify the [repackaged files](../scripts/signing-handoff/Repacking.md)
   against separately approved app and packaging records. The
   [direct return verifier](../scripts/signing-handoff/README.md) only
   accepts the exact original installers as signing inputs.
3. Check the [macOS app](../scripts/signing-handoff/MACOS.md) inside the
   returned disk image and the [Windows executables](../scripts/signing-handoff/WINDOWS.md)
   from both installers. Keep independent records of which changed bytes the
   signing and notarization process allows. Verify the final payloads.
4. Check trust, revocation, timestamping and notarization online, then repeat
   clean installs and upgrades without access to signing credentials.
5. Verify the [Windows uninstaller](../scripts/signing-handoff/UNINSTALLER.md)
   and [both Mac CLI programs](../scripts/signing-handoff/MAC-CLI.md) separately.
   Compare the [complete download set](../scripts/signing-handoff/Downloads.md)
   against the approved build and records. These checks leave publication disabled.

The [verification workflow](../.github/workflows/verify.yml) tests rejection by
native APIs and simulates other signing results. It cannot provide a publisher
identity, prove a real signature was issued or authorize a release.

## What the workflow enforces

A branch build always gets `branch-candidate`. Tags require an explicit
`CLEARSIGN_RELEASE_MODE=unsigned-evaluation`. Windows packages and the macOS
disk image must be unsigned. The app may have an identity-free ad hoc linker
signature. The check rejects a signing authority, Apple Team ID, Gatekeeper
acceptance or stapled ticket on an evaluation build.

`BUILD-METADATA.json` records the selected mode. The metadata tooling can
describe externally signed files, but the build workflow rejects `signed`.
Changing a repository variable cannot turn on publication.

### Which comparisons block a release

[Branch verification](../.github/workflows/verify.yml) can give a notice when
the two fresh canonical builds agree with each other but differ from the
record. A green branch check alone is insufficient. Run the [release
workflow](../.github/workflows/release.yml) manually on the intended **branch**.
Use the run's commit ID when reviewing the result. The installer validation
and signer-image boot can finish at different times. Wait for both.
Only a successful release tag push can reach the
[draft workflow](../.github/workflows/publish-release.yml).

From a clean checkout with the [platform prerequisites](../platform/README.md),
verify the two original records without modifying them.

```sh
set -eu
(cd signing-core && cargo fetch --locked)
SKIP_HOST_BUILD=1 signing-core/scripts/reproducible-cross-check.sh
platform/signer-image/check-reproducible.sh
git diff --exit-code HEAD -- signing-core/EXPECTED-HASHES.txt platform/signer-image/EXPECTED-HASHES.txt
python3 -I -B platform/signer-image/run.py
```

If a reviewed source or toolchain change intentionally changes the outputs,
explain the difference first. In a separate branch, append `--record` to the
affected build command above. Update the canonical record before rebuilding
an image that includes a changed device binary. Each script replaces its own
record only after two successful, matching builds. Review the complete diffs
and repeat the default checks from a clean copy on another machine before
tagging. An unexpected difference is a reason to stop.

When setting `ARTIFACTS`, use an empty directory. A failed export can leave
only part of the set in that directory. Discard it on any error. The hash
record is replaced only after all exports succeed.

### Check the CLI inside the archives

The [archive check](../scripts/verify_cli_archives.py) runs when the workflow
assembles the candidate and again after downloading it for tag preparation.
To repeat it, use trusted source for the exact same commit. Save all four CLI
archives and `BINARY-SHA256` in `dist`. Check the release checksums and
provenance separately. No extraction or execution of the binaries is needed.

```sh
python3 -I -B -S scripts/verify_cli_archives.py dist
```

Each archive must contain the expected directory, executable, guide and two
licences in the release format. Files are compared with this checkout. The
executable header must agree with the named platform and architecture. This
does not validate the rest of the executable. Only the ARM64 Linux executable
is compared with a reproducible digest. Its bytes must agree with both the
published binary checksum and the source pin. Any CI archive checksum files
present are checked too. These intermediate files are absent from downloads.

Run this command on candidates produced by the current packaging workflow.
It is independent of publisher signatures, notarization and installer testing.

### Additional checks on a tag

The workflow checks known filenames, the software inventory, the source
commit and the release mode. The checksums cover every release file except
the checksum list itself. GitHub build attestations provide evidence of where
a file was built. They cannot establish a platform publisher or confirm that
the software is safe.

Pull requests, main branch checks and release builds require
[`npm audit`](https://docs.npmjs.com/cli/v11/commands/npm-audit/) to pass for
both JavaScript lockfiles, including development dependencies such as the
desktop packager. These checks query the registry without installing packages or
running install scripts. A reported advisory or failed query stops the job.
An unchanged lockfile can receive a new advisory between mobile builds.

Pull requests and release builds run the [dependency audit](../scripts/audit_dependencies.py)
for the core, benchmarks, fuzz targets and desktop. Known vulnerabilities,
unsoundness findings and yanked packages block the build. Maintenance warnings
remain visible. The two lockfiles containing Alloy's optional `crypto-bigint`
0.5.5 can use one exception for [RUSTSEC-2026-0387](https://rustsec.org/advisories/RUSTSEC-2026-0387.html)
only if Cargo confirms the supported versions in both the default and
all-feature graphs across targets. Missing or failed checks block the job.

The draft workflow runs from the default branch. It has no checkout step and
executes no code from the tag. It resolves the exact tag, checks the file list
and verifies the manifest and digests before uploading the listed files.
The upload uses `--verify-tag --draft --prerelease`. Only administrators with
access to drafts should review these files. Keep customer links on released
versions.

Draft jobs run one at a time per tag. Just before creation the job checks
every page of the authenticated release list. It stops if the lookup fails
or the exact tag already has a release, even a draft with missing assets.
Inspect the release and upload log before retrying. The workflow never edits,
resumes, deletes or publishes a release. Avoid manual release actions for the
same tag while staging. They can occur between the check and creation.

## Accounts and credentials

### macOS

Use [Apple organization enrolment](https://developer.apple.com/programs/enroll/)
to publish under the legal entity's name. The Account Holder manages
[Developer ID certificates](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/).
Keep the private key and notarization credentials in the separate signing
system. Sign the app and disk image, submit them through Apple's
[notarization process](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
and verify the tickets on the delivered files. Independently pin the expected
Apple Team ID before checking the return.

### Windows

Check [Microsoft's eligibility rules](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)
before choosing a provider. As of 18 December 2026, Microsoft does not list
Nigeria for Artifact Signing Public Trust. Confirm an issuer can validate the
publisher's legal entity and country before paying. Choose an approved
hardware-backed or managed signing service. Never export a protected key to
satisfy a workflow.

Pin the publisher's leaf certificate thumbprint independently. Have the
signer timestamp the executable once and preserve those [same signed bytes
in both packages](../scripts/signing-handoff/WINDOWS.md). Sign and timestamp
the MSI and setup EXE separately. Verify the trusted chain
and the timestamp for each file. A valid signature cannot guarantee that
SmartScreen will suppress a warning.

### GitHub and Linux

The workflow requests short-lived GitHub credentials to attest the build.
Check the resulting provenance and the release checksum for each Linux file.
The Debian package and AppImage have no separate publisher signature in this
distribution channel.

## Release operator checklist

1. Freeze a reviewed commit. Check the version across packages. Regenerate
   the benchmark report and reproduce both hash records on another machine.
2. Run the release workflow on that exact branch commit and wait for every
   build and test. Verify the existing candidate without rewriting its manifest.
3. Exercise the separate signer with test identities, then require independent
   approval of the production identity, signing request and returned payloads.
4. Commission a review of the release path for signed bytes. The current job
   stops at an unsigned draft. Do not publish that draft or create a stable
   tag while these steps are outstanding.
5. Before publishing signed files, verify the final checksums, inventory,
   provenance, native signatures, notarization, installation and upgrades
   on clean machines. Run the historical and payment fixtures. Require
   independent release approval and protect the tag and environment.
6. After publication, check the downloaded bytes against the final records.
   Retain the workflow, source commit, hashes, software inventory and signing
   evidence. Never move a tag or replace a released file. Use a new version
   if a published byte must change.

Review repository permissions and environments separately. A maintainer with
release access can still publish manually. A draft-only workflow cannot
enforce two-person approval in repository settings.

## Desktop dependency remediation

The October 2026 audit found `quick-xml` 0.38.4 through
`plist -> tauri` affected by RUSTSEC-2026-0194 (quadratic duplicate-attribute
checking) and RUSTSEC-2026-0195 (unbounded namespace allocation). The desktop
lockfile now uses `plist` 1.10.3 and `quick-xml` 0.42.0. These parsers are in the
Tauri desktop dependency graph, outside Taldoko's transaction decoder; no path
from transaction bytes to plist XML was found, but malformed XML in packaging
or platform metadata could still consume release-machine resources.

The same lockfile moved `tokio` 1.53.1 to 1.54.1 to clear
RUSTSEC-2026-0386. Taldoko does not directly construct Tokio `AsyncFd` values,
so no reachable exploit was demonstrated, but retaining a known I/O-safety
warning in the installer runtime was not justified. The updated lockfiles remove the yanked versions found in December.
Review the maintenance warnings again before each candidate.

## User verification

### Historical ClearSign downloads

The [v0.1.7 prerelease](https://github.com/clearsign-dev/taldoko/releases/tag/v0.1.7)
is unsigned. GitHub can verify which files were shipped and the workflow
that built them. These checks do not establish a platform publisher.

For example, save the v0.1.7 Mac disk image in a new directory. From that
directory run each command with the [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify)
while online. Stop on any failure. Do not open the disk image to check it.

```sh
gh release verify-asset v0.1.7 ClearSign_0.1.7_aarch64.dmg --repo clearsign-dev/taldoko
gh attestation verify ClearSign_0.1.7_aarch64.dmg \
  --repo clearsign-dev/clearsign --deny-self-hosted-runners \
  --source-ref refs/tags/v0.1.7 \
  --source-digest f87057b13b5038ab4aa66407b9e539a4f82b29f5 \
  --signer-digest f87057b13b5038ab4aa66407b9e539a4f82b29f5 \
  --signer-workflow clearsign-dev/clearsign/.github/workflows/release.yml
```

The [release check](https://cli.github.com/manual/gh_release_verify-asset)
uses the current repository. The [build](https://github.com/clearsign-dev/taldoko/actions/runs/40380948103)
ran before the rename. Its certificate records `clearsign-dev/clearsign`.
Keep that exact identity for this tag. For another v0.1.7 asset, replace
the filename in both commands. Do not use these pins for newer builds.

- [v0.1.4](https://github.com/clearsign-dev/taldoko/actions/runs/40164327849)
  also used the previous name. Use the v0.1.4 asset name, replace both tag
  references and set both digests to `3950482f208de48b94ef25c731eee22fba48c01d`.
- v0.1.2 lists all files except `SHA256SUMS` in that checksum list. Its
  workflow did not issue build attestations. For v0.1.0 and v0.1.1 only the
  four CLI archives appear in the list. Their Linux ARM64 entry includes
  a `signing-core/` directory prefix. v0.1.1 installers have v0.1.0 filenames.
  Keep downloads from different tags in separate folders.

When comparing checksums, confirm that the exact file you downloaded has
a matching entry. A checksum list from the same download location alone
cannot authenticate its source.

### Platform signatures

On a `signed` release, inspect the macOS Developer ID identity and notarization
ticket. These commands are expected to reject an `unsigned-evaluation` build:

```sh
codesign --verify --deep --strict --verbose=2 /Applications/Taldoko.app
spctl --assess --type execute --verbose=4 /Applications/Taldoko.app
xcrun stapler validate /Applications/Taldoko.app
```

On a `signed` release, inspect the Windows installer in PowerShell before running
it. An `unsigned-evaluation` build must report `NotSigned` instead:

```powershell
Get-AuthenticodeSignature .\Taldoko_VERSION_x64-setup.exe | Format-List
```

The status must be `Valid`; inspect the displayed signer rather than accepting
an arbitrary valid certificate.

For a future signed release, verify the final files against that release's
independently reviewed tag, source commit and workflow. A build attestation
for an unsigned input cannot cover bytes changed during signing.

Official references: [Tauri macOS signing](https://v2.tauri.app/distribute/sign/macos/),
[Tauri Windows signing](https://v2.tauri.app/distribute/sign/windows/),
[Apple Developer membership](https://developer.apple.com/programs/whats-included/),
[Apple Developer ID certificates](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/),
[Microsoft code-signing options](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options),
[Artifact Signing prerequisites](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart),
[GitHub artifact attestations](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations),
[protected environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments),
and [immutable releases](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases).
