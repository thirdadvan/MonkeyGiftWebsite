"""Incremental account-card layout update. No catalogue or order-data changes."""
from pathlib import Path
import hashlib,io,json,os,shutil,subprocess,sys,tarfile,tempfile,time
import urllib.request,urllib.error
BEFORE={'accounts.py':'e3de9b92350df93c5b991c8d4b2182806b984a57b923d3e6d6e9fafae0dd38ad','brand.css':'e900f38a1cd4f3ed99a401ecaacbb112d44a4cdf204f55b4710101bfd48b368a'}
def sha(data):return hashlib.sha256(data).hexdigest()
def run(*args):subprocess.run(args,check=True)
def build(baseline,output):
 root=Path(__file__).resolve().parents[2];commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
 def source(name):return subprocess.check_output(['git','show',commit+':backend/my_gifts/'+name],cwd=root)
 base=Path(baseline)
 for n,v in BEFORE.items():assert sha((base/n).read_bytes())==v,n+' baseline changed'
 with tempfile.TemporaryDirectory() as folder:
  target=Path(folder)/'accounts.py';target.write_bytes((base/'accounts.py').read_bytes())
  subprocess.run(['patch','--batch','-p1','-d',folder],input=source('layout-accounts.patch'),check=True)
  accounts=target.read_bytes()
 css=(base/'brand.css').read_bytes();marker=b'body.account .gift-ticket .gift-status{';assert css.count(marker)==1
 contents={'accounts.py':accounts,'brand.css':css[:css.index(marker)]+source('status.css')}
 contents['manifest.json']=json.dumps(dict(commit=commit,files={n:dict(before=BEFORE[n],after=sha(v)) for n,v in contents.items()}),indent=2).encode()
 with tarfile.open(output,'w:gz') as tar:
  for n,v in contents.items():
   item=tarfile.TarInfo(n);item.size=len(v);item.mode=0o644;tar.addfile(item,io.BytesIO(v))
 print('Built layout bundle:',commit,output)
def healthy():
 end=time.monotonic()+30;last=None
 while time.monotonic()<end:
  try:
   with urllib.request.urlopen('http://127.0.0.1:9463/account/sign-in?lang=en',timeout=2) as response:
    if response.status==200:return
  except urllib.error.HTTPError as error:
   if error.code not in (502,503,504):raise
   last=error
  except (OSError,urllib.error.URLError) as error:last=error
  time.sleep(.5)
 raise RuntimeError('Account service was not ready within 30 seconds') from last

def install(archive):
 assert os.geteuid()==0,'Run with sudo'
 root=Path('/opt/monkeygift-forms');service='monkeygift-forms.service'
 with tempfile.TemporaryDirectory() as folder:
  stage=Path(folder)
  with tarfile.open(archive) as tar:
   members=tar.getmembers();names=[m.name for m in members]
   assert set(names)==set(BEFORE)|{'manifest.json'} and len(names)==len(set(names))
   for m in members:
    assert m.isfile();(stage/m.name).write_bytes(tar.extractfile(m).read())
  manifest=json.loads((stage/'manifest.json').read_bytes());commit=manifest['commit']
  assert len(commit)==40 and all(c in '0123456789abcdef' for c in commit)
  assert set(manifest['files'])==set(BEFORE)
  for n,v in BEFORE.items():
   info=manifest['files'][n]
   assert info['before']==v and sha((root/n).read_bytes())==v,n+' changed since review'
   assert sha((stage/n).read_bytes())==info['after'],n+' bundle mismatch'
  compile((stage/'accounts.py').read_bytes(),'accounts.py','exec')
  backup=Path('/var/backups/monkeygift')/('my-gifts-layout-'+time.strftime('%Y%m%d%H%M%S',time.gmtime()))
  backup.mkdir(parents=True,mode=0o700)
  for n in BEFORE:shutil.copy2(root/n,backup/n)
  shutil.copyfile(stage/'manifest.json',backup/'manifest.json')
  release=root/'my-gifts-release.json'
  if release.exists():shutil.copy2(release,backup/'previous-release.json')
  run('systemctl','stop',service)
  try:
   for n,v in BEFORE.items():assert sha((root/n).read_bytes())==v,n+' changed before installation'
   for n in BEFORE:(root/n).write_bytes((stage/n).read_bytes())
   run('systemctl','start',service);healthy()
  except BaseException:
   subprocess.run(['systemctl','stop',service])
   for n in BEFORE:shutil.copy2(backup/n,root/n)
   run('systemctl','start',service);healthy();raise
  release.write_text(json.dumps(dict(commit=commit,kind='display-only',change='card-layout'))+'\n')
  print('Installed equal-height cards and default monkey cover:',commit)
  print('Backup:',backup)
  print('Order states, catalogue, production and delivery settings unchanged.')
if __name__=='__main__':
 if sys.argv[1]=='--build':build(sys.argv[2],sys.argv[3])
 else:install(sys.argv[1])
