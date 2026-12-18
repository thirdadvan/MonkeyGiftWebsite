"""Private, expiring reference photos; no public uploads directory or original names."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import struct
import time
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qs

MAX_PHOTO = 5 * 1024 * 1024
MAX_FORM = MAX_PHOTO + 128 * 1024
TTL = 30 * 86400
SCHEMA = '''CREATE TABLE IF NOT EXISTS reference_photos(
 flow TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, created INTEGER NOT NULL,
 mime TEXT NOT NULL, digest TEXT NOT NULL);'''

def directory():
    return Path(os.environ.get('MG_REFERENCE_PHOTOS','/var/lib/monkeygift-forms/reference-photos'))

def parse(env):
    n=int(env.get('CONTENT_LENGTH') or 0)
    if not 0<n<=MAX_FORM: raise ValueError('size')
    raw=env['wsgi.input'].read(n)
    if len(raw)!=n: raise ValueError('truncated')
    kind=env.get('CONTENT_TYPE','')
    if kind.split(';')[0]=='application/x-www-form-urlencoded':
        fields=parse_qs(raw.decode('utf-8'),max_num_fields=15,errors='strict',keep_blank_values=True)
        if any(len(v)!=1 for v in fields.values()): raise ValueError('duplicate')
        return {k:v[0].strip() for k,v in fields.items()},None
    if kind.split(';')[0]!='multipart/form-data': raise ValueError('type')
    msg=BytesParser(policy=policy.default).parsebytes(('Content-Type: '+kind+'\r\nMIME-Version: 1.0\r\n\r\n').encode()+raw)
    if not msg.is_multipart() or msg.defects: raise ValueError('multipart')
    data={}; photo=None;seen=set()
    for part in msg.iter_parts():
        name=part.get_param('name',header='content-disposition')
        if not name or name in seen or len(seen)>=16 or part.is_multipart():raise ValueError('fields')
        seen.add(name);value=part.get_payload(decode=True) or b''
        if part.get_filename() is not None:
            if name!='photo':raise ValueError('file')
            if value:photo=normalise(value)
        else:
            if len(value)>20000:raise ValueError('field size')
            data[name]=value.decode('utf-8').strip()
    return data,photo

def normalise(raw):
    # Decode and re-encode to reject malformed files and remove EXIF/GPS metadata.
    import io
    import warnings
    from PIL import Image, ImageOps
    if len(raw)>MAX_PHOTO:raise ValueError('photo size')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in ('JPEG','PNG') or image.width*image.height>25000000:
                    raise ValueError('photo format')
                image.load(); image=ImageOps.exif_transpose(image).convert('RGB')
                image.thumbnail((2048,2048));out=io.BytesIO();image.save(out,format='JPEG',quality=88)
                return out.getvalue()
    except Exception as error:
        raise ValueError('photo invalid') from error

def save(db,flow,raw):
    token=secrets.token_urlsafe(32);folder=directory();folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    path=folder/token
    with path.open('xb') as f:os.chmod(path,0o600);f.write(raw)
    db.execute('INSERT INTO reference_photos VALUES(?,?,?,?,?) ON CONFLICT(flow) DO UPDATE SET token=excluded.token,created=excluded.created,mime=excluded.mime,digest=excluded.digest',
               (flow,token,int(time.time()),'image/jpeg',hashlib.sha256(raw).hexdigest()))

def get(db,flow):
    return db.execute('SELECT * FROM reference_photos WHERE flow=? AND created>?',(flow,int(time.time())-TTL)).fetchone()

def url(row):
    return 'https://www.monkeygift.net/questionnaire/?photo='+row['token']

def download(app,env,reply):
    token=parse_qs(env.get('QUERY_STRING','')).get('photo',[''])[0]
    if not token:return None
    if env.get('REQUEST_METHOD')!='GET' or len(token)!=43 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_' for c in token):
        return reply('404 Not Found','Not found')
    from contextlib import closing
    with closing(app.connect()) as db:
        row=db.execute('SELECT * FROM reference_photos WHERE token=? AND created>?',(token,int(time.time())-TTL)).fetchone()
    path=directory()/token
    if not row or not path.is_file():return reply('404 Not Found','Not found')
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=row['digest']:return reply('404 Not Found','Not found')
    # app.reply adds HTML headers; provide a separate binary response in app routing.
    return raw

def cleanup(db):
    now=int(time.time());folder=directory()
    live={r[0] for r in db.execute('SELECT token FROM reference_photos WHERE created>?',(now-TTL,))}
    if folder.exists():
        for path in folder.iterdir():
            if path.is_file() and path.name not in live and path.stat().st_mtime<now-TTL:path.unlink()
    db.execute('DELETE FROM reference_photos WHERE created<=?',(now-TTL,))

if __name__ == '__main__':
    import sqlite3
    with sqlite3.connect(os.environ.get('MONKEYGIFT_DB','/var/lib/monkeygift-forms/forms.sqlite3')) as db:
        db.executescript(SCHEMA)
        cleanup(db)
