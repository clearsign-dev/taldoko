# Taldoko installed Windows app check

For rebuilt installers, use [the repacking procedure](Repacking.md) for both
passes. Run its outer check before opening either installer. Use the
[direct receipt check](README.md) only when the signer received the
original installers unchanged.
Obtain separate, immutable captures of the installed `clearsign-desktop.exe`
from each installer. Both must trace to the same independently authenticated,
immutable release source. Keep the evidence linking each capture to its exact
returned installer digest. The two path labels alone cannot establish custody.

## Preserve one executable

The [Windows build](../../desktop/README.md) disables the installer-specific
bytes Tauri would otherwise write into the executable. The branch workflow
hashes the compiled app **before** bundling and checks both installed copies
against it. This is an unsigned build consistency check.

For a future signed build, obtain approval for the exact unsigned application
and packaging inputs. Have the separate signer sign and timestamp the app
once. Package that same signed file in both formats without modifying it.
Review and sign the outer installers separately. Check the NSIS uninstaller
and any other embedded executables separately too. Compare the installed
application to the independent **signed** executable pin below. The unsigned
build hash will differ. No signing credentials belong on a build runner.

## Run offline

Use a disconnected, credential-free Windows host with trusted Python 3.11+.
Keep reviewed copies of `verify_windows_app.py` and `verify_return.py` together
in a trusted tools folder outside the captures. Use trusted local parent
directories. Run from the tools folder.

- Set `$MsiExe` and `$NsisExe` to the two absolute, local installed file paths.
- Obtain `$ExePin` from independent approval of the exact **final signed
  executable** bytes. Both copies must match this one lowercase SHA-256 digest.
  Installer hashes and the unsigned build hash cannot substitute for it.
- Get `$Thumbprint` from independently approved publisher policy. Use the
  publisher leaf certificate’s SHA-1 thumbprint, 40 hex digits without spaces.
  Never derive either pin from the delivery under test.

```powershell
python -I -S -B .\verify_windows_app.py --msi-exe $MsiExe --nsis-exe $NsisExe `
  --reviewed-exe-sha256 $ExePin --windows-thumbprint $Thumbprint
if ($LASTEXITCODE -ne 0) { throw "Stop the Windows handoff" }
```

Stop on any error or missing evidence. Keep the JSON report with the receipt
and both custody records. The verifier checks [x64 PE headers](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format)
and rechecks file identity and hashes after both [cache-only Authenticode checks](https://learn.microsoft.com/en-us/windows/win32/api/wintrust/ns-wintrust-wintrust_data).
It requires the pinned publisher and a timestamp through the shared verifier.
It never runs an installer or executable, signs, or edits the registry or trust stores.

This check cannot establish full payload identity, fresh revocation status or
release approval. Review the remaining installed files and installer actions separately.

## Tests

```powershell
python -I -S -B -m unittest discover -p test_verify_windows_app.py -v
```

The tests simulate publisher success. Windows CI also exercises native refusal
of an unsigned fixture. These tests provide no evidence of a real issuer signature.
