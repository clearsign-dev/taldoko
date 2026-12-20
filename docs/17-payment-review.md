# Review a Safe payout

Use public examples only. Each version has the same four payments. Pick one place to start.

- In the [web example](https://clearsign-dev.github.io/clearsign.dev/#review), choose **Changed recipient**.
- In a [desktop or standalone build](../app/README.md), choose **Payment list**, then **Try ENS demo**.
- In a [mobile build](../mobile/README.md), choose **Payments**, then **Try ENS example**.

The first address ends in **6** on the list and **7** in a test copy of the proposal. The copy omits the original hash. Choose **Original batch** to restore the public proposal. All four rows now agree. **BLIND means stop in both cases.** Taldoko can read the payment details but cannot establish what the token contract will do.

[Run the payment benchmark](18-payment-benchmark.md) to check the compiled WebAssembly interface against the example and generated variations.

A treasury reviewer has two sources. Finance supplies an ordered list of intended transfers over a separate channel. The transaction preparer supplies a Safe Transaction Service record. Keep these sources independent. If someone controls both, they can make an incorrect payment agree on both sides.

## Run a public example

From the repository root, with the pinned Rust toolchain, run

```sh
cd signing-core
cargo run --release --locked -p clearsign-api --example payments -- \
  crates/clearsign-api/examples/payments.json \
  crates/clearsign-api/examples/safe-250.json
```

The record contains the transaction fields and claimed hash from [Safe's service](https://api.safe.global/tx-service/eth/api/v1/safes/0x91c32893216dE3eA0a55ABb9851f581d4503d39b/multisig-transactions/?nonce=250) for [ENS MetaGov nonce 250](https://discuss.ens.domains/t/metagov-transaction-transparency-term-7-index/22401/6). The sample list was reconstructed from the four transfers for testing. It supplies no independent authorization or endorsement. No wallet connection is needed.

Expect four rows, zero differences and a **BLIND** finding. The exit code is 2. The hash begins with `0xa2fd32d2`. To test the other direction, change the last digit of the first recipient in a copy of the list and run again. Editing the list leaves the proposal hash unchanged. Expect a recipient difference and exit code 3. The complete candidate findings remain in both reports. Exit 1 means the files could not be compared. Exit 0 is reserved for a comparison with no changes or blocking findings. No exit status authorizes a signature.

## File format and trust

Use the [sample list](../signing-core/crates/clearsign-api/examples/payments.json) as a template. Only these fields are allowed.

| Field | Expected value |
| --- | --- |
| chainId | Positive JSON integer, up to u64. Supply the intended network independently. |
| safe | Full Safe address, 0x followed by 40 hex digits |
| nonce | Unsigned decimal string without leading zeros |
| executor | The literal string `direct` for a single call, or the expected MultiSend address |
| payments | Ordered array of 1–32 objects containing token, recipient and amount |
| token, recipient | Nonzero 20-byte addresses as above. Case is normalized, input checksums are not validated. |
| amount | Positive raw integer string up to uint256. No ticker, decimals or separators. |

Lists are limited to 32 KiB and Safe JSON to 1 MiB. Preserve order and duplicates. The checker assumes the Safe v1.3.0+ chain-bound domain. Confirm the version independently. A missing chain ID in the record uses the list's chain. A conflicting chain ID or inconsistent claimed hash stops the comparison. When a claimed hash is absent, the result is only the hash calculated for the assumed domain.

The transaction must have zero native value, gas and refund fields. Supported paths are a direct CALL or a DELEGATECALL to a listed MultiSend deployment on that chain, containing only zero-value CALLs. Each transfer must have the exact ABI shape of ERC-20 transfer(address,uint256). The checker refuses mixed batches, nested calls, extra calldata, zero transfers and other unsupported operations. Additional or missing payments appear as differences by position.

## Application integration

Call `clearsign_api::payments::check_payments(list, record)` or the WebAssembly export `cs_payments`. For two transaction records use `compare_safe_json(reference, candidate, chain_id, version)` or `cs_compare`. Version 0 requires a matching hash in each file. Versions 1 and 3 select the legacy or modern domain explicitly. Compare only signed transaction fields and the domain. Service labels and signatures do not establish intent. Keep the original JSON bytes for parsing so duplicate keys cannot be silently removed.

Refusals have no difference list. A successful comparison can still contain a critical or blind finding. Show both reviews, keep every finding visible and discard old results whenever an input changes. Display the full hash for comparison on a separate trusted display. A matching service hash is only an internal consistency check.

Contract identity, token behaviour, on-chain state, actual delivery, signature validity and policy approval remain outside this comparison. The host can change inputs or outputs. This code has no independent human review. Use public examples during evaluation and keep existing signing controls in place.
