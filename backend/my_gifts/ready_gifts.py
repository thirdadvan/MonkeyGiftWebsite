"""Read the production catalogue only for orders in this signed-in user's library."""
import hashlib
import re
import sqlite3
from contextlib import closing
from html import escape
from pathlib import Path
from account_language import t, language

CATALOGUE = Path('/var/lib/monkeygift-ready/library.sqlite3')
ASSET = re.compile(r'gift/([a-f0-9]{64})/(scene|qr)')


def dialog():
    return f"""<dialog id="gift-qr" class="gift-qr" aria-labelledby="qr-title">
<form method="dialog"><button class="gift-close" aria-label="{t("Close")}">×</button></form>
<h2 id="qr-title"></h2><p>{t("Scan to open this gift")}</p>
<img alt="{t("QR code for this gift")}">
<button type="button" class="button gift-share" hidden>{t("Share QR code")}</button>
<div class="gift-options"><a download="MonkeyGift.png" hidden>{t("Save QR code")}</a>
<button type="button" class="gift-copy">{t("Copy gift link")}</button></div>
<input aria-label="{t("Gift link")}" readonly hidden><p role="status"></p></dialog>
<script defer src="/account/gifts.js?v=states4"></script>"""


def key(ref, receipt):
    return hashlib.sha256((ref + ':' + receipt).encode()).hexdigest()


def lookup(order, asset=None):
    if order['state'] != 'paid' or not order['receipt']:
        return None
    token = key(order['id'], order['receipt'])
    columns = {None:'title, game, entry, mime', 'scene':'mime, scene', 'qr':"'image/png', qr"}
    try:
        with closing(sqlite3.connect(CATALOGUE.as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            return db.execute('SELECT ' + columns[asset] + ' FROM gifts WHERE token=? AND (expires IS NULL OR expires>unixepoch())', (token,)).fetchone()
    except sqlite3.OperationalError:
        # A missing catalogue must never make account sign-in unavailable.
        return None


def resolve(db, sub, row):
    """Presentation identity only. Never change checkout/payment state in the database."""
    result=dict(row)
    if row['state']=='paid' and row['receipt']:
        return result
    try:
        approved=db.execute("""SELECT 1 FROM gift_library g
          JOIN checkout_orders o ON o.ref=g.ref AND o.owner=g.sub
          JOIN sandbox_flows f ON f.ref=o.ref AND f.flow=o.flow
          JOIN sandbox_proofs v ON v.ref=o.ref AND v.scope=f.scope
          JOIN pancake_orders p ON p.ref=o.ref AND p.owner=g.sub AND p.mode='test' AND p.state='paid'
          JOIN pancake_outbox b ON b.ref=p.ref AND b.mode=p.mode
            AND b.payment=p.payment AND b.provider_order=p.provider_order AND b.status='accepted'
          WHERE g.sub=? AND o.ref=?""",(sub,row['id'])).fetchone()
    except sqlite3.OperationalError:
        approved=None
    if approved:
        # Catalogue uses (source ref, production ref), equal for native Test orders.
        result.update(state='paid',receipt=row['id'],test_payment=True)
    return result


def media(db, sub, token, asset):
    rows=db.execute("""SELECT o.ref AS id,o.receipt,o.state FROM checkout_orders o
      JOIN gift_library g ON g.ref=o.ref AND g.sub=o.owner WHERE g.sub=?""",(sub,))
    for row in rows:
        resolved=resolve(db,sub,row)
        if resolved['receipt'] and key(resolved['id'],resolved['receipt'])==token:
            result=lookup(resolved,asset)
            return result if result and result[0] else None


def ticket(row, info):
    title, game, entry, mime = info
    token = key(row['id'], row['receipt'])
    base = '/account/gift/' + token
    scene = base + '/scene' if mime else '/images/mg-emblem-full-colour.png'
    note = '<p class="payment-note">'+('测试支付 · 未实际扣款' if language.get()=='zh' else 'Test payment · No real charge')+'</p>' if dict(row).get('test_payment') else ''
    return f'''<li class="gift-ticket is-ready" id="gift-{token}">
<div class="ticket-scene"><img src="{scene}" alt="" loading="lazy"></div>
<div class="ticket-body"><span class="gift-status">✓ {t("Gift Ready")}</span>
{note}<h2>{escape(title)}</h2><small>{escape(row['created_utc'][:10])}</small></div>
<div class="ticket-actions">
<a class="button" href="{escape(game)}" target="_blank" rel="noopener noreferrer">{t("Play now")} <span aria-hidden="true">↗</span></a>
<a class="button gift-code" href="{base}/qr" data-entry="{escape(entry)}" aria-haspopup="dialog">
<svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M1 1h5v5H1zM12 1h5v5h-5zM1 12h5v5H1zM11 10v4h3v3m0-6h3v2m-7 4h1m6 0h1"/></svg>{t("Show QR code")}</a>
</div></li>'''


COPY = {
 'awaiting_payment': ('Awaiting payment','等待付款','Your answers are saved. Complete checkout to proceed.','问卷已保存，完成结账后订单才会进入后续流程。'),
 'checking_code': ('Checking your code','优惠码核对中','We are confirming your code. Please do not place another order.','正在确认核销结果，请勿重复创建订单。'),
 'confirmed': ('Payment confirmed','付款已确认','Your payment is confirmed. We are waiting for the production system to receive your order.','付款结果已确认，正在等待制作系统接收订单。无需重复付款。'),
 'queued': ('Order received','订单已接收','Your order has been received for production. Your gift will appear here when ready.','制作系统已接收订单。礼物就绪后会在这里显示。'),
 'review': ('Payment needs review','付款需要核对','Please contact order support before paying again.','请联系订单支持核对，请勿再次付款。'),
 'closed': ('Checkout closed','结账已关闭','Contact order support if you need help with this order.','如需继续处理此订单，请联系订单支持。'),
 'test_only': ('Test order saved','测试订单已保存','This order is in the test queue. No real charge was made.','订单已进入测试队列，没有实际扣款。'),
 'received': ('Questionnaire received','问卷已收到','Your order details are saved. Contact support if you need help.','订单资料已保存，如需帮助请联系支持。'),
 'expired': ('Access period ended','在线访问期已结束','The hosted access period has ended. Contact support if you need help.','礼物的在线访问期已结束，如需帮助请联系支持。'),
 'unavailable': ('Checking order progress','正在核对订单进度','We cannot confirm the latest progress right now. Please contact support if this continues.','暂时无法确认最新进度；如持续显示此状态，请联系支持。'),
}


def presentation(db,sub,row,*,sandbox=False,can_resume=False):
    """Stable UI codes from durable website records. No parsing translated prose."""
    resolved=resolve(db,sub,row)
    payment=None
    try:
        payment=db.execute("""SELECT p.mode,p.state,b.status FROM pancake_orders p
          LEFT JOIN pancake_outbox b ON b.ref=p.ref AND b.mode=p.mode
           AND b.payment=p.payment AND b.provider_order=p.provider_order
          WHERE p.ref=? AND p.owner=? ORDER BY CASE p.mode WHEN 'test' THEN 0 ELSE 1 END LIMIT 1""",
          (row['id'],sub)).fetchone()
    except sqlite3.OperationalError:
        pass
    code='received';note='';action=None;poll=False
    zh=language.get()=='zh'
    if row['state']=='checking':code='checking_code';poll=True
    elif row['state']=='waiting':code='awaiting_payment';action='checkout'
    elif row['state']=='paid':code='queued';poll=True;note='全免 · £0' if zh else 'Full discount · £0'
    elif row['state']=='test':code='test_only'
    if payment:
        if payment[0]=='test':note='测试支付 · 未实际扣款' if zh else 'Test payment · No real charge'
        if payment[1]=='paid':
            code='queued' if payment[2]=='accepted' else 'confirmed';action=None;poll=True
        elif payment[1]!='pending':code='review';action='support';poll=True
    if sandbox:
        note='测试支付 · 未实际扣款' if zh else 'Test payment · No real charge'
        if not payment or payment[1]=='pending':
            code='awaiting_payment' if can_resume else 'closed'
            action='checkout' if can_resume else 'support';poll=True
    # An expired record must not fall back to a misleading queued/payment label.
    if resolved['receipt']:
        token=key(row['id'],resolved['receipt'])
        try:
            with closing(sqlite3.connect(CATALOGUE.as_uri()+'?mode=ro&immutable=1',uri=True)) as cat:
                if cat.execute("SELECT 1 FROM sqlite_master WHERE name='gift_states'").fetchone():
                    saved=cat.execute('SELECT code FROM gift_states WHERE token=?',(token,)).fetchone()
                    if saved:
                        code=saved[0] if saved[0] in ('expired','unavailable') else 'unavailable'
                        action='support';poll=code!='expired'
                meta=cat.execute('SELECT expires FROM gifts WHERE token=?',(token,)).fetchone()
                if meta and meta[0] is not None:
                    import time
                    if meta[0]<=time.time():code='expired';action='support';poll=False
        except sqlite3.OperationalError:
            # Payment and order facts still stand, but no completed gift is inferred.
            if code=='queued':code='unavailable';action='support';poll=True
    strings=COPY[code]
    return dict(code=code,label=strings[1 if zh else 0],description=strings[3 if zh else 2],
                note=note,action=action,poll=poll,token=key(row['id'],resolved['receipt'] or row['id']))
