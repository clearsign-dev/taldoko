# Taldoko store review template

Owner checklist — rehearse on the submission build, enter a monitored review contact and remove internal instructions. Use the access statement for Play App access and the walkthrough for Apple App Review or requested Play details.

## Access and purpose

All review functions work without login, payment, wallet, external hardware or a live service. Both built-in examples work offline.

Scope explains data handling offline. Tap Privacy policy to open the [public page](https://clearsign-dev.github.io/clearsign.dev/privacy/) in a browser. That optional page requires internet access. The link includes no review inputs.

The bundled Rust engine checks supported Safe transaction records locally. Taldoko holds no keys, reads no balances and cannot sign, send, exchange or store assets. It computes a hash from record fields. It cannot authenticate the source, verify signatures or predict contract execution.

## Reproduce a warning and a refusal

1. Open Taldoko. On Review, look for “Rust engine loaded. Reviews stay on this device.” Leave Chain ID at 1 and Safe domain on Auto.
2. Tap Example, then Review transaction. Scroll if needed to read the verdict. Expect CRITICAL, “Do not approve this transaction” and DELEGATECALL.
3. Under SIGNING HASH, “Matches record” means the computed hash agrees with the supplied value. The warning still applies.
4. Select v1.3+ with the same example. The previous result clears. Tap Review transaction again. Expect REFUSED because the selected domain changes the hash. Restore Auto to repeat. Scope explains the limits.

Paste reads the clipboard on request and may trigger a prompt. Import file copies the selected JSON or text file into app cache. A provider may download remote files. Neither action uploads a record to a service.

## Comparison walkthrough · conditional

Owner only — include this section only after verifying the dedicated screen and control labels on the submission build. Supply the two plain texts below without Markdown fences.

Open Payments and tap **Try ENS example**. The first address ends in 6 on the list and 7 in a test copy of the proposal. The reviewer computes a hash for the copy. Tap **Original batch** to restore the public proposal. All four rows agree and the original hash returns. The BLIND warning remains. Tap **Clear** before entering these two synthetic JSON texts in separate fields. No files, keys or funds are needed.

**Expected payment list**

```json
{"chainId":1,"safe":"0x1111111111111111111111111111111111111111","nonce":"0","executor":"direct","payments":[{"token":"0x2222222222222222222222222222222222222222","recipient":"0x3333333333333333333333333333333333333333","amount":"1"}]}
```

**Proposed Safe record**

```json
{"safe":"0x1111111111111111111111111111111111111111","to":"0x2222222222222222222222222222222222222222","value":"0","data":"0xa9059cbb00000000000000000000000033333333333333333333333333333333333333330000000000000000000000000000000000000000000000000000000000000001","operation":0,"safeTxGas":0,"baseGas":0,"gasPrice":"0","gasToken":"0x0000000000000000000000000000000000000000","refundReceiver":"0x0000000000000000000000000000000000000000","nonce":0}
```

1. Tap **Compare files**. Expect one transfer, zero differences and a BLIND finding. The record has no claimed hash. Agreement cannot establish contract behavior.
2. In the list only, change `"amount":"1"` to `"amount":"2"`. Compare again. Expect one amount difference, 2 expected and 1 proposed. The proposal hash stays the same. No payment is sent.
