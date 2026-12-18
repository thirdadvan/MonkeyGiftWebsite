"""Build the exact committed policy/photo release against reviewed live baseline."""
from pathlib import Path
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
ROOT=Path(__file__).resolve().parents[2]
BEFORE={
 'backend/ordering.py':'25393d46777209542b73bfffaf24ca51cc908d052e3691eb9870710e8a4d6117',
 'backend/app.py':'a27725103c023eb30cb7fd2e194a9e4c75f5f54889d57d5f8ec6945bb904901b',
 'backend/pancake/payments.py':'0f83c806405e45f58e2a2cc90e8a9b36a7b8313812b7550bce87999c6e3308da',
 'backend/pancake/checkout_ui.py':'168b9bf6f1a7359b4754effb495ff7a46bc72b8ac6036c7bf38716bd5c25a155',
 'backend/pancake/reference_photo.py':None,
 'site/index.html':'ec883c1cabc83911fac79074f605b8d8de42bbdd78abfb194efb9706e4a1bca2',
 'site/terms/index.html':'c4ce04891850888bce2e805a229abee8f22238f465cc9edc72c23f89aedeca75',
 'site/privacy/index.html':'fbac3daf761eca720b348a44687b664bb763dce3fb3b93a31fefd95349ae8de3',
 'site/ai-policy/index.html':'828af22d6aa0352b6204aa257b8e0525c57f0ed5b7aa35f8de11314ed6bc0d14'}
def sha(data):return hashlib.sha256(data).hexdigest()
def main():
 baseline=Path(sys.argv[1]);out=Path(sys.argv[2])
 commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
 def source(path):return subprocess.check_output(['git','show',commit+':'+path],cwd=ROOT)
 contents={}
 with tempfile.TemporaryDirectory() as tmp:
  for name,patch in [('ordering.py','backend/photo-ordering.patch'),('app.py','backend/photo-app.patch')]:
   data=(baseline/name).read_bytes();assert sha(data)==BEFORE['backend/'+name]
   p=Path(tmp)/name;p.write_bytes(data)
   subprocess.run(['patch','--batch','-p1','-d',tmp],input=source(patch),check=True)
   contents['backend/'+name]=p.read_bytes()
 for name in BEFORE:
  if name not in contents:contents[name]=source(name if name.startswith('backend/') else name[5:])
 preserve=json.loads(source('backend/deploy/checkout12-baseline.json'))['preserve_backend'];preserve.pop('app.py')
 manifest=dict(commit=commit,files={name:dict(before=BEFORE[name],after=sha(data)) for name,data in contents.items()},preserve_backend=preserve)
 contents['manifest.json']=(json.dumps(manifest,indent=2)+'\n').encode()
 with tarfile.open(out,'w:gz') as tar:
  for name,data in contents.items():
   info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o644;tar.addfile(info,io.BytesIO(data))
 print('Built',out,'from',commit)
if __name__=='__main__':main()
