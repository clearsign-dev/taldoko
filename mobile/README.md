# Taldoko for iPhone, iPad and Android

Review public Safe transaction records on a separate device. The native module
runs the Rust decoder locally. There is no account, wallet connection or signing
function. This source build is for evaluation with public data.

## Try a review

- **Review** starts with Chain ID 1 and Safe domain Auto. Tap **Example**,
  then **Review transaction**. The public Bybit record shows why a matching
  signing hash can still come with a CRITICAL warning. Select **v1.3+** to
  clear the result. Review again to see a refusal.
- **Payments** compares a Safe v1.3.0+ proposal with an ordered payment list.
  Tap **Try ENS example**. Payment 1 ends in 6 on the list and 7 in a copy of
  the proposal. The copy omits the original hash. Tap **Original batch** to
  see all four rows match and the public hash return. Both cases retain
  **BLIND**. See the [full hashes](../app/README.md#try-the-payment-comparison).
- **Scope** describes the limits. Compare the entire proposed hash with one
  from an independent trusted display. Stop on any unresolved warning.

For each real workflow, the list must come from an independent source. The
[payment format](../docs/17-payment-review.md) supports up to 32 transfers.
Raw units are integers. The app cannot establish token identity, predict
execution or verify a compromised phone.

## Recover a draft

Starting a file import or clipboard paste removes the current report. If the
replacement fails, is blank or is canceled, the affected editor keeps its
text. The same applies to edits over 32 KiB for a payment list or 1 MiB for
a Safe record, measured in UTF-8 bytes. Deliberate deletion still works.
Retry, edit that field or tap **Use previous text** to confirm what remains.
Resolve each affected field separately, then run the review or comparison.
Confirming a draft never submits it.

## Privacy

**Scope** explains data handling offline. Tap **Privacy policy** to open the
[public page](https://clearsign-dev.github.io/clearsign.dev/privacy/) in a browser.
This optional action passes a fixed HTTPS address with no input data. The
site host may receive normal web request information such as the IP address.
Reviewing a transaction never opens the page.

No review history is intentionally stored. Use Clear on each screen. Removing
the current review cannot guarantee memory erasure. A paste, keyboard or
external file provider can have its own sync and logging behavior. The system
picker may make a cache copy before the app can check its size. The import
helper checks the local size, reads strict UTF-8, then attempts to remove the
app-owned picker copy on success or failure. An interrupted process may leave
a copy behind. Do not supply secrets or confidential lists.

The Android release manifest removes network access, backup and unnecessary
permissions. CI inspects the final APK and checks the offline emulator. Debug
builds still need Metro. iOS has a separate platform permission model.

## Development build

The [display name plugin](plugins/withDisplayName.js) sets Taldoko on both
launchers and the web preview. Keep `expo.name` as `ClearSign` in
[app.json](app.json) so Expo generates the existing native projects, Xcode
scheme and executable. The app IDs remain `dev.clearsign.mobile` and the
URL scheme remains `clearsign`.

The [splash screen plugin](https://docs.expo.dev/versions/latest/sdk/splash-screen/)
uses the same artwork as the launcher. Android tests check the launcher label
and five generated splash sizes after clean and repeated prebuilds. The iOS
build checks the storyboard and all three logo files. Manual iOS checks
require `Taldoko` on the simulator and device products. Check the cold start on
physical devices before store submission.

Expo Go cannot load the custom Rust module. Build a native development client.

```sh
npm ci

# macOS with full Xcode
./scripts/build-rust.sh ios
npx expo run:ios

# Android SDK/NDK with cargo-ndk installed
./scripts/build-rust.sh android
npx expo run:android
```

Run `npm run typecheck` and `npx expo-doctor` before submitting a change. CI
builds the Rust libraries and both native applications from clean runners.

Android CI checks the [Foojay settings plugin](https://plugins.gradle.org/plugin/org.gradle.toolchains.foojay-resolver-convention/1.0.0)
before running Gradle. The [build script](scripts/android-build.sh) downloads the
JAR from Gradle, compares its SHA-256 and uses it only in React Native’s included
build. For an upgrade, review the version requested in React Native’s
`settings.gradle.kts`, the plugin marker and its runtime dependencies. Confirm
the new JAR digest against an independent verification record, then update
the script and [Gradle rule](scripts/foojay.init.gradle) together. Run
`bash scripts/test-android-build.sh` and repeat the APK and bundle builds.

`npm run audit` tests the audit checker and requires a clean production
dependency report. There are no advisory exceptions. Run `npm audit` as well
to include development dependencies. Expo fingerprinting uses a scoped
`minimatch` override. Recheck it when upgrading Expo.

Expo’s Xcode tooling uses `simple-plist` 1.3.1. Its dependency range
excludes the [patched plist versions](https://github.com/advisories/GHSA-rwwr-mcmf-whxp).
The override applies only to this parent. The registry audit flagged
`plist` 3.1.1. That version lacked the binary reader named in the advisory,
and `simple-plist` routes binary files to a different parser.
Use Node 24 as in CI. `npm run audit` also checks XML model files through
the CommonJS reader. Remove the override when the upstream range allows
a patched version and the compatibility check still passes.

## Repeat the native and device checks

From this directory, after installing dependencies, run

```sh
(cd ../signing-core && cargo build --release --locked -p clearsign-native)
node --test device-qa/check.mjs scripts/import-file.test.mjs scripts/review-payload.test.mjs
python3 -B scripts/test_android_privacy.py
```

The import test includes [draft and race checks](scripts/draft-cases.mjs)
with simulated native events. On a compact phone with VoiceOver or TalkBack,
load a public example, then cancel a replacement. Check that the notice is
spoken and visible above the right editor. In Payments, edit the other field
and confirm the notice remains and Compare files stays disabled. Repeat with
synthetic files one byte over each limit and check both notices independently.

The bridge checks load the host library on macOS or Linux. A manually dispatched
[mobile workflow](../.github/workflows/mobile.yml) adds emulator and simulator
checks. These runs do not test physical devices. Follow the
[hardware test sheet](device-qa/README.md) and [store checklist](store/README.md)
for the exact build being considered for distribution.

## Packaging rehearsal

The [mobile workflow](../.github/workflows/mobile.yml) checks the generated
APK. For every Android CPU family enabled by Expo, the package needs the Rust
engine as well as the React Native and Expo libraries. The build includes
`armeabi-v7a`, `arm64-v8a`, `x86` and `x86_64`. The 64-bit libraries must
also pass the APK and ELF [16 KiB checks](https://developer.android.com/guide/practices/page-sizes).

A manual run builds a [Play App Bundle](https://developer.android.com/build/build-for-release)
alongside the APK and compares the JavaScript and native library bytes in the
two packages. It launches the APK on an offline emulator at tablet and phone
sizes. The iOS job checks two consecutive launch frames and runs the public
[review and payment examples](device-qa/ios-simulator/release-ui/README.md)
through the installed app. A separate iPhoneOS build checks the executable's CPU, platform,
version and lack of a publisher identity. It records hashes for the executable
and JavaScript bundle.

These jobs use test packaging and no production credentials. Android uses
Expo's development keystore. The iPhone build cannot be installed as supplied.
The jobs never upload mobile binaries. Before store submission, repeat the
checks on the actual submission builds, test the Play-generated split APKs on
a 16 KiB runtime and exercise [physical devices](device-qa/README.md).
See the [store checklist](store/README.md).
