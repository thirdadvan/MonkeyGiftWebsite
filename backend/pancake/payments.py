"""Pancake REST signing, webhook verification and durable settlement outbox.

Spec: docs.waffo.ai/api-reference/{authentication,webhooks}; create-session.
Amounts here are display-unit Decimals. No request body, key or checkout URL logs.
"""
import base64
import hashlib
import json
import re
import sqlite3
import time
import urllib.request
from dataclasses import dataclass
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

class Rejected(ValueError):
    pass

@dataclass(frozen=True)
class Config:
    mode: str
    merchant: str
    store: str
    product: str
    private_key: Path
    webhook_key: Path
    origin: str = 'https://www.monkeygift.net'
    enabled: bool = False

    def validate(self):
        if self.mode not in ('test', 'prod'):
            raise Rejected('Expected test or prod')
        if not all(re.fullmatch(prefix + r'_[A-Za-z0-9]+', value)
                   for prefix, value in [('MER', self.merchant), ('STO', self.store), ('PROD', self.product)]):
            raise Rejected('Invalid configured identifier')
        if urlparse(self.origin).scheme != 'https':
            raise Rejected('HTTPS origin required')


def money(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+(?:\.\d{1,2})?', value):
        raise Rejected('Invalid money')
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise Rejected('Invalid money') from exc
    return result


def signed_headers(path, body, config, timestamp=None):
    """API timestamps are seconds; webhook timestamps are milliseconds."""
    timestamp = str(int(time.time()) if timestamp is None else timestamp)
    digest = base64.b64encode(hashlib.sha256(body).digest()).decode('ascii')
    canonical = f'POST\n{path}\n{timestamp}\n{digest}'.encode('ascii')
    key = serialization.load_pem_private_key(config.private_key.read_bytes(), password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise Rejected('RSA merchant key required')
    signature = key.sign(canonical, padding.PKCS1v15(), hashes.SHA256())
    return {'Content-Type': 'application/json', 'X-Merchant-Id': config.merchant,
            'X-Timestamp': timestamp, 'X-Signature': base64.b64encode(signature).decode('ascii')}


class Client:
    PATH = '/v1/actions/checkout/create-session'
    def __init__(self, config, opener=urllib.request.urlopen):
        config.validate()
        self.config, self.opener = config, opener

    def checkout(self, ref, email, owner, lang, idempotency_key):
        if not self.config.enabled:
            raise Rejected('Payments disabled')
        if len(email.strip()) > 64:
            raise Rejected('Pancake buyerEmail limit is 64 characters')
        payload = {'productId': self.config.product, 'currency': 'GBP',
                   'priceSnapshot': {'amount': '13.00', 'taxIncluded': True, 'taxCategory': 'digital_goods'},
                   'buyerEmail': email, 'buyerIdentity': owner,
                   'orderMerchantExternalId': ref,
                   'metadata': {'monkeygiftOrder': ref}, 'expiresInSeconds': 1800,
                   'allowPromotionCodes': False,
                   'language': 'zh-Hans' if lang == 'zh' else 'en',
                   'successUrl': self.config.origin + '/account/'}
        body = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        headers = signed_headers(self.PATH, body, self.config)
        headers['X-Idempotency-Key'] = idempotency_key
        req = urllib.request.Request('https://api.waffo.ai' + self.PATH, data=body, headers=headers)
        with self.opener(req, timeout=15) as response:
            result = json.loads(response.read(65536))['data']
        parsed = urlparse(result['checkoutUrl'])
        if parsed.scheme != 'https' or parsed.hostname not in ('pancake.waffo.ai', 'checkout.waffo.ai'):
            raise Rejected('Unexpected hosted checkout URL')
        if not isinstance(result.get('sessionId'), str) or not result['sessionId'].startswith('cs_'):
            raise Rejected('Invalid checkout session')
        return result


def verify(raw, header, public_key, now_ms=None):
    """Verify bytes before JSON decoding; strict header parsing and 45-minute retry window."""
    try:
        pairs = [part.strip().split('=', 1) for part in header.split(',')]
        if len(pairs) != 2 or any(len(p) != 2 for p in pairs):
            raise Rejected('Malformed signature')
        parts = dict(pairs)
        if set(parts) != {'t', 'v1'} or not re.fullmatch(r'\d{13}', parts['t']):
            raise Rejected('Malformed signature')
        now = int(time.time() * 1000) if now_ms is None else now_ms
        if abs(now - int(parts['t'])) > 45 * 60 * 1000:
            raise Rejected('Signature outside retry window')
        key = serialization.load_pem_public_key(public_key)
        if not isinstance(key, rsa.RSAPublicKey):
            raise Rejected('RSA platform key required')
        key.verify(base64.b64decode(parts['v1'], validate=True),
                   parts['t'].encode('ascii') + b'.' + raw,
                   padding.PKCS1v15(), hashes.SHA256())
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise Rejected('Invalid envelope')
        return result
    except (InvalidSignature, ValueError, TypeError, KeyError) as exc:
        raise Rejected('Invalid webhook signature or envelope') from exc

SCHEMA = '''
CREATE TABLE IF NOT EXISTS pancake_orders(
 ref TEXT NOT NULL, mode TEXT NOT NULL, owner TEXT NOT NULL, email TEXT NOT NULL,
 product TEXT NOT NULL, expected_amount TEXT NOT NULL DEFAULT '8.00', tax_included INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'pending',
 session_id TEXT UNIQUE, checkout_url TEXT, expires_at TEXT,
 idempotency TEXT NOT NULL UNIQUE, provider_order TEXT, payment TEXT,
 PRIMARY KEY(mode, ref), UNIQUE(mode,payment), UNIQUE(mode,provider_order));
CREATE TABLE IF NOT EXISTS pancake_events(
 mode TEXT NOT NULL, store TEXT NOT NULL, type TEXT NOT NULL, event TEXT NOT NULL,
 digest TEXT NOT NULL, outcome TEXT NOT NULL, raw BLOB NOT NULL, signature TEXT NOT NULL,
 PRIMARY KEY(mode,store,type,event));
CREATE TABLE IF NOT EXISTS pancake_outbox(
 mode TEXT NOT NULL, ref TEXT NOT NULL, provider_order TEXT NOT NULL,
 payment TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
 PRIMARY KEY(mode,ref));
'''

class Payments:
    def __init__(self, config, connect, client=None):
        self.config, self.connect = config, connect
        config.validate()
        self.client = client or Client(config)

    def initialize(self):
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA)
            if "expected_amount" not in {r[1] for r in db.execute("PRAGMA table_info(pancake_orders)")}:
                db.execute("ALTER TABLE pancake_orders ADD COLUMN expected_amount TEXT NOT NULL DEFAULT '8.00'")
            if "tax_included" not in {r[1] for r in db.execute("PRAGMA table_info(pancake_orders)")}:
                db.execute("ALTER TABLE pancake_orders ADD COLUMN tax_included INTEGER NOT NULL DEFAULT 0")

    def start(self, ref, owner, email, lang):
        """Called ONLY with an existing authenticated, frozen questionnaire order."""
        with closing(self.connect()) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN IMMEDIATE')
            existing = db.execute('SELECT * FROM pancake_orders WHERE mode=? AND ref=?',
                                  (self.config.mode, ref)).fetchone()
            if existing:
                if (existing['owner'], existing['email'], existing['product']) != (owner, email, self.config.product):
                    raise Rejected('Order binding changed')
                if existing['state'] != 'pending':
                    raise Rejected('Order is already settled or held')
                if existing['checkout_url']:
                    return existing['checkout_url']
                if existing['expected_amount'] != '13.00' or not existing['tax_included']:
                    raise Rejected('Price changed; start a new questionnaire order')
                token = existing['idempotency']
            else:
                token = hashlib.sha256(f'{self.config.mode}:{self.config.store}:{ref}'.encode()).hexdigest()
                db.execute('INSERT INTO pancake_orders(ref,mode,owner,email,product,idempotency,expected_amount,tax_included) VALUES(?,?,?,?,?,?,?,?)',
                           (ref,self.config.mode,owner,email,self.config.product,token,'13.00',1))
        # No network operation while holding the SQLite transaction.
        result = self.client.checkout(ref,email,owner,lang,token)
        with closing(self.connect()) as db, db:
            db.execute('UPDATE pancake_orders SET session_id=?,checkout_url=?,expires_at=? WHERE mode=? AND ref=?',
                       (result['sessionId'],result['checkoutUrl'],result['expiresAt'],self.config.mode,ref))
        return result['checkoutUrl']

    def receive(self, raw, signature):
        event = verify(raw,signature,self.config.webhook_key.read_bytes())
        if event.get('storeId') != self.config.store or event.get('mode') != self.config.mode:
            raise Rejected('Wrong store or environment')
        et, eid = event.get('eventType'), event.get('eventId')
        if not isinstance(et,str) or not isinstance(eid,str) or not eid:
            raise Rejected('Missing event identity')
        data = event.get('data')
        if not isinstance(data,dict):
            raise Rejected('Missing event data')
        digest = hashlib.sha256(raw).hexdigest()
        with closing(self.connect()) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT digest FROM pancake_events WHERE mode=? AND store=? AND type=? AND event=?',
                             (self.config.mode,self.config.store,et,eid)).fetchone()
            if old:
                # Semantic reserialization is allowed by provider; identity is the dedup key.
                return 'duplicate'
            outcome = 'ignored'
            if et == 'order.completed':
                ref = data.get('orderMerchantExternalId')
                row = db.execute('SELECT * FROM pancake_orders WHERE mode=? AND ref=?',
                                 (self.config.mode,ref)).fetchone()
                if not row:
                    raise Rejected('Unknown internal order')
                if data.get('orderStatus') != 'completed' or data.get('paymentStatus') != 'succeeded':
                    outcome = 'not_paid'
                else:
                    outcome = self._settle(db,row,data)
            # Checkout completion alone, failed payment or a browser return NEVER grants fulfilment.
            db.execute('INSERT INTO pancake_events VALUES(?,?,?,?,?,?,?,?)',
                       (self.config.mode,self.config.store,et,eid,digest,outcome,raw,signature))
        return outcome

    def _settle(self, db, row, data):
        try:
            price = data['listPrice']
            subtotal,total,tax = (money(price[x]) for x in ('subtotal','total','taxAmount'))
            charged = money(data['chargedAmount'])
            discount = money(price.get('discountAmount','0'))
            expected = money(row['expected_amount'])
            expected_matches = total == expected if row['tax_included'] else subtotal == expected
            if data.get('currency') != 'GBP' or not expected_matches or discount != 0:
                raise Rejected('Price/currency mismatch')
            if total != subtotal + tax or charged != total:
                raise Rejected('Charged amount mismatch')
            if not re.fullmatch(r'ORD_[A-Za-z0-9]+', data.get('orderId','')):
                raise Rejected('Invalid provider order')
            if not re.fullmatch(r'PAY_[A-Za-z0-9]+', data.get('paymentId','')):
                raise Rejected('Invalid payment')
            if data.get('orderMetadata',{}).get('monkeygiftOrder') != row['ref']:
                raise Rejected('Order metadata mismatch')
        except (KeyError,TypeError,Rejected):
            if row['state'] != 'paid':
                db.execute("UPDATE pancake_orders SET state='hold' WHERE mode=? AND ref=?",
                           (self.config.mode,row['ref']))
            return 'held_mismatch'
        if row['state'] == 'paid':
            if row['payment'] != data['paymentId'] or row['provider_order'] != data['orderId']:
                return 'held_duplicate_payment'
            return 'already_paid'
        db.execute("UPDATE pancake_orders SET state='paid',provider_order=?,payment=? WHERE mode=? AND ref=?",
                   (data['orderId'],data['paymentId'],self.config.mode,row['ref']))
        db.execute('INSERT INTO pancake_outbox(mode,ref,provider_order,payment) VALUES(?,?,?,?)',
                   (self.config.mode,row['ref'],data['orderId'],data['paymentId']))
        return 'paid'

    def dispatch_one(self, sink):
        """Sink must be idempotent by (mode,ref). Test sink cannot be the live producer.

        Mark complete only after the existing producer has durably accepted the job.
        A crash/retry may call the sink again, so idempotency belongs to the sink too.
        """
        with closing(self.connect()) as db, db:
            db.row_factory=sqlite3.Row
            row=db.execute("SELECT * FROM pancake_outbox WHERE mode=? AND status='pending' ORDER BY rowid LIMIT 1",
                           (self.config.mode,)).fetchone()
        if not row:
            return False
        if sink.mode != self.config.mode:
            raise Rejected('Fulfilment environment mismatch')
        sink.accept(dict(row))
        with closing(self.connect()) as db, db:
            db.execute("UPDATE pancake_outbox SET status='accepted' WHERE mode=? AND ref=?",
                       (row['mode'],row['ref']))
        return True
