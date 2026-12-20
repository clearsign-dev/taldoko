# Offline smoke test on a physical phone

Run once on a dedicated Android phone and once on a dedicated iPhone. Use an
already provisioned native Taldoko build with bundled JavaScript and the Rust
module. Both app IDs are `dev.clearsign.mobile`. Expo Go, a browser, and a build
that needs Metro cannot establish an offline cold start.

Use only the public examples below. No personal device, wallet, account, keys,
funds, signing or submission. Leave the clipboard alone. Keep evidence local.

## Before opening Taldoko

1. Make a fresh copy of [evidence.md](evidence.md) per phone. From
   `mobile/device-qa/` in a POSIX shell, the following creates a private,
   ignored directory. Keep this shell open for the optional flow.

   ```sh
   mkdir -p runs &&
     run="$(mktemp -d "$PWD/runs/smoke.XXXXXX")" &&
     cp evidence.md "$run/record.md" &&
     printf '%s\n' "$run/record.md"
   ```

2. Case G requires both public ENS files. Before going offline, save
   [payments.json](../assets/fixtures/payments.json) and
   [safe-250.json](../assets/fixtures/safe-250.json) as separate JSON files
   in Android Downloads or Files → On My iPhone. Optional case E uses the same
   Safe record. If either file is missing, mark G **BLOCKED**. You can still
   run the built-in examples. See the [fixture notes](../../docs/17-payment-review.md)
   for the source of the data.
3. Close the app completely (Android app info → Force stop, iOS app switcher →
   swipe the app away). Enable airplane mode and verify Wi-Fi and cellular data
   are off. Disconnect Ethernet, tethering and any USB network path. Use portrait
   orientation. Record this state before launch and check it again at the end.
   The engine banner alone says nothing about network availability.

## Run the same cases on both phones

**A · Offline start.** Check the Taldoko label and [icon](../assets/icon.png)
on the home screen. Launch it. On **Review** require the Taldoko header,
`Rust engine loaded. Reviews stay on this device.` and `Review the signed fields`.
If it needs a server or says `Native engine unavailable in this preview build.`,
stop and record the build problem. Check **Scope** → `What this build can establish`
and the footer `Mobile evaluation build 0.1.8 · Review API v1`. Return to **Review**.
Expect an empty `Paste Safe transaction JSON` editor, **Chain ID** `1`, **Safe domain**
`Auto`, a disabled **Review transaction** and `The exact review appears here`.

On **Scope**, check that **Your data** and **Privacy policy** are readable
offline at the largest text size. Do the online link check only after you
complete all offline cases and clear both screens. On a clean test device,
tap the link and verify the browser opens exactly
`https://clearsign-dev.github.io/clearsign.dev/privacy/` without a query or fragment.
Confirm the page loads. If no browser can open it, check the address is shown
and record the missing online check. An offline browser error is different
from a failure to open the browser.

**B · Public Bybit example.** Tap **Example** (accessibility label
`Load attack example`). Check that the [bundled record](../assets/fixtures/bybit-safe-tx.json)
loads without a verdict. Tap **Review transaction**. On narrow screens the app
scrolls toward the start of the result. Check that the verdict is visible.
Read the **result** hash
under `SIGNING HASH` in full. The editor also contains the claimed hash.

| Check | Required result |
| --- | --- |
| Verdict | `CRITICAL` · `Do not approve this transaction` |
| SIGNING HASH | `Matches record` · `0xb3476d061aeb8fc1d605a873c483a2402d88a68a9cdd1a8b47655dd55ba004f8` |
| Domain | `Safe v1.1.x or v1.2.0` · `Domain is not chain-bound` |
| Network chain ID | `1 — NOT part of this signature` |
| Findings in order | `#1 SAFE_DELEGATECALL`, `#2 SIGNATURE_NOT_CHAIN_BOUND`, `#3 COMPARE_SAFE_TX_HASH` |
| Signed fields | `Safe nonce` → `71`, `Operation` → `DELEGATECALL`, `Calldata selector` → `0xa9059cbb` |

**C · Change the domain.** Tap **v1.3+**. Before tapping review again, require
`The exact review appears here` and verify the previous verdict, signing hash
and findings are gone. The input stays. Tap **Review transaction**. Expect
`REFUSED`, `Review refused` and a message starting with
`the hash in this file does not match the fields in it under the version given.`
There must be no result hash or old findings. Tap **Auto** and verify the empty
result returns and the refusal clears. Re-review and check B again. Tap **Example**
once more. Even replacing the record with the same JSON must clear the result.

**D · Edit the chain and clear the record.** Review B again, then delete the
**Chain ID** value. The result must clear immediately. Tap **Review transaction** and expect
`Chain ID must be a whole number from 0 through 18446744073709551615.`
Restore `1`, check the error clears, and review again. With B visible, select
all in the **Safe transaction JSON** editor and delete. Test this manual edit
separately from **Clear**.
Verify the placeholder, disabled review button and empty result from A. Scroll
through the result area to rule out stale content. Type just `{`, then review.
Require `REFUSED`, `Review refused`, a message beginning `not valid JSON` and no
hash. Tap **Clear**. Require an empty editor and result, a disabled review
button, **Chain ID** `1` and **Auto**. Tap **Example** and review to restore B.

**E · Optional local import.** With B displayed, tap **Import file** and choose
`safe-250.json` from local storage. Check the old result clears, keep `1` and
`Auto`, then review. Expect `BLIND`, `Taldoko cannot fully interpret this`,
`Matches record`, `Safe v1.3.0 or later`, `Chain-bound domain`,
`#1 SELECTOR_IS_NOT_BEHAVIOUR` and `#2 SAFE_MULTISEND_BATCH`. Compare the entire
`SIGNING HASH` with `0xa2fd32d2dc43d5d94e48be271926631f70b7065cd778c6a5fe91af47684b9beb`.

**F · Restart.** Close completely as above with a result displayed, then
relaunch while still offline. Confirm A's empty state and recheck connectivity
settings. Record any crash, truncation, hidden hash digits or stuck spinner.
Stop on any wrong hash, unexpected verdict or stale result and preserve only
redacted local evidence. An offline pass demonstrates operation without a
connection. It cannot establish whether the app attempted network access.

**G · Compare payments.** Open **Payments**, then **Try ENS example**. Require
one recipient difference on payment 1. The list address ends in 6. The test
proposal address ends in 7. Check both full addresses, all four transfers,
the BLIND warning, the acknowledgement and `Not supplied in record`. The
computed hash must be
`0x9e7bee87533b96f73e98d156bc8c4a0c9a9c7164358069de7d2ea664b400e694`.
Tap **Original batch**. Require zero differences, `Matches record`, the
entire public hash from E and the same BLIND warning. Edit either input.
Check that the result disappears at once.
Try an invalid list and require a stop without stale rows or a hash.
Tap **Clear** and verify both fields and the result are empty. Repeat in
portrait, landscape and with larger text. Confirm all digits remain visible
and selectable.

After **Clear**, import `payments.json` under **01 Payment list** and
`safe-250.json` under **02 Safe proposal**. Tap **Compare files**. The original
list matches the proposal. Expect `No payment differences`, four transfers,
the BLIND warning and the full ENS hash printed in E. Check the app's picker
cache for new copies left after either import. A leftover copy fails G.
If you cannot verify cleanup independently, mark G **BLOCKED**.

With the match displayed, tap **Import** for the proposal and cancel. Both
drafts must remain and the result must disappear. In the list, change the
last digit of the first recipient from 6 to 7. The proposal notice must
remain and **Compare files** must stay disabled. Tap **Use previous text**
on the proposal. **Compare files** must become available without a result.
Tap it. This time the difference runs in reverse. The list address ends in 7
and the proposal address ends in 6. Require the full public hash from E,
`Matches record` and the BLIND warning.

Repeat with the fields reversed. Cancel the list import. Check that both
drafts remain and the result clears. Add a space after the final `}` in the
proposal. The list notice must still block comparison. Tap **Use previous text**
on the list. The result must stay empty until you tap **Compare files**.
The same difference, warning and hash must return.

## Optional Maestro run

[Maestro's supported targets](https://docs.maestro.dev/get-started/supported-platform)
include physical Android and simulated iOS. Use the manual cases on a physical
iPhone. A simulator run belongs in a separate record and cannot pass a phone.

On an already configured Android lab setup, finish A, return to the **top** of
Review, and leave Taldoko in front with the keyboard closed. Use only the
intended lab device over USB without network forwarding. Set `QA_ANDROID_ID`
locally to its known device ID. Keep it out of the record. From the same shell
run the [local CLI](https://docs.maestro.dev/maestro-cli/maestro-cli-commands-and-options)
with [analytics and update checks disabled](https://docs.maestro.dev/maestro-cli/environment-variables).

```sh
MAESTRO_CLI_NO_ANALYTICS=true MAESTRO_DISABLE_UPDATE_CHECK=true \
  maestro --platform=android --device="${QA_ANDROID_ID:?set the lab phone ID}" test \
  --test-output-dir="${run:?create the evidence directory first}" \
  --debug-output="$run" --format=JUNIT --output="$run/report.xml" bybit.yaml
```

[The flow](bybit.yaml) checks the header, banner, B and C. It leaves the JSON loaded
and the result empty. Check the screenshots against B. Run D, F and G
manually, including both import cancellations in G. E remains optional.
Use `report.xml` and the named screenshots (`01-engine` through `11-reloaded`)
as references in `record.md`. Verify the hardware, offline state, text layout,
keyboard and file picker by hand. The flow leaves app launch, storage and
radio settings alone.
If a selector or scroll fails, record the failing step and repeat manually,
keeping the two outcomes separate. Logs and screenshots can contain device
IDs or notifications. Keep raw artifacts private and out of version control.

## Check the instructions without a device

From `mobile/device-qa/`, run `node --test check.mjs` with the existing mobile
dependencies available. It uses the locked `js-yaml` package to parse the flow
and checks the IDs, Scope version, public fixtures, controls, full hash and
clear/reset sequence. It does not run Maestro, render the app or contact a phone.
