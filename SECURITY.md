# Reporting a vulnerability

[Report a vulnerability privately](https://github.com/clearsign-dev/taldoko/security/advisories/new).
Use this form for the apps, engine, builds and [website](https://github.com/clearsign-dev/clearsign.dev),
including the browser reviewer. If you are unsure which part is affected, send
one report here. Include the version or page, what happened and how it could
affect a user. Use public or synthetic examples. Omit keys, recovery phrases,
confidential records and personal information.

Keep security details out of public issues and pull requests. If the form
fails, open an issue asking for a private reporting channel. Leave out the
affected component and all details of the problem.

## What to expect

I read these myself. I will acknowledge within **three days**, and come back with
either a fix, a disagreement, or a date, within **fourteen**. If I go quiet past
that, chase me — it will mean the mail went astray, not that I lost interest.

There is **no bug bounty**. This is an unfunded project and I would rather say
that plainly than have you find out after the work. What I can offer is credit
in the advisory and in the commit that fixes it, worded however you prefer, or
no credit at all if you would rather not be named.

Coordinated disclosure, on a timeline we agree once I understand the issue. If we
can't agree, tell me the date you intend to publish and I will work to it.

## What is worth reporting

Anything that breaks one of the twelve invariants in
[docs/01-threat-model.md](docs/01-threat-model.md). The ones most worth
attacking:

- **Bytes that decode to a display that does not describe them.** The whole
  product is the claim that what you see is derived from what you are signing.
  Anything that makes the two disagree is the most serious class of bug here.
- **A transaction that is dangerous and comes back clean.** Particularly a
  delegatecall, an owner or threshold change, an implementation or fallback
  handler change, or an unlimited approval, reaching exit code 0.
- **A Safe transaction hash that differs from what the chain would compute.** It
  agreed with Safe's service and alloy on 10,851 of 10,851 sampled transactions
  across 27 chains; find one that disagrees.
- **A panic, hang or unbounded allocation from any input.** `clippy` denies
  indexing, `unwrap`, `expect`, `panic` and unchecked arithmetic in the decoder
  and key crates, so a crash means the denial has a hole in it.
- **Signing something that was never reviewed**, or with acknowledgements that do
  not match the findings. There is deliberately no API that signs a raw hash.
- **Anything escaping the seL4 compartments**, or reaching the signer from the
  untrusted Linux guest by a path other than the shared region.
- **A build that does not reproduce** in the canonical environment described in
  [docs/03-verification-status.md](docs/03-verification-status.md).

[docs/05-review-package.md](docs/05-review-package.md) is written for exactly
this purpose: the claims worth attacking, the trust boundaries, and what is
already known to be missing. Start there rather than here.

## What is already known, so you don't waste an afternoon

These are real, and reporting them tells me nothing new:

- **No hardware root of trust, no verified boot, no secure element.** Everything
  runs under emulation. Physical attacks, side channels and fault injection are
  entirely untested.
- **EIP-712 typed data is reviewed, not signed.** Permits, Permit2 and Safe
  transactions are interpreted; any other structure is shown field by field and
  marked BLIND. The window does not read typed data yet, and the signer refuses
  it. A typed-data request reported as understood that should have been BLIND
  is a bug worth reporting.
- **Anything outside the verified selector set comes back BLIND by design**,
  which is most DeFi activity: swaps, staking, bridging. That is not a gap in
  coverage, it is the design — but if you can make something come back
  *decoded* that should have come back BLIND, that very much is a bug.
- **On a Safe v1.1.x, `SIGNATURE_NOT_CHAIN_BOUND` fires on every transaction.**
  Correct, and it must still be acknowledged; it is now numbered after the
  transaction's own findings and says it is about the Safe. See
  [docs/09-against-real-transactions.md](docs/09-against-real-transactions.md).
- **Builds do not reproduce across compiler hosts.** Measured, documented, and
  not claimed.
- **The signing and seed commands are gated behind an environment variable**
  because a recovery phrase typed into an everyday computer is exposed. Bypassing
  that gate on your own machine is not a finding; it is the door being where the
  sign says it is.
- **The released binaries are not publisher-signed or notarised.**
- **The Linux desktop's glib dependency required a security backport.** v0.1.0
  and v0.1.1 use the affected upstream 0.18.5 source. The v0.1.2 source includes
  the exact upstream correction for RUSTSEC-2024-0429, with source-provenance
  checks and the upstream iterator tests. See
  [desktop/vendor/README.md](desktop/vendor/README.md). The version remains
  0.18.5, so version-only scanners may still flag it. This does not exclude
  reports of an incomplete fix or a newly demonstrated path. The signing core
  does not depend on glib; macOS and Windows do not compile this GTK dependency.

## Scope

This policy covers everything in this repository, including the Rust workspace,
desktop and mobile apps, experimental signing platform, builds and releases.

The website has [its own security policy](https://github.com/clearsign-dev/clearsign.dev/blob/main/SECURITY.md)
and uses the same private form. Report a misleading web comparison privately
even if you cannot tell whether the problem is in the page or the engine.
Use [website issues](https://github.com/clearsign-dev/clearsign.dev/issues) for
ordinary layout or documentation bugs that have no security impact.

A compromised transaction-producing computer or untrusted Linux guest is an
in-scope adversary. Malicious input, guest-to-signer boundary violations and
review/signature mismatches remain reportable. Control of the trusted host
running the desktop reviewer or QEMU is not a protection those deployments
provide; merely replacing their code or display after gaining that control is
outside the claimed boundary. A vulnerability that obtains such control through
Taldoko remains reportable.

## Please don't

Run anything against a Safe or an address you do not control. Every example in
this repository uses transactions that are already public and already executed.
There is nothing here that requires touching a live system, and nothing worth
finding that can only be found that way.

## One honest note

This has had one external review, in September 2026. Ten findings, all
reproduced and all closed — and nine of those fixes changed signing-critical
code that nobody outside the project has read since. If you are deciding where
to spend your time, that code is the least examined part of the system and the
most worth examining.
