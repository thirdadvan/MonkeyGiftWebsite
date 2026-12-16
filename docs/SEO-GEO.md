# SEO / GEO implementation — 2026-12-16

## Implemented
Public route allowlist generates sitemap and robots without dependencies. Canonical metadata covers homepage and three policy pages. Homepage has Open Graph, social preview and Organization/Product/GBP Offer JSON-LD using the existing £8 price. No ratings, customer claims or invented business address added. Existing English/Chinese UI, navigation, alt text, responsive viewport and purchase flow preserved. Legal page descriptions added. No new marketing pages.

Run before every static deployment:

```
python3 scripts/seo.py --write
python3 scripts/seo.py
```

`python3 scripts/check-site.py` regenerates only deterministic sitemap/robots, validates source and checks six allowlisted public endpoints, recording failures in docs/seo-monitor-latest.txt. It never enumerates private gift URLs. No AI API, dependencies or marketing publishing. Price schema currently mirrors visible £8; source check must be extended if price becomes dynamic.

## One-time configuration
1. Deploy this static checkout through the existing hosting process, including robots.txt and sitemap.xml. No deployment credentials or workflow were present here; production has not been changed.
2. Sign in to https://search.google.com/search-console and add Domain property monkeygift.net. Copy Google's actual TXT verification record into existing DNS, verify, submit https://www.monkeygift.net/sitemap.xml. No fabricated verification token is included.
3. Sign in to https://www.bing.com/webmasters/ and import the verified Search Console property (or use its DNS verification); submit the same sitemap. No periodic dashboard review required.
4. On the existing AWS private-gift, account, questionnaire, checkout and API routes, return `X-Robots-Tag: noindex, nofollow, nosnippet` on success AND error responses, and `Cache-Control: private, no-store` for personal data. Protect content through existing authorization or deliberately shared unguessable links; noindex is not access control. Do not put personal data in public HTML, URLs, logs or sitemap. Test with a synthetic gift only. Backend source is outside this checkout, so this is NOT implemented or verified. robots deliberately allows crawling so noindex can be seen.

## Automation / zero-cost boundary
Source validation is implemented, but this static repository has no existing build/deploy CI to attach to. No GitHub Actions schedule enabled: repository visibility, included minutes and billing cap are unverified, so zero extra cost cannot be guaranteed. On an already-always-on free execution host, invoke `python3 scripts/check-site.py` using existing scheduler at `0 2 * * 1,4` (Monday/Thursday; host timezone applies), with cwd this repository. This is ready-to-run, NOT installed or active. Offline checks need no network; live checks use six requests per run. No report review or approvals needed for deterministic generated assets. Research/content changes are recorded only, never automatically published. No recurring AI research enabled because unattended Codex entitlement/free quota was not established.

## Research: observations vs hypotheses
Free public search on 2026-12-16 found these relevant pages:
- https://getplaysake.com/escape/ — markets escape rooms made from memories.
- https://couchescape.com/custom-escape-room/gift/ — describes anniversary/birthday digital delivery.
- https://puzzlepost.com/pages/personalised-escape-room-in-an-envelope — physical envelope alternative with final message.
These show terminology and competing formats, NOT keyword volumes or demand proof.

Candidate queries: “personalised escape room gift”, “custom memory puzzle game”, “digital birthday escape room gift”, “escape room gift with personal message”. Intent: understand format, compare with printable/physical gifts, check price, delivery lead time, recipient access and expiration. Potential AI questions: “Can I turn a shared memory into an escape room?”, “How is a personalised game delivered?”, “How much does it cost and how long does it last?” Birthday is supported by the existing example; anniversary is a research hypothesis, not a promised product feature. Existing questionnaire, delivery instructions, price and 30-day FAQ already answer most of these. Social metadata now clarifies digital format and lead time without keyword stuffing. Existing testimonials were not independently verified and are excluded from schema.

## Evidence and limitations
Google: https://developers.google.com/search/docs/fundamentals/seo-starter-guide and https://developers.google.com/search/docs/fundamentals/ai-optimization-guide — technical accessibility, helpful visible content and accurate metadata are supported; there is no special GEO schema requirement or citation guarantee.
Bing: https://www.bing.com/webmasters/help/webmaster-guidelines-30fba23a and https://blogs.bing.com/webmaster/2025/7/Keeping-Content-Discoverable-with-Sitemaps-in-AI-Powered-Search/ — accessible pages and accurate sitemaps aid discovery.
No llms.txt, bulk pages, automated backlinks, paid rank tracking or synthetic AI citation tests: benefit unverified or violates cost/maintenance constraints. Structured data does not guarantee rich results. Hash-based Shared Memory is not a separate indexable page; no duplicate page created. Client-side Chinese translation is not separate server-rendered locale output; hreflang omitted. No measured mobile/browser/Core Web Vitals result claimed; no media recompression without visual verification. Actual production private routes, HTTP headers, authentication and platform account ownership remain unverified.

## Local review after GitHub synchronization
Compared against HEAD `7396b5a` (HEAD and origin/main divergence: 0 / 0). For all four modified tracked HTML files, removing only the newly added SEO metadata block reconstructs HEAD byte-for-byte. Everything after `</head>` also matches HEAD byte-for-byte. This confirms existing English/Chinese policy text, contact details, payment wording, questionnaire links, scripts, styles and product UI were preserved. Source SEO validation and git diff whitespace checks passed. This is source-level validation; browser rendering and server deployment are not claimed. Existing policy-drafts/ and policy-reference/ untracked files are outside this SEO change and must not be included in an SEO commit. No commit, push or deployment performed. Retain the synchronization stash until user acceptance.
