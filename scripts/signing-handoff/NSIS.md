# Check the uninstaller before packaging

An NSIS installer can deliver a signed app and still leave an unsigned
uninstaller behind. Signing setup cannot repair that. Keep the signed app
unchanged and finish the uninstaller **before** signing setup.

## Test the compiler without credentials

On a disposable Windows host use Python 3.11+ and the
[NSIS 3.11 archive](https://github.com/tauri-apps/binary-releases/releases/tag/nsis-3.11)
used by [Tauri CLI 2.12.0](https://github.com/tauri-apps/tauri/blob/tauri-cli-v2.12.0/crates/tauri-bundler/src/bundle/windows/nsis/mod.rs).
Require SHA-256 `c7d27f780ddb6cffb4730138cd1591e841f4b7edb155856901cdf5f214394fa1`
before extraction. Use a trusted private local temporary directory.

```bat
python -ISB rehearse_nsis.py "C:\Tools\nsis-3.11\makensis.exe"
```

This test compiles two small fixtures. The first finalizer refuses the
handoff. The compiler must stop with that error. The second appends an
inert marker to the generated uninstaller. The script runs that test setup
in a fresh temporary directory and requires the entire installed file to
match the marked return byte for byte. It never runs the uninstaller.
No Taldoko application, provider or signing keys are involved. A marker
cannot test a real signature, timestamp, uninstaller CRC or uninstall.

## Separate publisher process

The current [desktop build](../../desktop/package.json) deliberately skips
signing. A production packaging operator needs a separately reviewed
[Tauri hook](https://v2.tauri.app/reference/config/#installerhooks)
that preserves all [migration checks](../../desktop/src-tauri/installer-hooks.nsh).
Use a fresh writable copy of the approved signed application and recheck
its hash after packaging. Keep the approved original immutable. Disable
bundle type patching, Tauri signing and any automatic rebuild.

Place a single [`!uninstfinalize`](https://nsis.sourceforge.io/Docs/Chapter5.html#uninstfinalize)
directive at file scope in the reviewed hook. Keep the command path fixed,
quote the compiler’s `%1` argument and require `= 0` **outside** the command.
Restrict the working directory, tool paths, TEMP and TMP to trusted local
paths without shell substitutions. Run on an isolated keyless host.

1. Hold the same compiler invocation. Save the generated uninstaller’s exact
   bytes and SHA-256, build commit, signed app digest and job identity.
   Obtain independent approval before sending a copy to a separate signer.
2. Have the signer timestamp the uninstaller and authenticate both digests.
   Independently verify the signed return, approved publisher and current
   trust. Stop on any mismatch, timeout or interrupted session. Start a new
   review for a new compiler invocation.
3. Replace only the compiler’s temporary file with those verified bytes.
   Recheck the full digest and close the file before reporting success.
   [MakeNSIS embeds the returned bytes](https://github.com/nsis-dev/nsis/blob/v311/Source/build.cpp#L3259-L3301)
   in the same run. Do not assume a second compilation produces identical
   input. Keep the normal CRC check enabled.
4. Include the exact handoff evidence in the [packaging review](Repacking.md).
   Approve and sign setup separately. Verify both installers and current
   trust before installation. In a clean VM, [verify the capture](UNINSTALLER.md)
   against the approved signed uninstaller, check the installed application
   and test uninstall. Preserve the records with the release evidence.

The rehearsal has no production switch. Keep the signing service and its
credentials outside the repository and build hosts. A real signed return
and independent release approval remain outstanding.
