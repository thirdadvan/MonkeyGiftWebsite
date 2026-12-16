# Private gift privacy — backend handoff (not deployed)

Website scope: sitemap contains only /, /privacy/, /terms/, /ai-policy/. No gift links or personal data were added. Existing homepage and fictional demo behavior are preserved. Website-only changes cannot enforce privacy on server-hosted gifts.

Please inspect the CURRENT server configuration and implement the following without replacing unrelated configuration. Do not copy older local backend snapshots over the server.

## Required protections
- Identify all gift entry routes, raw game routes, personal assets, alternate file extensions, origin/IP access and CDN paths. Apply protections to all representations, not just the wrapping page.
- Set `X-Robots-Tag: noindex, nofollow, nosnippet` on private responses, including errors and redirects where supported.
- Set `Cache-Control: private, no-store` on personal content and `Referrer-Policy: no-referrer` on gift pages. Ensure CDN/proxy rules do not override this; invalidate any previously cached private responses if applicable. These headers do not erase already-downloaded browser data.
- Disable directory listings; do not expose order databases, answers, source exports, backups or server config under the web root. Keep private content and URLs out of public sitemap, metadata, analytics events and third-party requests. Limit sensitive URL logging and log retention.
- Preserve deliberately shared random links/QR access if this is the established product behavior. The link is a bearer capability: anyone possessing it can open it. Do not silently add login/password requirements. Stronger recipient authentication requires a separate product decision and cannot be described as implemented here.
- Confirm random identifiers have sufficient entropy (at least 128 random bits), are not derived from email/order numbers, and expired/deleted gifts plus underlying assets stop being served. Confirm the existing 30-day lifecycle is actually enforced; do not merely add a promise in website copy.
- Noindex is not authentication; robots.txt is not a privacy boundary. Do not rely on Disallow to remove a URL from search because it can prevent crawlers seeing noindex.

## Acceptance using synthetic data only
1. Create a synthetic gift with no real personal information; test entry, raw game and assets directly and through any CDN/alternate origin.
2. Verify headers on GET and HEAD for valid requests and synthetic missing/expired routes. Expired/deleted gifts must return 404/410 or a non-personal denial, never the old content. Confirm directory traversal and direct file aliases cannot bypass access rules.
3. Verify QR opening, mobile playback, audio and intended sharing still work. Inspect any preload/service worker caches: do not retain personal games in persistent Cache Storage/localStorage/IndexedDB. If the current player depends on persistent caching, agree on an in-memory alternative before changing it.
4. Verify public homepage remains indexable and the public fictional demo still works. Do not add private response headers globally to the whole site.
5. Report route families covered, redacted header results, cache/expiry outcomes and any unresolved issues. Do not commit real gift links, questionnaires or emails as evidence.

## Search impact
Private noindex intentionally removes private pages from search eligibility; this protects customers rather than improves their rankings. Public sitemap/canonical/metadata helps discovery, duplicate URL consolidation and accurate product interpretation. It does not guarantee indexing, richer snippets, AI citation, rankings or revenue. No traffic uplift percentage is claimed. Production acceptance requires deployment and server evidence; current work is local only.

Official reference: https://developers.google.com/search/docs/crawling-indexing/control-what-you-share
