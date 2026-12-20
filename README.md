# Taldoko

Taldoko helps teams check a payout from a shared Safe wallet before anyone signs.
It compares the payment list from finance with the proposed transaction, row by row.
One changed digit in a recipient’s address can redirect a payment without changing the total.

[Try the public example](https://clearsign-dev.github.io/clearsign.dev/#review) ·
[Review a Safe payout](docs/17-payment-review.md) ·
[Run the Rust examples](#run-the-rust-examples) ·
[Documentation and repository map](docs/README.md)

> **Developer preview.** Use public examples only. The web, desktop and mobile
> reviewers need no keys and cannot sign. Do not use the experimental signing
> tools with real keys or funds.

## Try the reviewer

1. Open the [web reviewer](https://clearsign-dev.github.io/clearsign.dev/#review).
   Choose **Payment list** and **Changed recipient**.
2. Look at payment 1. The expected address ends in **6** and the proposed address
   ends in **7**. Compare the full addresses. The amount is unchanged.
3. Choose **Original batch**. All four payments agree. **BLIND** remains because
   the reviewer cannot verify how the token contract will behave.

The web, desktop and mobile examples start with the same public ENS MetaGov
proposal. We rebuilt the list from it, then changed one recipient in a copy
of the proposal. The copy omits the original hash. No money moved.

## What to compare

| Input | Where it should come from |
| --- | --- |
| **Payment list** | Get the approved payments in order from finance. Verify the list through a channel independent of the proposal preparer. |
| **Safe proposal** | Get the transaction record from the preparer. Taldoko checks the token address, recipient and amount in raw units for each transfer. |

If one person or system can change both files, a wrong payment can appear to
match. The website’s **Two Safe records** option shows what changed between
proposals. It cannot tell you what finance approved.

### Read the result

- **Difference** — Hold the payout and reconcile the affected rows with finance.
- **Refusal** — The comparison could not run. Keep the proposal intact. Never trim a batch to make it pass.
- **Matching fields** — Resolve every warning. A match cannot establish recipient identity, guarantee delivery or authorize a signature.

The reviewer computes the transaction hash, a fingerprint of the data to sign.
A compromised computer can change what you see. Compare the full hash with
one shown on a separate trusted display. Keep your existing approval checks.
Taldoko cannot control what a wallet signs.

### Supported payouts

The [payment check](docs/17-payment-review.md) assumes Safe v1.3.0 or later.
It covers 1–32 positive ERC-20 transfers, either a single direct transfer or a
supported MultiSend batch. Native value, gas and refund fields must be zero.

## Run the Rust examples

Taldoko was previously called ClearSign. The `clearsign` command, CLI archives,
Rust packages and earlier releases keep their original names for compatibility.

Start at the repository root with the [pinned Rust toolchain](signing-core/rust-toolchain.toml).
Compare the [sample list](signing-core/crates/clearsign-api/examples/payments.json)
with the [original proposal](signing-core/crates/clearsign-api/examples/safe-250.json).

```sh
cd signing-core
cargo run --release --locked -p clearsign-api --example payments -- \
  crates/clearsign-api/examples/payments.json \
  crates/clearsign-api/examples/safe-250.json
```

Expect four payments, zero differences and exit code **2** for **BLIND**.
The [payment guide](docs/17-payment-review.md) explains the file format and exit codes.

For a [single transaction review](docs/06-using-it-before-you-sign.md), stay in
`signing-core` and run the command-line reviewer on the historical Bybit example.

```sh
cargo build --release --locked -p clearsign-cli
./target/release/clearsign safe-json \
  crates/clearsign-cli/tests/fixtures/bybit-safe-tx.json --chain-id 1
```

Expect `SAFE_DELEGATECALL`, a **CRITICAL** finding, and exit code **3**.
The proposal would run another contract’s code in the Safe’s context.
The CLI also reviews [supported EVM transactions and EIP-712 typed data](docs/10-what-is-supported.md).
A zero exit code can still include warnings.

## Status

- **Availability.** Build the [standalone reviewer](app/README.md), [desktop app](desktop/README.md)
  or [mobile client](mobile/README.md) from source for payment comparison.
  The unsigned v0.1.7 [downloads](https://github.com/clearsign-dev/taldoko/releases/tag/v0.1.7)
  predate both comparisons. Publisher signing remains disabled.
  See the [changelog](CHANGELOG.md) and [release signing notes](docs/15-release-signing.md).
- **Privacy.** The Rust engine processes files locally without network access.
  The optional desktop **Fetch by hash** action sends the selected network and
  transaction hash to Safe’s service. Payment comparison requires no fetch.
- **Evaluation.** In a [historical sample](docs/18-payment-benchmark.md),
  1,773 of 10,851 Safe records fit payment comparison, including 215 batches.
  The test used reconstructed lists. It cannot establish whether a team would
  catch a mistake or save time. The [installer evaluation plan](docs/14-pilot-evaluation.md)
  describes a separate future test.
- **Independent review.** The [comparison APIs await independent human review](docs/19-independent-review.md).
  The experimental signer and seL4 platform have been tested in emulation only.
  See [verification status](docs/03-verification-status.md) and [release readiness](docs/13-release-readiness.md).

## Development and reports

Start with [supported formats](docs/10-what-is-supported.md), the
[embedding guide](docs/16-embedding.md), [benchmarks](docs/11-benchmarks.md),
[review package](docs/05-review-package.md) or [build and test instructions](CONTRIBUTING.md).

[Request a public exercise](https://github.com/clearsign-dev/taldoko/issues/new?template=pilot-interest.yml)
if you want a reply on GitHub. Choose a type of example only. Your username
and issue will be public. You can also [try the example](https://clearsign-dev.github.io/clearsign.dev/#review)
without an issue, a wallet or a download.

[Report ordinary bugs](https://github.com/clearsign-dev/taldoko/issues/new/choose)
with a public example. [Report vulnerabilities privately](https://github.com/clearsign-dev/taldoko/security/advisories/new)
following [SECURITY.md](SECURITY.md). Omit secrets and confidential records.

## Licence

[MIT](LICENSE-MIT) OR [Apache-2.0](LICENSE-APACHE).
