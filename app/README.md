# Taldoko standalone and desktop reviewers

**Preview. Use public examples only.**

Taldoko calculates the Safe transaction hash so you can compare it with your
wallet display. **Payment list** checks who gets paid, which token they receive
and the raw amount of each transfer. Neither reviewer signs transactions.

Run from the repository root with the pinned Rust toolchain, the
`wasm32-unknown-unknown` target, Python 3, Node and Chrome available.

```sh
app/build.sh
```

Open `app/dist/taldoko.html` directly from disk. The build also generates
`desktop/src/index.html` for the [desktop app](../desktop/README.md). Rebuild
the native app to include the updated viewer and payment command.

## Try the payment comparison

1. Choose **Payment list** and **Try ENS demo**. Both inputs are bundled.
   The [public Safe proposal](../signing-core/crates/clearsign-api/examples/safe-250.json)
   is ENS MetaGov nonce 250. The [list](../signing-core/crates/clearsign-api/examples/payments.json)
   was rebuilt from that proposal. Its first recipient ends in `6`.
2. In the test copy, that address ends in `7`. Compare the full addresses.
   Expect **1 difference** at **Payment 1 · recipient** and four payments.
   The copy omits the original hash. The reviewer computes
   `0x9e7bee87533b96f73e98d156bc8c4a0c9a9c7164358069de7d2ea664b400e694`.
3. Choose **Original batch**. Expect **No differences**. The computed hash
   matches the one in the public record,
   `0xa2fd32d2dc43d5d94e48be271926631f70b7065cd778c6a5fe91af47684b9beb`.
   Both cases start with **BLIND · Do not sign** in the comparison and repeat it
   immediately below the timestamp in **Copy record**. The finding
   `1:SELECTOR_IS_NOT_BEHAVIOUR` remains even after a wallet hash match.
   The comparison cannot establish intent or contract behaviour.

Clear any existing inputs to enable the demo.

## Compare two local files

Choose a file for each field, or paste the JSON. The standalone page also accepts
file drops. For exact file bytes use the file controls and leave the text unedited.
Each file must be valid UTF-8. Original line endings and duplicate keys reach Rust
unchanged. Editing a field replaces its source with the current text.

A failed file import clears the review and leaves your draft in place. Retry
the import, edit that field or choose **Use previous draft**. Resolve each
affected field before reviewing again. The same rule applies to **Paste or drop**.

- **Expected payments** accepts a [payment list](../docs/17-payment-review.md)
  up to 32 KiB from a separate trusted source. Keep 1–32 rows in order, including
  repeats, with raw integer amounts. Verify the exact chain ID independently.
- **Safe proposal** accepts a Safe service record up to 1 MiB. Confirm the Safe
  uses the v1.3.0+ domain. The list supplies the chain ID. A conflicting chain or
  inconsistent hash refuses comparison. Without a claimed hash, the displayed
  digest is computed only.
- Select **Compare payments** or press Ctrl/Command + Enter. Inspect every change
  from list to proposal, including absent rows. Expand **All proposed payments
  in order** for the token, recipient and amount. Compare the full candidate hash
  on a trusted display. **Copy record** includes differences and warnings.
  A refusal has no comparison result. Review unsupported calls separately
  in the single-record view.

Payment mode uses embedded `cs_payments` in the standalone page and the local
`check_payments` Rust command on desktop. Both preserve the unsigned 64-bit
chain ID. Both keep the pair offline and out of review history. Edits and
replacements invalidate results. **Clear** or leaving the tab discards both
inputs and pending reads. Copies go to the system clipboard.

The window still opens on the single-record Bybit example. **Paste or drop**
works locally. **Fetch by hash** sends the selected network and requested hash
to `api.safe.global`. The reviewer checks the returned record against that hash
and leaves the paste draft alone.

This window keeps up to 25 successful single reviews in memory. Opening the
window shows the Bybit example without adding a history row. If you run the
example, the history entry and copied report identify it as an example.
Older entries with an invalid chain ID or domain are skipped. **Forget history**
clears the list and removes history saved by earlier builds in this browser
or WebView. If removal fails, the notice stays visible. Use **Clear** to
remove the active input and result. Neither action clears the system clipboard.

Use the arrow keys, Home or End to move between review tabs. Press Enter
or Space to select one. Moving focus alone preserves the payment drafts.
Ctrl+Enter or Command+Enter reviews the active tab.

## Local regression checks

```sh
app/build.sh
node signing-core/scripts/check-review-hosts.mjs app/dist/taldoko.html
cargo test --locked --manifest-path desktop/src-tauri/Cargo.toml
```

Set `CHROME_PATH` if Chrome is outside the usual locations. With Node available,
the build tests the bridge and drives the generated pages offline in headless
Chrome. It uses real Wasm and a delayed desktop test bridge. The Rust tests
exercise the native command directly. These checks do not exercise an installed
WebView or constitute independent human review.

## What the page is careful about

- The hash is set in monospace, grouped four characters at a time, with
  alternating colour, because the actual job is comparing it against a hardware
  wallet screen by eye. The Safe record hash and **Wallet display hash** are
  checked separately against the computed hash. **Copy record** includes the
  manual check status (unentered, incomplete, match or mismatch) and omits the
  pasted wallet text. A match leaves all warnings in force. If a row differs
  or the verdict is BLIND or CRITICAL, the match still says **Do not sign**.
  A mismatched or incomplete wallet hash also puts a stop at the top of the
  payment comparison and in the copy.
- Severity is shown in shape and colour as well as words, so a CRITICAL cannot
  be skimmed past.
- The acknowledgement tokens are printed exactly as a signing device will want
  them.
- It says on its face that it runs locally and holds no keys, because a tool
  asking you to trust it should say what it does with your data where you can
  see it.

## Distribution

The [desktop packaging notes](../desktop/README.md#distribution) distinguish
the unsigned installers from the canonical command-line and device builds.
The published reproducibility checks cover only the artifacts named in the
[release record](../docs/15-release-signing.md).
