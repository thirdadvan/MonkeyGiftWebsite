"""Run with sudo on the server after uploading the versioned test package."""
from pathlib import Path
import os,subprocess,shutil,datetime
root=Path('/home/monkeygift_studio01/monkeygift-payment-test')
assert os.geteuid()==0,'sudo required'
assert (root/'pancake/test_receiver.py').is_file(),'Upload test package first'
key=root.parent/'.config/monkeygift/waffo-test-private.pem'
pub=root.parent/'.config/monkeygift/waffo-test-webhook-public.pem'
assert key.is_file() and pub.is_file(),'Missing keys'
conf=root/'test.env'
conf.write_text('''WAFFO_ENABLED=1
WAFFO_MODE=test
WAFFO_MERCHANT_ID=MER_3E7YBFMMRpncT0ewJgyB0N
WAFFO_STORE_ID=STO_2DurjmYBMBFTH6KhZfkJLJ
WAFFO_PRODUCT_ID=PROD_0HIiyBPgDxEwxZ1MYQq079
WAFFO_PRIVATE_KEY_FILE=/home/monkeygift_studio01/.config/monkeygift/waffo-test-private.pem
WAFFO_WEBHOOK_PUBLIC_KEY_FILE=/home/monkeygift_studio01/.config/monkeygift/waffo-test-webhook-public.pem
MG_PANCAKE_TEST_ROOT=/home/monkeygift_studio01/monkeygift-payment-test
''');conf.chmod(0o600)
unit=Path('/etc/systemd/system/monkeygift-pancake-test.service')
unit.write_text('''[Unit]
Description=Monkey Gift isolated Pancake Sandbox webhook
After=network.target
[Service]
User=monkeygift_studio01
WorkingDirectory=/home/monkeygift_studio01/monkeygift-payment-test
EnvironmentFile=/home/monkeygift_studio01/monkeygift-payment-test/test.env
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/usr/bin/gunicorn --bind 127.0.0.1:9474 --workers 2 --timeout 20 --access-logfile /dev/null pancake.test_receiver:application
Restart=on-failure
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ReadWritePaths=/home/monkeygift_studio01/monkeygift-payment-test
UMask=0077
[Install]
WantedBy=multi-user.target
''')
# Existing forms snippet is included by the active HTTPS vhosts. Add one exact path.
p=Path('/etc/nginx/snippets/monkeygift-forms.conf');s=p.read_text()
marker='# Monkey Gift Pancake isolated Test webhook'
if marker not in s:
 assert '/api/webhooks/waffo/test' not in s,'Conflicting route; inspect manually'
 backup=Path('/var/backups/monkeygift');backup.mkdir(parents=True,exist_ok=True)
 shutil.copy2(p,backup/('forms-before-pancake-test-'+datetime.datetime.now().strftime('%Y%m%d%H%M%S')+'.conf'))
 block='''# Monkey Gift Pancake isolated Test webhook
location = /api/webhooks/waffo/test {
    access_log off;
    client_max_body_size 256k;
    proxy_pass http://127.0.0.1:9474;
    proxy_set_header Host $host;
    proxy_set_header X-Waffo-Signature $http_x_waffo_signature;
}
'''
 p.write_text(block+s)
 try:subprocess.run(['nginx','-t'],check=True)
 except Exception:p.write_text(s);raise
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','enable','--now',unit.name],check=True)
subprocess.run(['systemctl','restart',unit.name],check=True)
subprocess.run(['nginx','-t'],check=True)
subprocess.run(['systemctl','reload','nginx'],check=True)
print('Installed isolated Test webhook. No live checkout, generator or sender was enabled.')
