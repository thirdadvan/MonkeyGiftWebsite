# My Gifts state and ready-card integration

Display-only update. Recheck live hashes before packaging. Not installed until the guarded server command is run.

The production catalogue previously admitted only coupon checkout rows with state=paid and a receipt. Native Pancake Test orders retain checkout state=waiting and receipt=NULL even when the separately verified production job is delivered. This update reads both provenance paths without modifying either order ledger.

## Display rules

- A ready catalogue entry has priority over payment or queued labels.
- Test provenance is separate small text; it never implies funds were received.
- Queued means the outbox was durably accepted. It does not mean production has finished.
- No manual refresh button; active pending cards refresh automatically and retain a stable per-order identity.
- Play/QR/scene assets stay owner-scoped. Published readiness still requires matching production authorization, QA, artifact hashes, delivery proof, registered routes, no cancellation/revocation/bounce and a valid hosted access period.
- Do not infer “in production”, “refunded”, or “cancelled” from a browser return or elapsed time. These need authoritative producer/payment records before being displayed.

## Files and baseline hashes

- `/opt/monkeygift-forms/accounts.py`: `78c7161e8c44299bb1c01f1a1b24956e24edf798cb5a2bfd957ab6e22d2ee2e2`; apply accounts.patch.
- `/opt/monkeygift-forms/ready_gifts.py`: `c72a30a076b46cf81338a6c2b563b9f62f3319a7e43675e53bb55a401a623383`; replace with ready_gifts.py.
- `/opt/monkeygift-forms/gifts.js`: `8939b063b6752fa4aadfeb58b0fef86423427c5b2fcafcca8da86e1ca2cac8eb`; replace with gifts.js.
- `/opt/monkeygift-ready/sync_gifts.py`: `70f0d7a4cc42ff9d6008bcbdf43e839e33b391876b053fbdf78735b537c8ca0d`; replace with sync_gifts.py.
- Append status.css to the latest brand.css after verifying its reviewed hash. Do not overwrite account-language or Sandbox admission modules.

## Verification

`python3 -m unittest discover -s tests -p 'test_my_gifts.py' -v`

Tests use synthetic data. They cover delivered Test readiness without rewriting checkout state, mismatched ownership, missing QA, mismatched proof, bounce, pause, cancellation, revocation, expiration and wrong event mode. Final server verification still requires running the guarded catalogue sync and checking an authenticated account; no production job or email should be submitted by this display-only change.

The UI now uses structured presentation codes from website records, not translated status text. Missing catalogues do not turn confirmed payment into an unpaid order. Expired/unavailable catalogue records retain only a token/status/expiry marker, not gift content, so they do not regress to queued.

Build with `python3 backend/my_gifts/deploy.py --build REVIEWED_BASELINE OUTPUT.tar.gz`. The installer only replaces the five hash-checked display/catalogue files, regenerates the read-only catalogue, checks account health and restores code/catalogue on failure. No credentials or live order data are included.
