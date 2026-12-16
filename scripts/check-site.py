#!/usr/bin/env python3
"""Optional public-only network audit. Never discovers or logs gift URLs."""
import subprocess, sys
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree
ROOT=Path(__file__).resolve().parents[1]
subprocess.run([sys.executable,str(ROOT/'scripts/seo.py'),'--write'],check=True)
errors=[]
for path in ['/', '/privacy/', '/terms/', '/ai-policy/', '/robots.txt', '/sitemap.xml']:
    try:
        with urlopen(Request('https://www.monkeygift.net'+path,headers={'User-Agent':'MonkeyGift-Public-SEO-Check/1.0'}),timeout=15) as response:
            body=response.read(1000000).decode()
            if response.status!=200: raise ValueError(f'HTTP {response.status}')
            if path=='/sitemap.xml':
                tree=ElementTree.fromstring(body)
                actual={e.text for e in tree.findall('{*}url/{*}loc')}
                expected={'https://www.monkeygift.net'+p for p in ['/', '/privacy/', '/terms/', '/ai-policy/']}
                if actual!=expected: raise ValueError('sitemap differs from public allowlist')
            elif path.endswith('/') and 'rel="canonical"' not in body: raise ValueError('missing canonical')
    except Exception as error: errors.append(f'{path}: {error}')
report=ROOT/'docs/seo-monitor-latest.txt'
report.write_text('Public SEO audit\n'+ ('\n'.join(errors) if errors else 'All public endpoints passed.')+'\n')
print(report.read_text())
sys.exit(bool(errors))
