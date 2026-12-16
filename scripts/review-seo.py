#!/usr/bin/env python3
"""Read-only extended SEO review. No external requests or personal URLs."""
import json, re, subprocess
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
from seo import ROOT, ORIGIN, PAGES
class Audit(HTMLParser):
    def __init__(self):
        super().__init__(); self.tags=[]; self.text=[]; self.skip=0
    def handle_starttag(self,tag,attrs):
        self.tags.append((tag,dict(attrs)))
        if tag in ('script','style'): self.skip+=1
    def handle_endtag(self,tag):
        if tag in ('script','style'): self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:self.text.append(data)
for route,name in PAGES.items():
    source=(ROOT/name).read_text(); page=Audit();page.feed(source)
    canonical=[a['href'] for t,a in page.tags if t=='link' and a.get('rel')=='canonical']
    assert canonical==[ORIGIN+route], (name,'canonical')
    for key in ('description','viewport'):
        assert len([a for t,a in page.tags if t=='meta' and a.get('name')==key])==1,(name,key)
    for tag,attrs in page.tags:
        if tag not in ('img','script','link'):continue
        if tag=='link' and attrs.get('rel') not in ('stylesheet','icon'):continue
        value=attrs.get('src' if tag in ('img','script') else 'href','')
        if not value or urlsplit(value).scheme or value.startswith('//'):continue
        path=unquote(urlsplit(value).path)
        target=ROOT/path.lstrip('/') if path.startswith('/') else (ROOT/name).parent/path
        assert target.is_file(),(name,'missing asset',value)
    baseline=subprocess.check_output(['git','show','HEAD:'+name]).decode()
    assert source.split('</head>',1)[1]==baseline.split('</head>',1)[1],(name,'body changed')
    start=source.index('  <link rel="canonical"'); end=source.index('</head>',start)
    assert source[:start]+source[end:]==baseline,(name,'non-SEO change')
    print('PASS',name,': unique metadata, local assets, unchanged original content')
source=(ROOT/'index.html').read_text(); page=Audit();page.feed(source)
graph=json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',source,re.S)[1])
assert graph['@context']=='https://schema.org'
org,product=graph['@graph']; offer=product['offers']; visible=' '.join(page.text)
assert org['@type']=='Organization' and org['name']=='Monkey Gift'
assert product['@type']=='Product' and product['name'] in visible
assert offer['@type']=='Offer' and offer['priceCurrency']=='GBP'
prices={Decimal(x) for x in re.findall(r'£\s*(\d+(?:\.\d{1,2})?)',visible)}
assert prices=={Decimal(offer['price'])},'Visible prices and schema differ'
assert product['brand']['@id']==org['@id']
assert org['email'] in visible
assert (ROOT/urlsplit(product['image']).path.lstrip('/')).is_file()
assert 'review' not in product and 'aggregateRating' not in product
for key in ('type','title','description','url','image','image:alt'):
    values=[a['content'] for t,a in page.tags if t=='meta' and a.get('property')=='og:'+key]
    assert len(values)==1 and values[0],key
assert '48 hours' in visible and 'QR code' in visible
print('PASS homepage: product/offer fields, GBP price consistency, organization reference, image and OG fields')
print('LIMIT: targeted offline checks; not Schema.org or Google hosted validator certification, browser rendering or backend privacy testing.')
