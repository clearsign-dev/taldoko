# Taldoko desktop reviewer

Build from the repository root with Node.js, Chrome, Python 3, the pinned Rust
toolchain and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/).

```sh
rustup target add wasm32-unknown-unknown
app/build.sh
cd desktop
npm ci
# macOS or Linux
npm run build -- -- --locked
```

On Windows, after `npm ci`, run these two commands instead of the final line.

```sh
npm run build -- --no-bundle -- --locked
npm run bundle:windows
```

The Windows build uses [Tauri’s packaging option](https://v2.tauri.app/reference/cli/)
to preserve one executable for both installers. This app has no per-format
updater. An updater that needs the installer type would require a new packaging
and verification design. Both installers are unsigned test builds.

This generates the review window before Tauri packages the application. macOS
builds an app and DMG, Windows an MSI and EXE, and Linux a Debian package and
AppImage. The [standalone version](../app/README.md) runs the same Rust
reviewer as WebAssembly.

## Review a public example

Choose **Payment list** and **Try ENS demo**. The first address ends in 6 on
the list and 7 in the test proposal. The edited copy omits the original hash.
Compare the full addresses, all four transfers and the computed hash.
Choose **Original batch**. The rows now match and the hash agrees with the
public record. Both results start with **BLIND · Do not sign**. Look for
the same warning below the timestamp in **Copy record**. A match here
only shows that two files from the same source agree.
An independent review starts with a separate, authenticated list.
[See the expected hashes](../app/README.md#try-the-payment-comparison).

The v0.1.7 download predates payment comparison. Build this branch
to exercise the new command. Use public fixtures and no real funds.

The reviewer requests up to 1180 × 900 logical pixels. On macOS it measures
the frame, including the title bar, and fits it between the menu bar and Dock
when the app opens. You can resize it afterwards. It needs at least 360 × 360
plus the window frame. On Wayland the compositor decides where it opens.
At narrow widths, scroll down from the input to see the review.

## What the window trusts

The window sends original JSON text to the local Rust commands
`review_transaction` or `check_payments`. The `build_info` command reports
the native build version. The desktop host, WebView and display must be
trusted. No keys or signatures are needed. A successful review cannot bind
a wallet to the displayed transaction or establish how a contract will behave.

Local review works without a connection. An explicit fetch by hash contacts
Safe's transaction service with the selected network and hash. Taldoko
ignores the service's decoded description. The payment comparison has no fetch
step. New single-record history stays in this window. **Forget history** also removes
history saved by earlier versions in the same WebView, subject to storage
permissions. Use **Clear** to discard the open record.

## Distribution

The [release workflow](../.github/workflows/release.yml) tests installed packages
on Linux and Windows. It starts the installed application on macOS. Branch
candidates have no publisher signature. A release tag can only stage an
unpublished draft. Signed mode is disabled pending a
separately administered signing system. The macOS linker may apply an ad hoc
signature, which identifies no publisher.

The Apple silicon app declares macOS 11.0 as its minimum. Packaging checks
that the installed executable and app metadata agree. This check does not
establish compatibility with every macOS version since 11.0.

See the [upgrade guide](UPGRADING.md) for earlier installations and the
[release record](../docs/15-release-signing.md) for platform-specific
checks. Reproducible CLI and device hashes do not apply to desktop installers.
