"""Build a read-only snapshot for My gifts without altering either order database."""
import base64
import hashlib
import html
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

FORMS = Path('/var/lib/monkeygift-forms/forms.sqlite3')
STUDIO = Path(os.environ.get('MG_READY_STUDIO', '/var/lib/monkeygift-mail-v3/orders.sqlite3'))
CATALOGUE = Path('/var/lib/monkeygift-ready/library.sqlite3')
ORIGIN = 'https://www.monkeygift.net'
IMAGES = re.compile(rb'data:image/(webp|png|jpe?g);base64,([A-Za-z0-9+/=]{128,})', re.I)
SCHEMA = """CREATE TABLE gifts(token TEXT PRIMARY KEY, version TEXT NOT NULL, title TEXT NOT NULL,
    game TEXT NOT NULL, entry TEXT NOT NULL, mime TEXT NOT NULL, scene BLOB NOT NULL, qr BLOB NOT NULL, expires INTEGER)"""


def preview(game):
    """Use an actual scene from the self-contained game. Never execute its scripts."""
    head = game[:262144]
    match = re.search(rb'<title\b[^>]*>(.{1,1024}?)</title\s*>', head, re.I | re.S)
    if not match:
        match = re.search(rb'<h1\b[^>]*>([^<>]{1,256})</h1\s*>', head, re.I)
    title = ' '.join(html.unescape(match[1].decode('utf-8', 'replace')).split()) if match else ''
    title = re.sub(r'\s*[|·–—-]\s*Monkey\s*Gift\s*$', '', title, flags=re.I)
    title = title or 'Your gift'
    # Both production exporters store WebP stills. Some omit the data URI prefix.
    # Look at the WebP header first so small textures and square tiles are skipped.
    for start in re.finditer(rb'UklGR', game):
        pos = start.start()
        try:
            head = base64.b64decode(game[pos:pos+44], validate=True)
        except ValueError:
            continue
        if head[8:12] != b'WEBP':
            continue
        if head[12:16] == b'VP8 ':
            width, height = (int.from_bytes(head[i:i+2], 'little') & 16383 for i in (26,28))
        elif head[12:16] == b'VP8X':
            width, height = (int.from_bytes(head[i:i+3], 'little')+1 for i in (24,27))
        else:
            continue
        size = int.from_bytes(head[4:8], 'little') + 8
        if 900 <= width <= 4096 and 1.3*height <= width <= 2.1*height and 256 <= size <= 9000000:
            try:
                raw = base64.b64decode(game[pos:pos+4*((size+2)//3)], validate=True)
            except ValueError:
                continue
            if len(raw) == size:
                return title, 'image/webp', raw
    best = None
    for image in IMAGES.finditer(game):
        size = image.end(2) - image.start(2)
        if size > 12000000:
            continue
        context = game[max(0, image.start()-100):image.start()].lower()
        if re.search(rb'(?:avatar|logo|icon|sprite|favicon|portrait)', context):
            continue
        scene = bool(re.search(rb'(?:scene|room|cover|backdrop|background|wall|hero|bg|intro)', context))
        rank = (scene, size >= 25000, min(size, 25000))
        if best is None or rank > best[0]:
            best = (rank, image)
        if scene and size >= 25000:
            break
    if best is None:
        return title, '', b''
    try:
        raw = base64.b64decode(best[1][2], validate=True)
    except ValueError:
        return title, '', b''
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
    elif raw.startswith(b'\xff\xd8\xff'):
        mime = 'image/jpeg'
    elif raw.startswith(b'RIFF') and raw[8:12] == b'WEBP':
        mime = 'image/webp'
    else:
        return title, '', b''
    return title, mime, raw


def make_qr(url):
    import qrcode
    out = io.BytesIO()
    qr = qrcode.QRCode(box_size=14, border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(url)
    try:
        qr.make_image().save(out)
    except ImportError:
        from qrcode.image.pure import PyPNGImage
        qr.make_image(image_factory=PyPNGImage).save(out)
    return out.getvalue()


def eligible(db):
    # Match the same release gates as the delivery service. New protected
    # games must also have a valid delivery proof and both registered routes.
    rows = db.execute("""SELECT o.ref, o.receipt, j.slug, j.qa, length(j.game), length(j.page),
        c.browser_hash, j.payment, j.seq, cut.last_job, cut.paused, a.mode, a.source,
        a.delivered, a.receipt_sha, j.result, m.receipt_sha, a.game_sha, a.page_sha,
        e.body, j.amount, j.currency, q.artifact_sha
        FROM gift_library g JOIN checkout_orders o ON o.ref=g.ref AND g.sub=o.owner
        JOIN studio.jobs j ON j.ref=o.receipt
        JOIN studio.events e ON e.seq=j.paid_seq
        JOIN studio.independent_release_qa q ON q.ref=j.ref
        CROSS JOIN studio.mg_cutover_v1 cut
        LEFT JOIN studio.coupon_exemptions c ON c.ref=j.ref
        LEFT JOIN studio.mg_access_v1 a ON a.ref=j.ref
        LEFT JOIN studio.mail_permits m ON m.ref=j.ref AND m.oid=j.oid
        WHERE o.state='paid' AND j.ack IS NOT NULL AND j.bounced=0
        AND j.qa IS NOT NULL AND length(j.game)>0 AND length(j.page)>0
        AND NOT EXISTS(SELECT 1 FROM studio.formal_order_cancellations f WHERE f.ref=j.ref)
        AND (a.ref IS NULL OR (a.seq=j.seq AND a.revoked=0 AND
          (a.mode='old' OR (a.mode IN ('prod','coupon') AND a.delivered<=unixepoch()
            AND a.delivered+2592000>unixepoch()))))""")
    for (ref,receipt,slug,qa,size,page_size,browser,payment,seq,limit,paused,mode,source,
         delivered,proof,result,permit,game_sha,page_sha,event,amount,currency,artifact) in rows:
        if not re.fullmatch('[0-9a-f]{32}', slug or ''):
            continue
        event = json.loads(event)
        if payment is None:
            if (browser != digest(ref) or mode == 'prod' or event.get('type') != 'coupon_exemption'
                    or event.get('status') != 'authorized' or event.get('ref') != receipt):
                continue
        elif (mode=='coupon' or event.get('livemode') is not True or event.get('verified') is not True
              or event.get('status')!='paid' or any(event.get(k) for k in ('test','disputed','refunded'))
              or not amount or amount<=0 or not payment or
              any(event.get(k)!=v for k,v in dict(ref=receipt,amount=amount,currency=currency,payment=payment).items())):
            continue
        if mode is None and seq > limit:
            continue
        if mode in ('coupon','prod'):
            if paused or source!=ref or not result or proof!=permit or proof!=digest(result):
                continue
        yield ref, receipt, slug, qa, size, page_size, game_sha, page_sha, artifact, delivered

    # Optional extension: older installations can still sync coupon gifts.
    if db.execute("SELECT 1 FROM studio.sqlite_master WHERE name='sandbox_authorizations_v1'").fetchone():
        yield from sandbox_eligible(db)

def sandbox_eligible(db):
    """Read already-authorized and delivered Test gifts; never grant production access."""
    rows=db.execute("""SELECT o.ref,j.slug,j.qa,length(j.game),length(j.page),
        a.game_sha,a.page_sha,q.artifact_sha,a.delivered,j.result,a.receipt_sha,m.receipt_sha,
        e.body,j.raw,j.mail,s.raw_sha,s.mail_sha,s.packet_sha,s.event_sha,s.scope,
        s.test_payment,s.provider_order
        FROM gift_library g JOIN checkout_orders o ON o.ref=g.ref AND o.owner=g.sub
        JOIN sandbox_flows f ON f.flow=o.flow AND f.ref=o.ref AND f.requested IS NOT NULL
        JOIN pancake_orders p ON p.ref=o.ref AND p.owner=o.owner AND p.email=o.email
          AND p.mode='test' AND p.state='paid'
        JOIN pancake_outbox b ON b.ref=p.ref AND b.mode=p.mode AND b.payment=p.payment
          AND b.provider_order=p.provider_order AND b.status='accepted'
        JOIN sandbox_proofs v ON v.ref=o.ref AND v.scope=f.scope
        JOIN studio.sandbox_authorizations_v1 s ON s.ref=o.ref AND s.scope=f.scope
          AND s.test_payment=p.payment AND s.provider_order=p.provider_order
          AND s.event_sha=v.event_sha AND s.packet_sha=v.packet_sha
        JOIN studio.jobs j ON j.ref=s.ref AND j.slug=s.slug
        JOIN studio.events e ON e.seq=j.paid_seq AND e.body=s.event_body
          AND e.eid='sandbox_test:'||j.ref
        JOIN studio.independent_release_qa q ON q.ref=j.ref
        JOIN studio.mg_access_v1 a ON a.ref=j.ref AND a.seq=j.seq AND a.source=o.ref
          AND a.mode='prod' AND a.revoked=0 AND a.delivered<=unixepoch()
          AND a.delivered+2592000>unixepoch()
        JOIN studio.mail_permits m ON m.ref=j.ref AND m.oid=j.oid
        CROSS JOIN studio.mg_cutover_v1 cut
        WHERE cut.paused=0 AND j.payment IS NULL AND j.amount=0 AND j.currency='gbp'
          AND j.bounced=0 AND j.ack IS NOT NULL AND j.qa IS NOT NULL
          AND length(j.game)>0 AND length(j.page)>0 AND j.result IS NOT NULL
          AND NOT EXISTS(SELECT 1 FROM studio.coupon_exemptions c WHERE c.ref=j.ref)
          AND NOT EXISTS(SELECT 1 FROM studio.formal_order_cancellations c WHERE c.ref=j.ref)""")
    for (ref,slug,qa,size,page_size,game_sha,page_sha,artifact,delivered,result,
         proof,permit,event,raw,mail,raw_sha,mail_sha,packet,event_sha,scope,payment,provider) in rows:
        if (not re.fullmatch('[0-9a-f]{32}',slug or '') or proof!=permit or proof!=digest(result)
            or not game_sha or game_sha!=artifact):
            continue
        try:
            e=json.loads(event)
            decision=json.loads(qa)
            if decision.get('ref')!=ref or decision.get('sha256')!=artifact:
                continue
        except (ValueError,TypeError):
            continue
        if (e.get('type')!='sandbox_test' or e.get('authorization')!='sandbox_test'
            or e.get('mode')!='test' or e.get('status')!='authorized'
            or e.get('livemode') is not False or e.get('test') is not True
            or e.get('received_funds') is not False or e.get('amount')!=0
            or raw_sha!=digest(raw) or mail_sha!=digest(mail)
            or any(e.get(k)!=v for k,v in dict(ref=ref,raw_sha=raw_sha,mail_sha=mail_sha,
                packet_sha=packet,event_sha=event_sha,scope=scope,
                test_payment=payment,provider_order=provider).items())):
            continue
        yield ref,ref,slug,qa,size,page_size,game_sha,page_sha,artifact,delivered



def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def sync(gift_path, qr_factory=None):
    qr_factory = qr_factory or make_qr
    # The account DB uses WAL. When no sidecars exist, only use the main
    # file if it remains unchanged and no writer appears during the read.
    wal = Path(str(FORMS) + '-wal')
    standalone = not wal.exists()
    before = FORMS.stat().st_mtime_ns
    options = '?mode=ro&immutable=1' if standalone else '?mode=ro'
    with closing(sqlite3.connect(FORMS.as_uri() + options, uri=True)) as db:
        db.execute('ATTACH ? AS studio', (STUDIO.as_uri() + '?mode=ro',))
        db.execute('PRAGMA query_only=ON')
        db.execute("BEGIN")
        pending = {}
        for ref, receipt, slug, qa, size, page_size, game_sha, page_sha, artifact, delivered in eligible(db):
            game = ORIGIN + '/play/memory-' + slug + '/'
            path = gift_path(game)
            if not re.fullmatch(r'/gift/[a-zA-Z0-9_-]{32,}(?:\.html|/)?', path):
                continue
            if delivered:
                expected = [('game', game[len(ORIGIN):]), ('page', path)]
                if not all(db.execute('SELECT 1 FROM studio.mg_routes_v1 WHERE digest=? AND ref=? AND kind=?',
                                      (digest(url), receipt, kind)).fetchone() for kind,url in expected):
                    continue
            token = hashlib.sha256((ref + ':' + receipt).encode()).hexdigest()
            version = hashlib.sha256(repr((qa, game, path, size, page_size, artifact, game_sha, page_sha, delivered)).encode()).hexdigest()
            pending[token] = (version, receipt, game, ORIGIN + path, game_sha or artifact, page_sha, delivered)
        if standalone and (wal.exists() or FORMS.stat().st_mtime_ns != before):
            return  # The next tick will read the new snapshot.
        previous = {}
        states = {}
        old_states = {}
        if CATALOGUE.exists():
            with closing(sqlite3.connect(CATALOGUE.as_uri() + '?mode=ro&immutable=1', uri=True)) as old:
                previous = dict(old.execute('SELECT token,version FROM gifts'))
                if old.execute("SELECT 1 FROM sqlite_master WHERE name='gift_states'").fetchone():
                    old_states = {r[0]:(r[1],r[2]) for r in old.execute('SELECT token,code,expires FROM gift_states')}
                states = dict(old_states)
                import time
                now = time.time()
                for token, expires in old.execute('SELECT token,expires FROM gifts'):
                    if token not in pending:
                        states[token] = ('expired' if expires is not None and expires<=now else 'unavailable',expires)
                states = {k:('expired' if v[1] is not None and v[1]<=now else v[0],v[1])
                          for k,v in states.items() if k not in pending}
            if previous == {k:v[0] for k,v in pending.items()} and states == old_states:
                return
        with tempfile.TemporaryDirectory(dir=CATALOGUE.parent) as folder:
            target = Path(folder) / 'new.sqlite3'
            with closing(sqlite3.connect(target, uri=True)) as out, out:
                out.execute(SCHEMA)
                out.execute('CREATE TABLE gift_states(token TEXT PRIMARY KEY,code TEXT NOT NULL,expires INTEGER)')
                out.executemany('INSERT INTO gift_states VALUES(?,?,?)',[(k,*v) for k,v in states.items()])
                if previous:
                    out.execute('ATTACH ? AS old', (CATALOGUE.as_uri()+'?mode=ro&immutable=1',))
                for token, (version, receipt, game, entry, expected_sha, page_sha, delivered) in pending.items():
                    if previous.get(token) == version:
                        out.execute('INSERT INTO gifts SELECT * FROM old.gifts WHERE token=?', (token,))
                        continue
                    row = db.execute('SELECT CAST(game AS BLOB), CAST(page AS BLOB) FROM studio.jobs WHERE ref=?', (receipt,)).fetchone()
                    if not row or not row[0]:
                        continue
                    if hashlib.sha256(row[0]).hexdigest() != expected_sha:
                        raise ValueError("Unexpected game checksum")
                    if page_sha and hashlib.sha256(row[1]).hexdigest() != page_sha:
                        raise ValueError("Unexpected gift page checksum")
                    title, mime, scene = preview(row[0])
                    del row
                    if not scene:
                        print('Published game has no supported embedded scene', file=sys.stderr)
                    out.execute('INSERT INTO gifts VALUES(?,?,?,?,?,?,?,?,?)',
                                (token, version, title, game, entry, mime, scene, qr_factory(entry), delivered + 2592000 if delivered else None))
            target.chmod(0o640)
            os.replace(target, CATALOGUE)


if __name__ == '__main__':
    sys.path.insert(0, '/opt/monkeygift-mail-v3')
    import gift_delivery
    sync(gift_delivery.gift_path, gift_delivery.branded_qr)
