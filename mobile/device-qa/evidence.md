# Taldoko offline run

Use one copy per device and build. Use PASS, FAIL, BLOCKED or NOT RUN.
Leave unobserved checks as NOT RUN. Keep only redacted local references here.
Exclude serials, device IDs, account names, private records and keys.

- UTC date and time, tester alias —
- Android or iOS, physical model, OS version, orientation —
- Build version and number, source revision or artifact checksum —
- Scope footer observed —
- Before launch (airplane mode, Wi-Fi, cellular, other network paths) —
- After restart (same settings) —
- Method per case, Maestro version and local report path if used —

| Case | Status | Observed text, differences and local evidence |
| --- | --- | --- |
| A · Taldoko label, icon, header, offline start, engine, empty form, Scope | NOT RUN | |
| B · CRITICAL, hash match, domain, findings and signed fields | NOT RUN | |
| C · Domain change clears, wrong domain refused, Auto recovers, Example clears | NOT RUN | |
| D · Chain validation, delete JSON, malformed input and recovery | NOT RUN | |
| E · Optional local import and BLIND result | NOT RUN | |
| F · Offline restart, empty form and network recheck | NOT RUN | |
| G · Compare, match, BLIND, edit, refusal, clear, orientation and local imports | NOT RUN | |

- Full Bybit hash read from the result and comparison —
- Full computed hash for the edited ENS proposal and absence of a hash claim —
- Full public ENS hash, agreement with the original batch and unchanged hash after editing only the list —
- Automation outcome and first failing step, if run —
- Failure steps, expected vs observed, redacted screenshot names or notes —
- Scope data explanation readable offline at large text — NOT RUN
- After offline cases and clearing both screens, Privacy policy opened the expected public address without a query or fragment — NOT RUN
- Overall outcome and any untested checks —

Require A–D, F and G on this physical device. Record E separately.
An automated pass alone leaves the manual checks open.
