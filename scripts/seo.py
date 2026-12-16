#!/usr/bin/env python3
"""Dependency-free, deterministic SEO generation and regression checks."""
import argparse, json, re
from pathlib import Path
from html.parser import HTMLParser
ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'https://www.monkeygift.net'
PAGES = {'/': 'index.html', '/privacy/': 'privacy/index.html', '/terms/': 'terms/index.html', '/ai-policy/': 'ai-policy/index.html'}
class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.images=[]; self.links=[]; self.ids=set()
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='img': self.images.append(a)
        if tag=='a': self.links.append(a.get('href',''))
        if 'id' in a: self.ids.add(a['id'])
def generated():
    sitemap='<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+''.join(f'  <url><loc>{ORIGIN}{p}</loc></url>\n' for p in PAGES)+'</urlset>\n'
    # Do not block crawling of private pages here: their service must return noindex.
    robots=f'User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n'
    return {'sitemap.xml':sitemap, 'robots.txt':robots}
def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--write',action='store_true'); args=parser.parse_args()
    errors=[]
    for name,content in generated().items():
        path=ROOT/name
        if args.write: path.write_text(content)
        if not path.exists() or path.read_text()!=content: errors.append(f'{name}: run python3 scripts/seo.py --write')
    for url,file in PAGES.items():
        source=(ROOT/file).read_text(); page=Page(); page.feed(source)
        for pattern in [r'<title>[^<]+</title>',r'<meta name="description" content="[^"]+"',re.escape(f'<link rel="canonical" href="{ORIGIN}{url}">'),r'name="viewport"']:
            if not re.search(pattern,source): errors.append(f'{file}: missing {pattern}')
        if any('alt' not in image for image in page.images): errors.append(f'{file}: image missing alt')
        for data in re.findall(r'<script type="application/ld\+json">(.*?)</script>',source,re.S): json.loads(data)
        for link in page.links:
            if link.startswith('#') and len(link)>1 and link[1:] not in page.ids: errors.append(f'{file}: broken anchor {link}')
    if errors: raise SystemExit('\n'.join(errors))
    print(f'SEO checks passed: {len(PAGES)} public pages; sitemap allowlist excludes all personal URLs.')
if __name__=='__main__': main()
