"""Run with sudo and the reviewed bundle path. Does not activate production."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def check_health():
    for attempt in range(20):
        try:
            with urllib.request.urlopen('http://127.0.0.1:9463/questionnaire/', timeout=3) as response:
                if response.status == 200:
                    return
        except urllib.error.HTTPError as exc:
            # Authenticated questionnaire redirects to the account signup route.
            if exc.code == 404:
                pass
        except OSError:
            pass
        time.sleep(.5)
    raise RuntimeError('Questionnaire health check failed')


def main():
    assert os.geteuid() == 0, 'Run with sudo'
    archive = Path(sys.argv[1]).resolve()
    forms = Path('/opt/monkeygift-forms')
    current = Path('/srv/monkeygift/current')
    previous = current.resolve(strict=True)
    env = Path('/etc/monkeygift/pancake-test/payment.env').read_text().splitlines()
    assert 'WAFFO_MODE=test' in env and 'WAFFO_ENABLED=1' in env, 'Expected existing enabled Test configuration'
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        with tarfile.open(archive) as tar:
            names = set()
            for member in tar.getmembers():
                parts = Path(member.name).parts
                assert member.isfile() and parts and '..' not in parts and not Path(member.name).is_absolute(), 'Unsafe archive entry'
                assert member.name not in names, 'Duplicate archive entry'
                names.add(member.name)
                dest = stage / member.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, dest.open('wb') as target:
                    shutil.copyfileobj(source, target)
        manifest = json.loads((stage/'manifest.json').read_text())
        commit = manifest['commit']
        assert len(commit) == 40 and all(c in '0123456789abcdef' for c in commit)
        entries = manifest['files']
        assert names == set(entries) | {'manifest.json'}, 'Unexpected archive entries'
        allowed_backend = {'ordering.py','style.css','pancake/payments.py','pancake/checkout_ui.py'}
        allowed_site = {'index.html','style.css','faq-language.js','privacy/index.html','terms/index.html'}
        for name, info in entries.items():
            group, relative = name.split('/',1)
            assert group in ('backend','site') and relative in (allowed_backend if group=='backend' else allowed_site)
            base = forms if group == 'backend' else previous
            assert digest(base/relative) == info['before'], f'{name} changed since review; stopped'
            assert digest(stage/name) == info['after'], f'{name} bundle hash mismatch'
            if name.endswith('.py'):
                compile((stage/name).read_bytes(),name,'exec')
        for relative, expected in manifest['preserve_backend'].items():
            assert digest(forms/relative) == expected, f'{relative} changed since review; stopped'
        release = Path('/srv/monkeygift/releases')/('checkout12-'+commit[:7])
        assert not release.exists(), 'Release already exists; inspect before repeating'
        stamp = time.strftime('%Y%m%d%H%M%S', time.gmtime())
        backup = Path('/var/backups/monkeygift')/('checkout12-'+stamp)
        backup.mkdir(parents=True,mode=0o700)
        (backup/'previous-release.txt').write_text(str(previous)+'\n')
        shutil.copyfile(stage/'manifest.json',backup/'manifest.json')
        shutil.copytree(previous,release,symlinks=True)
        for name in entries:
            if name.startswith('site/'):
                target=release/name[5:]
                target.parent.mkdir(parents=True,exist_ok=True)
                if target.is_symlink(): target.unlink()
                shutil.copyfile(stage/name,target)
                target.chmod(0o644)
        (release/'release.json').write_text(json.dumps({'commit':commit,'mode':'test'})+'\n')
        switched=False
        subprocess.run(['nginx','-t'],check=True)
        subprocess.run(['systemctl','stop','monkeygift-forms.service'],check=True)
        try:
            dbpath=Path('/var/lib/monkeygift-forms/forms.sqlite3')
            with sqlite3.connect('file:'+str(dbpath)+'?mode=ro',uri=True) as source, sqlite3.connect(backup/'forms.sqlite3') as target:
                source.backup(target)
            for name in entries:
                if name.startswith('backend/'):
                    relative=name[8:]
                    dest=forms/relative
                    if dest.exists():
                        saved=backup/relative
                        saved.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copy2(dest,saved)
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(stage/name,dest)
                    dest.chmod(0o644)
            subprocess.run(['systemctl','start','monkeygift-forms.service'],check=True)
            check_health()
            temp_link=current.with_name('current-checkout12-next')
            assert not temp_link.exists() and not temp_link.is_symlink(), 'Temporary symlink already exists'
            temp_link.symlink_to(release)
            os.replace(temp_link,current)
            switched=True
            subprocess.run(['nginx','-t'],check=True)
            subprocess.run(['systemctl','reload','nginx'],check=True)
        except Exception:
            subprocess.run(['systemctl','stop','monkeygift-forms.service'])
            for name, info in entries.items():
                if name.startswith('backend/'):
                    relative=name[8:]
                    if info['before'] is None:
                        (forms/relative).unlink(missing_ok=True)
                    elif (backup/relative).exists():
                        shutil.copy2(backup/relative,forms/relative)
            if switched:
                rollback=current.with_name('current-checkout12-rollback')
                rollback.symlink_to(previous)
                os.replace(rollback,current)
            # Additive DB migration remains compatible; never overwrite newly received payments.
            subprocess.run(['systemctl','start','monkeygift-forms.service'])
            subprocess.run(['nginx','-t'])
            subprocess.run(['systemctl','reload','nginx'])
            raise
        print('Published Test checkout:',commit)
        print('Backup:',backup)
        print('Previous website release:',previous)
        print('GBP12 tax-inclusive request enabled. Confirm UK total in a NEW Test order.')
        print('Existing Webhook unchanged. No production generator or sender enabled.')

if __name__ == '__main__':
    main()
