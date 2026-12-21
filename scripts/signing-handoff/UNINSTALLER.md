# Check the captured NSIS uninstaller

**After capture only.** Before installation, complete the [outer-only check](Repacking.md#run-twice) and independent trust review. Keep the full repacking check and a separate record linking the captured [`uninstall.exe`](../../.github/workflows/release.yml#L749) to that exact setup. This tool never installs or runs either file.

A publisher certificate from a Windows-trusted code-signing issuer is still required. The current unsigned Tauri bundling process may need changes to embed a separately signed and timestamped uninstaller before setup signing. Signing setup alone cannot sign the installed uninstaller.

## Run offline

Use disconnected Windows with Python 3.11+ and no signing credentials. Keep `verify_uninstaller.py`, `verify_windows_app.py` and `verify_return.py` together in a reviewed tools directory outside the evidence.

Set these variables in Command Prompt using independently authenticated approvals.

- `SETUP` and `UNINSTALLER` are absolute local paths to the final `Taldoko_<version>_x64-setup.exe` and the captured `uninstall.exe`. Use immutable snapshots and trusted parents without links or junctions.
- `SETUP_SHA256` is the final setup receipt’s approved `outputSha256`. `UNINSTALLER_SHA256` covers the exact signed uninstaller approved before packaging. Both are 64 lowercase hex digits. Never take the expected values from the files under test.
- `THUMBPRINT` is the approved publisher leaf certificate’s SHA-1 thumbprint for both files, 40 hex digits without spaces.
- `OUT` is a fresh, empty output directory outside the inputs. Run from the tools directory.

```bat
python -ISB verify_uninstaller.py --setup "%SETUP%" --uninstaller "%UNINSTALLER%" ^
  --setup-sha256 "%SETUP_SHA256%" --uninstaller-sha256 "%UNINSTALLER_SHA256%" ^
  --windows-thumbprint "%THUMBPRINT%" > "%OUT%\windows-uninstaller.json"
if errorlevel 1 echo STOP. Discard the output.
```

Require exit 0 and one complete `taldoko-uninstaller-report-v1` JSON line. Preserve the UTF-8 bytes including the final LF. Pin the report in the comparison evidence outside the downloads. Help and failures use stderr.

The tool checks setup first, then the capture. It checks both file hashes, x86 or x64 executable headers, cached Windows trust, publisher and timestamp. Read handles limit writes during the checks. Capture origin and fresh revocation status still need independent review. Both `custodyVerified` and `releaseAuthorized` stay false.

## Inert tests

```bat
python -ISB -m unittest discover -s . -p test_verify_uninstaller.py -v
```

All successful trust responses are simulated. Windows also tests native rejection of each unsigned fixture.
