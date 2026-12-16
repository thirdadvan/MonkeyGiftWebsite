"""Minimal hooks for the deployed WSGI app/ordering modules (see integration.patch)."""
import os
from contextlib import closing
import sqlite3
import urllib.error
from pathlib import Path
from .payments import Config, Payments, Rejected


def configured():
    return os.environ.get('WAFFO_ENABLED') == '1'


def service(app):
    mode = os.environ.get('WAFFO_MODE', 'test')
    cfg = Config(mode, os.environ['WAFFO_MERCHANT_ID'], os.environ['WAFFO_STORE_ID'],
                 os.environ['WAFFO_PRODUCT_ID'], Path(os.environ['WAFFO_PRIVATE_KEY_FILE']),
                 Path(os.environ['WAFFO_WEBHOOK_PUBLIC_KEY_FILE']), enabled=configured())
    return Payments(cfg, app.connect)


def initialize(app):
    if configured():
        service(app).initialize()


def pay(app, row, owner, lang, reply):
    if not configured() or row['owner'] != owner or row['state'] != 'waiting':
        return reply('409 Conflict','Payment is unavailable for this order.')
    try:
        url = service(app).start(row['ref'], owner, row['email'], lang)
        return reply('303 See Other','',[('Location',url)])
    except (Rejected, OSError, ValueError, KeyError):
        return reply('503 Service Unavailable','Unable to open checkout. Your answers are saved; please retry.')


def status(app, ref):
    if not configured():
        return None
    with closing(app.connect()) as db:
        row=db.execute('SELECT state FROM pancake_orders WHERE mode=? AND ref=?',
                       (os.environ.get('WAFFO_MODE','test'),ref)).fetchone()
    return row[0] if row else None


def webhook(app, env, reply):
    if not configured():
        return reply('404 Not Found','Not found')
    expected='/api/webhooks/waffo/'+os.environ.get('WAFFO_MODE','test')
    if env.get('PATH_INFO') != expected:
        return reply('404 Not Found','Not found')
    if env.get('REQUEST_METHOD') != 'POST':
        return reply('405 Method Not Allowed','Method not allowed')
    try:
        if env.get('CONTENT_TYPE','').split(';')[0] != 'application/json':
            return reply('415 Unsupported Media Type','JSON required')
        size=int(env.get('CONTENT_LENGTH') or '0')
        if not 0 < size <= 262144:
            return reply('413 Content Too Large','Invalid body size')
        raw=env['wsgi.input'].read(size)
        if len(raw)!=size:
            return reply('400 Bad Request','Incomplete body')
        service(app).receive(raw,env.get('HTTP_X_WAFFO_SIGNATURE',''))
        return reply('200 OK','OK')
    except Rejected:
        return reply('400 Bad Request','Unaccepted event')
    except (sqlite3.Error, OSError, KeyError):
        return reply('503 Service Unavailable','Retry later')


def account_status(db, ref):
    if not configured():
        return None
    row = db.execute('SELECT state FROM pancake_orders WHERE mode=? AND ref=?',
                     (os.environ.get('WAFFO_MODE','test'), ref)).fetchone()
    return row[0] if row else None
