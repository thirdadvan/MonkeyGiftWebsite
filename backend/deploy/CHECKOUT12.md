# GBP12 Test checkout update

This replaces the existing Test checkout, not the initial installation. New sessions request GBP12 with `priceSnapshot.taxIncluded=true`; existing GBP8 orders keep their original price snapshot. Provider product configuration alone does not determine the session override.

The reviewed patch changes ordering.py only; partner account-language and ready-gift modules remain untouched. CSS is appended to the existing questionnaire stylesheet because CSP disallows inline styles. Deploy only the allowed static files onto a copy of the current website release. Credentials and service environment remain unchanged.

After pushing the commit, build from matching read-only server ordering.py/style.css snapshots:

```
python3 backend/deploy/build-test-update.py BASELINE_DIRECTORY OUTPUT.tar.gz
```

Copy the bundle and `update-test-checkout.py` to the server. Run the installer with sudo and the absolute bundle path. It verifies hashes, requires Test configuration, stops the forms service for an SQLite backup and code swap, checks service health, then switches the static release. On failure it restores code and the previous website link. The additive database migration is backward compatible; no automated rollback overwrites payment data. The backup may contain personal data and remains root-only on the server.

After installation, create a NEW questionnaire order, select UK personal billing details in Pancake, verify final total GBP12, complete a Test-card payment, then verify signed callback amounts and exactly one outbox record. A synthetic webhook or successful checkout creation alone does not verify actual UK tax calculation. No live gift generation or email sender is activated.
