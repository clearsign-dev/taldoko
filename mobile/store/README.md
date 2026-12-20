# Taldoko mobile store checklist

**Offline developer preview · 18 December 2026.** Taldoko is the public name. The owner still needs to confirm publishing rights, legal identity, IDs, privacy policy and declarations, signing and physical tests.
Recheck the official rules and verify the [listing](listing.md) and [review notes](review-notes.md) against the submission build.

## Confirm the publisher first

- [ ] Confirm provider, eligible territories, licences, public contact details, [EU trader status](https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-european-union-digital-services-act-trader-requirements/) and rights to the name, examples and artwork.
- [ ] For a company, [look up or request a free D-U-N-S number](https://developer.apple.com/help/account/membership/D-U-N-S/) early. Match legal name, address and phone across Dun & Bradstreet, registration documents and payments profile.
- [ ] [Apple](https://developer.apple.com/programs/enroll/) requires age of majority, verified identity, two-factor authentication and normally USD 99/year (regional pricing). Individuals and sole proprietors show their legal name as seller.
  A company needs legal entity status, D-U-N-S, an authorized representative, domain email and a working public website.
- [ ] Check [Play availability](https://support.google.com/googleplay/android-developer/answer/9306917?hl=en) and [enrollment](https://support.google.com/googleplay/android-developer/answer/6112435?hl=en) (18+, USD 25 once). [Verify](https://support.google.com/googleplay/android-developer/answer/10841920?hl=en) identity, payments profile, email and phone. Prepare government ID and business records as requested.
  Companies need D-U-N-S and [website verification via Search Console](https://support.google.com/googleplay/android-developer/answer/13205715).
- [ ] Check availability and ownership of both provisional IDs. [app.json](../app.json) keeps `dev.clearsign.mobile` for both platforms, version 0.1.8, scheme `clearsign` and iPad support.
  Apple's [bundle ID](https://developer.apple.com/help/app-store-connect/reference/app-information/app-information/) locks after first upload. The [Play package](https://support.google.com/googleplay/android-developer/answer/9859152?hl=en) is permanent. Confirm [registration](https://developer.android.com/developer-verification/guides/google-play-console) under the owner.

## Classify the actual service

The [phone reviewer](../src/app/index.tsx) checks supported Safe record JSON locally. The [native comparison interface](../modules/clearsign-core/src/ClearSignCoreModule.ts) takes two original JSON texts. Test the dedicated screen with an expected list (≤32 KiB) and proposal (≤1 MiB) per the [format](../../docs/17-payment-review.md). Keep comparison copy conditional until verified.
Taldoko has no accounts or wallet, holds no keys, reads no balances and cannot sign or transfer funds. It offers no trading, mining, rewards or investment advice. A match cannot authorize a payment.

- [ ] Assess [Apple §§3.1.5, 3.2.1(viii), 5.1.1(ix)](https://developer.apple.com/app-store/review/guidelines/). Wallet storage requires an organization. Exchanges face regional licensing. Check whether sensitive data or regulated services call for a legal entity, or money management for a financial institution.
- [ ] Play requires an [organization](https://support.google.com/googleplay/android-developer/answer/13634885?hl=en) for [financial services](https://support.google.com/googleplay/android-developer/answer/9876821?hl=en), including crypto wallets and exchanges. Reassess [blockchain rules](https://support.google.com/googleplay/android-developer/answer/13607354?hl=en) by territory if custody, exchange, token sales or earnings enter scope.
- [ ] Complete [Financial features](https://support.google.com/googleplay/android-developer/answer/13849271?hl=en) even for closed/open testing. Evaluate “Other” for financial support functions. Choose no financial features only if none applies. Document the read-only scope and resolve classification before attesting.

## Verify data handling before answering either store

- [ ] Test Paste (user tap, possible [iOS prompt](https://developer.apple.com/documentation/uikit/uipastecontrol) and [clipboard sync](https://support.apple.com/en-us/102430)) and Import file ([system picker](https://developer.android.com/training/data-storage/shared/documents-files/), possible cloud download). Review has no upload or backend transmission.
- [ ] Check denied paste, cancellation, oversized files and read failures. The [document picker](https://docs.expo.dev/versions/latest/sdk/document-picker/) can copy a file into the app cache before Taldoko checks the size limit (32 KiB for a payment list, 1 MiB for a Safe record).
  The [import helper](../src/core/importFile.ts) tries to delete each recognized picker copy after success or failure. An interruption or failed deletion can leave a copy behind.
  Verify cleanup and backup behavior on each build. Mark cleanup **BLOCKED** if you lack independent evidence.
- [ ] Test **Scope → Privacy policy** on each submission build. Check the [current public page](https://clearsign-dev.github.io/clearsign.dev/privacy/) and the offline explanation. List the same [public, non-geofenced, read-only HTML policy](https://support.google.com/googleplay/android-developer/answer/10144311?hl=en) in both stores. Name app, owner and contact. Cover inputs, uses, providers, safeguards, sharing, retention and deletion. Supply support URL and email.
- [ ] Audit release SDKs, traffic, inter-app sharing, logs and crash reports. Local processing alone is excluded from collection. Confirm before answering “Data Not Collected” on [Apple](https://developer.apple.com/app-store/app-privacy-details/) or no collection/sharing on [Play Data safety](https://support.google.com/googleplay/android-developer/answer/10787469?hl=en).
  Complete both forms even with zero collection (Play exempts internal-only testing). Reassess files, user content, financial info, identifiers and diagnostics if transmitted.
- [ ] Check for ads, tracking and [AD_ID](https://support.google.com/googleplay/android-developer/answer/6048248?hl=en). [ATT](https://developer.apple.com/app-store/user-privacy-and-data-use/) permission precedes tracking or IDFA access. Review Xcode's privacy report, [required API reasons](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api) and [SDK manifests and binary signatures](https://developer.apple.com/support/third-party-SDK-requirements/) including Hermes if present.

## Produce and inspect distribution builds

[CI](../../.github/workflows/mobile.yml) regenerates projects with Expo. Persist settings across prebuild, including `ios.buildNumber` and `android.versionCode` (both unset). Increment per upload. Record revision, tools, artifact hashes and certificates.

- [ ] Check the Taldoko name and [icon](../assets/icon.png) on both home screens. Open the app and compare its header with the listing and screenshots. The [display name plugin](../plugins/withDisplayName.js) keeps the internal project name `ClearSign` for builds.
- [ ] **iOS** · Use [Xcode 26+ and iOS/iPadOS SDK 26+](https://developer.apple.com/support/upcoming-requirements/). [April 2027](https://developer.apple.com/app-store/submitting/) raises the SDK floor to 27. Respect the [native module's iOS 16.4 minimum](../modules/clearsign-core/ios/ClearSignCore.podspec) and any higher dependency floor.
- [ ] The unsigned simulator build cannot ship. Match team, explicit App ID and App Store Connect record. Archive Release for generic iOS hardware with the arm64 Rust framework.
  Verify distribution signing, provisioning and entitlements. Validate in Organizer, resolve [export questions](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/) for hashing and linked crypto, then [upload](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds/) for [TestFlight](https://developer.apple.com/testflight/).
- [ ] **Android** · [assembleRelease](../scripts/android-build.sh) produces an APK. Configure [Play App Signing](https://developer.android.com/studio/publish/app-signing) with a protected upload key. Run `./gradlew :app:bundleRelease` in the generated Android project. Check the AAB upload certificate and delivered APK signing certificate separately.
- [ ] Verify package, version and [Android 16 target (API ≥36)](https://support.google.com/googleplay/android-developer/answer/11926878?hl=en) for new phone apps and updates since 31 August 2026. Run `bundletool dump manifest --bundle=app-release.aab --module=base`. Neither React Native's default of 36 nor CI's API 35 emulator proves the release target.
- [ ] Inspect merged permissions and exported components. Expo FileSystem declares `INTERNET`, plus `READ_EXTERNAL_STORAGE` and `WRITE_EXTERNAL_STORAGE` capped at API 32. [Block unused permissions](https://docs.expo.dev/guides/permissions/) and retest the picker without broad file or photo access.

### Android 16 KB gate

[Play requires 16 KB support](https://developer.android.com/guide/practices/page-sizes) on 64-bit devices for targets ≥35 and will block incompatible updates from 1 February 2027. Prefer AGP ≥8.5.1 and NDK r28+ with compatible prebuilts. Check the [Rust build](../scripts/build-rust.sh) independently.

- [ ] For uncompressed libraries, require `PAGE_ALIGNMENT_16K` in `bundletool dump config --bundle=app-release.aab`. Run `zipalign -v -c -P 16 4 split.apk` on each generated/delivered APK.
- [ ] Extract every arm64-v8a and x86_64 shared object, including `libclearsign_native.so`, React Native and Hermes. For each, `llvm-objdump -p library.so` must show every LOAD alignment ≥ `2**14`.
- [ ] On a 16 KB image or device, confirm `adb shell getconf PAGE_SIZE` returns `16384`. Install the delivered splits, launch and run both reviews without compatibility mode. Repeat on 4 KB.

## Test before public submission

- [ ] Keep previews in test distribution. Demonstrate useful native review with user inputs, clear failures and no placeholders before public submission (Apple §§2.1–2.3, 4.2 and [Play functionality](https://support.google.com/googleplay/android-developer/answer/9898783?hl=en)).
- [ ] For new personal Play accounts, [verify a non-rooted Android 10+ device](https://support.google.com/googleplay/android-developer/answer/14316361?hl=en) via Play Console mobile. Personal accounts created after 13 November 2023 need [closed testing](https://support.google.com/googleplay/android-developer/answer/14151465?hl=en) with ≥12 testers continuously opted in for the preceding 14 days. Document feedback and fixes, then apply for production access.
- [ ] Run the [physical checklist](../device-qa/README.md) on iPhone, Android and supported iPad. Include the [comparison cases](review-notes.md), edit/reset, offline cold start and large text. Keep redacted evidence per build. Simulator and emulator runs cannot pass this step.
- [ ] Confirm territories, price, rights, categories, age ratings and current screenshots for [iPhone and iPad](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/). Prepare [Play assets](https://support.google.com/googleplay/android-developer/answer/9866151?hl=en) including a 512×512 icon, 1024×500 graphic and phone screenshots.
- [ ] Complete [Play App content](https://support.google.com/googleplay/android-developer/answer/9859455?hl=en) including access, ads, audience, rating and applicable declarations. Supply reviewer contacts, confirm unrestricted access and select the tested builds for [App Review](https://developer.apple.com/help/app-store-connect/manage-submissions-to-app-review/submit-an-app/) and Play production review. Release only with owner approval.
