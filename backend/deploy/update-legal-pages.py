"""Publish an exact-commit static legal-page bundle, preserving all backend files."""
from pathlib import Path
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

FILES={'terms/index.html': 'ca620516cffc1f75ee8c511eb488fc71e5c6374190eba1a61178de6464d8aef8', 'privacy/index.html': '7da9bd4be59055f9bb8712a61304898a8389c80c4e92a571be33b4a76c192e07', 'ai-policy/index.html': 'd4d6201f879cffa7fb4ddf2a4ef4e4ea9e4cea18aa2c9434ffe5823d00244bc3', 'legal.css': '1ba5c02ea8de6a4fe8410bb3dea498ac8ab0f1d0f43eb9e08e5fd55a0059cc69'}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def build(output):
 root=Path(__file__).resolve().parents[2]
 commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
 contents={name:subprocess.check_output(['git','show',commit+':'+name],cwd=root) for name in FILES}
 contents['manifest.json']=json.dumps(dict(commit=commit,files={n:dict(before=FILES[n],after=sha(v)) for n,v in contents.items()}),indent=2).encode()
 with tarfile.open(output,'w:gz') as tar:
  for n,v in contents.items():
   item=tarfile.TarInfo(n);item.size=len(v);item.mode=0o644;tar.addfile(item,io.BytesIO(v))
 print('Built',output,'from',commit)
def install(archive):
 assert os.geteuid()==0,'Run with sudo'
 current=Path('/srv/monkeygift/current');previous=current.resolve(strict=True)
 with tempfile.TemporaryDirectory() as folder:
  stage=Path(folder)
  with tarfile.open(archive) as tar:
   members=tar.getmembers();names=[m.name for m in members]
   assert set(names)==set(FILES)|{'manifest.json'} and len(names)==len(set(names)),'Unexpected bundle'
   for m in members:
    assert m.isfile(),'Only regular files allowed'
    dest=stage/m.name;dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_bytes(tar.extractfile(m).read())
  manifest=json.loads((stage/'manifest.json').read_bytes());commit=manifest['commit']
  assert len(commit)==40 and all(c in '0123456789abcdef' for c in commit)
  assert set(manifest['files'])==set(FILES)
  for n,expected in FILES.items():
   info=manifest['files'][n]
   assert info['before']==expected and sha((previous/n).read_bytes())==expected,n+' changed since review'
   assert sha((stage/n).read_bytes())==info['after'],n+' bundle hash mismatch'
  release=Path('/srv/monkeygift/releases')/('legal-'+commit[:7]);assert not release.exists(),'Already installed or staged'
  backup=Path('/var/backups/monkeygift')/('legal-'+time.strftime('%Y%m%d%H%M%S',time.gmtime()))
  backup.mkdir(mode=0o700,parents=True)
  (backup/'previous-release.txt').write_text(str(previous)+'\n')
  shutil.copyfile(stage/'manifest.json',backup/'manifest.json')
  shutil.copytree(previous,release,symlinks=True)
  for n in FILES:
   dest=release/n
   if dest.is_symlink():dest.unlink()
   shutil.copyfile(stage/n,dest);dest.chmod(0o644)
  old=json.loads((previous/'release.json').read_bytes())
  (release/'release.json').write_text(json.dumps(dict(old,commit=commit))+'\n')
  subprocess.run(['nginx','-t'],check=True)
  temp=current.with_name('current-legal-next');assert not temp.exists() and not temp.is_symlink()
  temp.symlink_to(release);os.replace(temp,current)
  try:subprocess.run(['systemctl','reload','nginx'],check=True)
  except BaseException:
   temp.symlink_to(previous);os.replace(temp,current)
   subprocess.run(['systemctl','reload','nginx'],check=True);raise
  print('Published legal pages:',commit)
  print('Backup:',backup)
  print('Previous release:',previous)
  print('Backend, payments, orders and production configuration unchanged.')
if __name__=='__main__':
 if sys.argv[1]=='--build':build(sys.argv[2])
 else:install(sys.argv[1])
