"""sudo python3 install-questionnaire-test.py. Only Test payments are enabled."""
from pathlib import Path
import hashlib, json, os, pwd, grp, shutil, sqlite3, subprocess, tarfile, tempfile
from datetime import datetime
assert os.geteuid()==0,'Run with sudo'
root=Path('/opt/monkeygift-forms');home=Path('/home/monkeygift_studio01')
archive=home/'monkeygift-payment-test/questionnaire-test-update.tar.gz'
stamp=datetime.now().strftime('%Y%m%d%H%M%S')
backup=Path('/var/backups/monkeygift')/('questionnaire-pancake-'+stamp);backup.mkdir(parents=True,mode=0o700)
uid=pwd.getpwnam('monkeygift-forms').pw_uid;gid=grp.getgrnam('monkeygift-forms').gr_gid
snippet=Path('/etc/nginx/snippets/monkeygift-forms.conf');old_nginx=snippet.read_text()
drop=Path('/etc/systemd/system/monkeygift-forms.service.d/30-pancake-test.conf')
assert not drop.exists(),'Already installed; inspect before repeating'
assert 'proxy_pass http://127.0.0.1:9474;' in old_nginx,'Unexpected Test callback route'
with tempfile.TemporaryDirectory() as tmp:
 stage=Path(tmp)
 with tarfile.open(archive) as t:
  for m in t.getmembers():
   assert m.isfile() and '..' not in Path(m.name).parts and not Path(m.name).is_absolute(),'Unsafe archive'
   d=stage/m.name;d.parent.mkdir(parents=True,exist_ok=True)
   with t.extractfile(m) as src,d.open('wb') as dst:shutil.copyfileobj(src,dst)
 manifest=json.loads((stage/'manifest.json').read_text())
 for name,hashes in manifest.items():
  assert hashlib.sha256((root/name).read_bytes()).hexdigest()==hashes['before'],f'{name} changed since review; stopped'
  assert hashlib.sha256((stage/name).read_bytes()).hexdigest()==hashes['after'],f'{name} payload mismatch'
  compile((stage/name).read_text(),name,'exec')
 for p in (stage/'pancake').glob('*.py'):compile(p.read_text(),str(p),'exec')
 # Back up persistent state using SQLite's online backup API, not a raw WAL copy.
 dbpath=Path('/var/lib/monkeygift-forms/forms.sqlite3')
 with sqlite3.connect('file:'+str(dbpath)+'?mode=ro',uri=True) as src,sqlite3.connect(backup/'forms.sqlite3') as dst:src.backup(dst)
 for name in manifest:shutil.copy2(root/name,backup/name)
 shutil.copy2(snippet,backup/'monkeygift-forms.conf')
 secret=Path('/etc/monkeygift/pancake-test');secret.mkdir(parents=True,exist_ok=True);secret.chmod(0o750);os.chown(secret,0,gid)
 for source,name in [('waffo-test-private.pem','merchant-private.pem'),('waffo-test-webhook-public.pem','platform-public.pem')]:
  dest=secret/name;shutil.copyfile(home/'.config/monkeygift'/source,dest);dest.chmod(0o640);os.chown(dest,0,gid)
 env=secret/'payment.env'
 env.write_text('''WAFFO_ENABLED=1
WAFFO_MODE=test
WAFFO_MERCHANT_ID=MER_3E7YBFMMRpncT0ewJgyB0N
WAFFO_STORE_ID=STO_2DurjmYBMBFTH6KhZfkJLJ
WAFFO_PRODUCT_ID=PROD_0HIiyBPgDxEwxZ1MYQq079
WAFFO_PRIVATE_KEY_FILE=/etc/monkeygift/pancake-test/merchant-private.pem
WAFFO_WEBHOOK_PUBLIC_KEY_FILE=/etc/monkeygift/pancake-test/platform-public.pem
''');env.chmod(0o640);os.chown(env,0,gid)
 for name in manifest:shutil.copyfile(stage/name,root/name)
 (root/'pancake').mkdir(exist_ok=True)
 for p in (stage/'pancake').glob('*.py'):
  d=root/'pancake'/p.name;shutil.copyfile(p,d);d.chmod(0o644)
 drop.parent.mkdir(parents=True,exist_ok=True);drop.write_text('[Service]\nEnvironmentFile=/etc/monkeygift/pancake-test/payment.env\n')
 try:
  subprocess.run(['systemctl','daemon-reload'],check=True)
  subprocess.run(['systemctl','restart','monkeygift-forms.service'],check=True)
  subprocess.run(['systemctl','is-active','--quiet','monkeygift-forms.service'],check=True)
  snippet.write_text(old_nginx.replace('proxy_pass http://127.0.0.1:9474;','proxy_pass http://127.0.0.1:9463;',1))
  subprocess.run(['nginx','-t'],check=True)
  subprocess.run(['systemctl','reload','nginx'],check=True)
 except Exception:
  for name in manifest:shutil.copyfile(backup/name,root/name)
  snippet.write_text(old_nginx);drop.unlink(missing_ok=True)
  subprocess.run(['systemctl','daemon-reload']);subprocess.run(['systemctl','restart','monkeygift-forms.service'])
  subprocess.run(['nginx','-t']);subprocess.run(['systemctl','reload','nginx']);raise
print('Questionnaire Test checkout installed. Backup:',backup)
print('Test payments only. No live generator or sender enabled. Existing Webhook URL is unchanged.')
