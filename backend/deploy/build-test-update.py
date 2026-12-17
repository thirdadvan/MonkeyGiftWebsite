"""Build an exact-commit Test bundle from reviewed live ordering.py/style.css snapshots.
Usage: python3 backend/deploy/build-test-update.py BASELINE_DIRECTORY OUTPUT.tar.gz
No credentials or database are needed or included.
"""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parents[2]
def digest(data): return hashlib.sha256(data).hexdigest()
def main():
    baseline=Path(sys.argv[1]).resolve()
    output=Path(sys.argv[2]).resolve()
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    def source(path): return subprocess.check_output(['git','show',commit+':'+path],cwd=ROOT)
    spec=json.loads(source('backend/deploy/checkout12-baseline.json'))
    contents={}
    with tempfile.TemporaryDirectory() as directory:
        ordering=Path(directory)/'ordering.py'
        original=(baseline/'ordering.py').read_bytes()
        assert digest(original)==spec['backend/ordering.py']
        ordering.write_bytes(original)
        subprocess.run(['patch','--batch','-p1','-d',directory],input=source('backend/checkout-ui.patch'),check=True)
        contents['backend/ordering.py']=ordering.read_bytes()
    style=(baseline/'style.css').read_bytes()
    assert digest(style)==spec['backend/style.css']
    contents['backend/style.css']=style+b'\n/* Checkout12: shared responsive review and checkout */\n'+source('backend/ui/checkout.css')
    for path in ('pancake/payments.py','pancake/checkout_ui.py'):
        contents['backend/'+path]=source('backend/'+path)
    for path in ('index.html','style.css','faq-language.js','terms/index.html','privacy/index.html'):
        contents['site/'+path]=source(path)
    manifest={'commit':commit,'files':{name:{'before':spec[name],'after':digest(data)} for name,data in contents.items()},'preserve_backend':spec['preserve_backend']}
    contents['manifest.json']=(json.dumps(manifest,indent=2)+'\n').encode()
    with tarfile.open(output,'w:gz') as tar:
        for name,data in contents.items():
            member=tarfile.TarInfo(name);member.size=len(data);member.mode=0o644
            tar.addfile(member,io.BytesIO(data))
    print('Built',output,'from',commit)
if __name__=='__main__':main()
