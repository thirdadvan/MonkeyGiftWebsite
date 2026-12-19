"""Exact-commit display-only My Gifts deployment, with baseline checks and rollback.
Build: python3 backend/my_gifts/deploy.py --build BASELINE_DIR OUTPUT.tar.gz
Install: sudo python3 deploy.py OUTPUT.tar.gz
"""
from pathlib import Path
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import urllib.error

BEFORE={
 'forms/accounts.py':'78c7161e8c44299bb1c01f1a1b24956e24edf798cb5a2bfd957ab6e22d2ee2e2',
 'forms/ready_gifts.py':'c72a30a076b46cf81338a6c2b563b9f62f3319a7e43675e53bb55a401a623383',
 'forms/brand.css':'11f344ef44d0823f985808236913439eabf5dd8d9ceeed7f44b691a6adbb86f0',
 'forms/gifts.js':'8939b063b6752fa4aadfeb58b0fef86423427c5b2fcafcca8da86e1ca2cac8eb',
 'ready/sync_gifts.py':'70f0d7a4cc42ff9d6008bcbdf43e839e33b391876b053fbdf78735b537c8ca0d'}
def digest(data):return hashlib.sha256(data).hexdigest()
def build(baseline,output):
 root=Path(__file__).resolve().parents[2];commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
 def source(n):return subprocess.check_output(['git','show',commit+':backend/my_gifts/'+n],cwd=root)
 baseline=Path(baseline);contents={}
 for key,expected in BEFORE.items():assert digest((baseline/key.split('/',1)[1]).read_bytes())==expected,key+' baseline changed'
 with tempfile.TemporaryDirectory() as folder:
  target=Path(folder)/'accounts.py';target.write_bytes((baseline/'accounts.py').read_bytes())
  subprocess.run(['patch','--batch','-p1','-d',folder],input=source('accounts.patch'),check=True)
  contents['forms/accounts.py']=target.read_bytes()
 for n in ['ready_gifts.py','gifts.js']:contents['forms/'+n]=source(n)
 contents['forms/brand.css']=(baseline/'brand.css').read_bytes()+b'\n'+source('status.css')
 contents['ready/sync_gifts.py']=source('sync_gifts.py')
 manifest=dict(commit=commit,files={n:dict(before=BEFORE[n],after=digest(v)) for n,v in contents.items()})
 contents['manifest.json']=(json.dumps(manifest,indent=2)+'\n').encode()
 with tarfile.open(output,'w:gz') as tar:
  for n,v in contents.items():
   member=tarfile.TarInfo(n);member.size=len(v);member.mode=0o644;tar.addfile(member,io.BytesIO(v))
 print('Built display-only bundle',output,'from',commit)
def run(*cmd):subprocess.run(cmd,check=True)
def wait_for_account(timeout=30):
 """systemctl start can return before Gunicorn binds its socket."""
 deadline=time.monotonic()+timeout
 last=None
 while time.monotonic()<deadline:
  try:
   with urllib.request.urlopen('http://127.0.0.1:9463/account/sign-in?lang=en',timeout=2) as response:
    if response.status==200:return
    raise RuntimeError('Unexpected account HTTP status: '+str(response.status))
  except urllib.error.HTTPError as error:
   if error.code not in (502,503,504):
    raise RuntimeError('Account application health check returned HTTP '+str(error.code)) from error
   last=error
  except (urllib.error.URLError,OSError) as error:
   last=error
  time.sleep(.5)
 raise RuntimeError('Account service did not become ready within '+str(timeout)+' seconds; deployment will roll back') from last

def install(archive):
 assert os.geteuid()==0,'Run with sudo'
 roots={'forms':Path('/opt/monkeygift-forms'),'ready':Path('/opt/monkeygift-ready')}
 catalog=Path('/var/lib/monkeygift-ready/library.sqlite3')
 def destination(name):
  group,relative=name.split('/',1);return roots[group]/relative
 with tempfile.TemporaryDirectory() as folder:
  stage=Path(folder)
  with tarfile.open(archive) as tar:
   members=tar.getmembers();names=[m.name for m in members]
   assert set(names)==set(BEFORE)|{'manifest.json'} and len(names)==len(set(names)),'Unexpected bundle'
   for m in members:
    assert m.isfile(),'Only regular files allowed'
    target=stage/m.name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(tar.extractfile(m).read())
  manifest=json.loads((stage/'manifest.json').read_bytes());commit=manifest['commit']
  assert len(commit)==40 and all(c in '0123456789abcdef' for c in commit)
  assert set(manifest['files'])==set(BEFORE)
  for name,expected in BEFORE.items():
   info=manifest['files'][name]
   assert info['before']==expected and digest(destination(name).read_bytes())==expected,name+' changed since review'
   assert digest((stage/name).read_bytes())==info['after'],name+' bundle mismatch'
   if name.endswith('.py'):compile((stage/name).read_bytes(),name,'exec')
  backup=Path('/var/backups/monkeygift')/('my-gifts-'+time.strftime('%Y%m%d%H%M%S',time.gmtime()))
  backup.mkdir(parents=True,mode=0o700);shutil.copyfile(stage/'manifest.json',backup/'manifest.json')
  for name in BEFORE:
   target=backup/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(destination(name),target)
  timer='monkeygift-ready.timer';forms='monkeygift-forms.service';sync='monkeygift-ready.service'
  timer_active=subprocess.run(['systemctl','is-active','--quiet',timer]).returncode==0
  catalog_stat=None
  run('systemctl','stop',timer,sync)
  if catalog.exists():
   catalog_stat=catalog.stat();shutil.copy2(catalog,backup/'catalogue.sqlite3')
  run('systemctl','stop',forms)
  try:
   for name in BEFORE:destination(name).write_bytes((stage/name).read_bytes())
   run('systemctl','start',sync)
   with sqlite3.connect(catalog.as_uri()+'?mode=ro',uri=True) as db:
    assert db.execute('PRAGMA quick_check').fetchone()[0]=='ok','Invalid catalogue'
    assert db.execute("SELECT 1 FROM sqlite_master WHERE name='gift_states'").fetchone(),'Missing display metadata'
    count=db.execute('SELECT count(*) FROM gifts').fetchone()[0]
   run('systemctl','start',forms)
   wait_for_account()
   if timer_active:run('systemctl','start',timer)
  except BaseException:
   subprocess.run(['systemctl','stop',timer,sync,forms])
   for name in BEFORE:shutil.copy2(backup/name,destination(name))
   if catalog_stat:
    shutil.copy2(backup/'catalogue.sqlite3',catalog);os.chown(catalog,catalog_stat.st_uid,catalog_stat.st_gid)
   else:catalog.unlink(missing_ok=True)
   run('systemctl','start',forms)
   if timer_active:run('systemctl','start',timer)
   raise
  (roots['forms']/'my-gifts-release.json').write_text(json.dumps(dict(commit=commit,kind='display-only'))+'\n')
  print('Installed My Gifts display update:',commit)
  print('Ready catalogue entries:',count)
  print('Backup:',backup)
  print('No payment, production authorization or mail credential changed; no order submitted or email sent.')
if __name__=='__main__':
 if sys.argv[1]=='--build':build(sys.argv[2],sys.argv[3])
 else:install(sys.argv[1])
