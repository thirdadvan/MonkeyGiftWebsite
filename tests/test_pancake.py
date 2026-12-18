import base64
import copy
import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from backend.pancake.payments import Config, Payments, Client, Rejected, signed_headers, verify

class FakeClient:
    def __init__(self): self.calls=[]
    def checkout(self,*args):
        self.calls.append(args)
        return dict(sessionId='cs_example'+str(len(self.calls)),checkoutUrl='https://checkout.waffo.ai/demo/checkout/cs_example'+str(len(self.calls)),expiresAt='2026-12-17T00:00:00Z')

class PancakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.pub=cls.key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name);(p/'pub.pem').write_bytes(self.pub)
        (p/'key.pem').write_bytes(self.key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        self.cfg=Config('test','MER_example','STO_example','PROD_example',p/'key.pem',p/'pub.pem',enabled=True)
        self.connect=lambda: sqlite3.connect(p/'test.sqlite3',timeout=5)
        self.client=FakeClient();self.service=Payments(self.cfg,self.connect,self.client);self.service.initialize()
        self.service.start('MG-EXAMPLE','owner','buyer@example.invalid','en')
        self.event=dict(id='PAY_example',eventId='PAY_example',eventType='order.completed',storeId='STO_example',mode='test',data=dict(orderMerchantExternalId='MG-EXAMPLE',orderMetadata={'monkeygiftOrder':'MG-EXAMPLE'},orderId='ORD_example',paymentId='PAY_example',orderStatus='completed',paymentStatus='succeeded',currency='GBP',chargedAmount='13.00',listPrice=dict(subtotal='10.00',total='13.00',taxAmount='3.00',discountAmount='0.00')))
    def signed(self,event=None,timestamp=None):
        raw=json.dumps(self.event if event is None else event,separators=(',',':')).encode()
        t=str(int(time.time()*1000) if timestamp is None else timestamp)
        sig=self.key.sign(t.encode()+b'.'+raw,padding.PKCS1v15(),hashes.SHA256())
        return raw,'t='+t+',v1='+base64.b64encode(sig).decode()
    def count(self,table):
        with self.connect() as db:return db.execute('SELECT count(*) FROM '+table).fetchone()[0]
    def state(self):
        with self.connect() as db:return db.execute('SELECT state FROM pancake_orders').fetchone()[0]
    def test_success_tax_and_outbox_atomic(self):
        self.assertEqual(self.service.receive(*self.signed()),'paid');self.assertEqual(self.state(),'paid');self.assertEqual(self.count('pancake_outbox'),1)
    def test_duplicate_callback_no_second_job(self):
        self.service.receive(*self.signed());self.assertEqual(self.service.receive(*self.signed()),'duplicate');self.assertEqual(self.count('pancake_outbox'),1)
    def test_inclusive_price_rejects_tax_added_on_top(self):
        self.event['data']['chargedAmount']='14.40'
        self.event['data']['listPrice'].update(subtotal='12.00',total='14.40',taxAmount='2.40')
        self.assertEqual(self.service.receive(*self.signed()),'held_mismatch')
        self.assertEqual(self.count('pancake_outbox'),0)
    def test_old_net_price_order_keeps_original_snapshot(self):
        with self.connect() as db:
            db.execute("UPDATE pancake_orders SET expected_amount='8.00',tax_included=0")
        self.event['data']['chargedAmount']='9.60'
        self.event['data']['listPrice'].update(subtotal='8.00',total='9.60',taxAmount='1.60')
        self.assertEqual(self.service.receive(*self.signed()),'paid')
    def test_migrate_original_database_preserves_old_price(self):
        old_schema = "CREATE TABLE pancake_orders(ref TEXT NOT NULL,mode TEXT NOT NULL,owner TEXT NOT NULL,email TEXT NOT NULL,product TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'pending',session_id TEXT UNIQUE,checkout_url TEXT,expires_at TEXT,idempotency TEXT NOT NULL UNIQUE,provider_order TEXT,payment TEXT,PRIMARY KEY(mode,ref),UNIQUE(mode,payment),UNIQUE(mode,provider_order))"
        with self.connect() as db:
            db.execute('DROP TABLE pancake_orders')
            db.execute(old_schema)
            db.execute("INSERT INTO pancake_orders(ref,mode,owner,email,product,idempotency) VALUES('OLD','test','owner','buyer@example.invalid','PROD_example','old')")
        self.service.initialize()
        self.service.initialize()
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT expected_amount,tax_included FROM pancake_orders WHERE ref='OLD'").fetchone(), ('8.00',0))
        self.service.start('NEW','owner','buyer@example.invalid','en')
        with self.connect() as db:
            self.assertEqual(db.execute("SELECT expected_amount,tax_included FROM pancake_orders WHERE ref='NEW'").fetchone(), ('13.00',1))

    def test_failed_payment_no_production(self):
        self.event['data']['paymentStatus']='failed'
        self.assertEqual(self.service.receive(*self.signed()),'not_paid');self.assertEqual(self.count('pancake_outbox'),0);self.assertEqual(self.state(),'pending')
    def test_tampered_body(self):
        raw,h=self.signed()
        with self.assertRaises(Rejected):self.service.receive(raw+b' ',h)
        self.assertEqual(self.count('pancake_events'),0)
    def test_missing_bad_and_duplicate_signature_headers(self):
        raw,h=self.signed()
        for header in ['', 't=bad,v1=x',h+',t=123']:
            with self.assertRaises(Rejected):self.service.receive(raw,header)
    def test_amount_mismatch_hold_no_job(self):
        self.event['data']['chargedAmount']='0.00'
        self.assertEqual(self.service.receive(*self.signed()),'held_mismatch');self.assertEqual(self.state(),'hold');self.assertEqual(self.count('pancake_outbox'),0)
    def test_bad_subtotal_discount_and_currency(self):
        for field,value in [('currency','USD'),('subtotal','7.00'),('discountAmount','12.00')]:
            data=copy.deepcopy(self.event)
            if field=='currency':data['data'][field]=value
            else:data['data']['listPrice'][field]=value
            data['eventId']+=field
            self.assertEqual(self.service.receive(*self.signed(data)),'held_mismatch')
        self.assertEqual(self.count('pancake_outbox'),0)
    def test_wrong_mode_store_and_unknown_order(self):
        for field,value in [('mode','prod'),('storeId','STO_other')]:
            data=copy.deepcopy(self.event);data[field]=value
            with self.assertRaises(Rejected):self.service.receive(*self.signed(data))
        self.event['data']['orderMerchantExternalId']='unknown'
        with self.assertRaises(Rejected):self.service.receive(*self.signed())
        self.assertEqual(self.count('pancake_events'),0)
    def test_missing_amount_not_assumed_paid(self):
        del self.event['data']['chargedAmount']
        self.assertEqual(self.service.receive(*self.signed()),'held_mismatch');self.assertEqual(self.count('pancake_outbox'),0)
    def test_retry_window_31_minutes_accepted_46_rejected(self):
        now=int(time.time()*1000)
        raw,h=self.signed(timestamp=now-31*60*1000);verify(raw,h,self.pub,now)
        raw,h=self.signed(timestamp=now-46*60*1000)
        with self.assertRaises(Rejected):verify(raw,h,self.pub,now)
    def test_checkout_event_not_payment_evidence(self):
        self.event['eventType']='checkout.completed'
        self.assertEqual(self.service.receive(*self.signed()),'ignored');self.assertEqual(self.count('pancake_outbox'),0)
    def test_repeated_start_reuses_session(self):
        self.service.start('MG-EXAMPLE','owner','buyer@example.invalid','en');self.assertEqual(len(self.client.calls),1)
        with self.assertRaises(Rejected):self.service.start('MG-EXAMPLE','other','buyer@example.invalid','en')
    def test_api_signature_matches_actual_bytes(self):
        body=b'{"currency":"GBP"}';path=Client.PATH
        h=signed_headers(path,body,self.cfg,timestamp=123)
        import hashlib
        text=b'POST\n'+path.encode()+b'\n123\n'+base64.b64encode(hashlib.sha256(body).digest())
        self.key.public_key().verify(base64.b64decode(h['X-Signature']),text,padding.PKCS1v15(),hashes.SHA256())
        self.assertNotIn('X-Environment',h)
    def test_client_endpoint_and_order_payload(self):
        response=io.BytesIO(json.dumps({'data':self.client.checkout()}).encode())
        seen=[]
        def opener(req,timeout):seen.append(req);return response
        result=Client(self.cfg,opener).checkout('MG-EXAMPLE','buyer@example.invalid','owner','zh','stable')
        payload=json.loads(seen[0].data)
        self.assertEqual(seen[0].full_url,'https://api.waffo.ai/v1/actions/checkout/create-session')
        self.assertEqual(payload['priceSnapshot']['amount'],'13.00');self.assertTrue(payload['priceSnapshot']['taxIncluded']);self.assertEqual(payload['language'],'zh-Hans')
        self.assertEqual(payload['orderMerchantExternalId'],'MG-EXAMPLE');self.assertFalse(payload['allowPromotionCodes'])
    def test_sink_requires_paid_and_matching_environment(self):
        class Sink:
            mode='prod'
            def accept(self,job):raise AssertionError('must not dispatch')
        self.assertFalse(self.service.dispatch_one(Sink()))
        self.service.receive(*self.signed())
        with self.assertRaises(Rejected):self.service.dispatch_one(Sink())
    def test_outbox_retry_after_sink_failure(self):
        self.service.receive(*self.signed())
        class Sink:
            mode='test'
            def __init__(self):self.accepted=set()
            def accept(self,job):self.accepted.add(job['ref'])
        sink=Sink();self.assertTrue(self.service.dispatch_one(sink));self.assertFalse(self.service.dispatch_one(sink));self.assertEqual(len(sink.accepted),1)
    def test_event_and_payment_rollback_on_storage_failure(self):
        with self.connect() as db:db.execute("CREATE TRIGGER fail_job BEFORE INSERT ON pancake_outbox BEGIN SELECT RAISE(ABORT,'storage failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.service.receive(*self.signed())
        self.assertEqual(self.state(),'pending');self.assertEqual(self.count('pancake_events'),0)


class HookTests(unittest.TestCase):
    setUpClass = PancakeTests.__dict__['setUpClass']
    setUp = PancakeTests.setUp
    signed = PancakeTests.signed
    count = PancakeTests.count
    state = PancakeTests.state
    def test_webhook_http_raw_and_failure_status(self):
        from backend.pancake import hooks
        from unittest.mock import patch
        from types import SimpleNamespace
        raw,h=self.signed()
        env={'PATH_INFO':'/api/webhooks/waffo/test','REQUEST_METHOD':'POST','CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(raw)),'wsgi.input':io.BytesIO(raw),'HTTP_X_WAFFO_SIGNATURE':h}
        reply=lambda status,body,*args:(status,body)
        with patch.dict('os.environ',{'WAFFO_ENABLED':'1','WAFFO_MODE':'test'}),patch.object(hooks,'service',return_value=self.service):
            self.assertEqual(hooks.webhook(SimpleNamespace(),env,reply)[0],'200 OK')
            env['wsgi.input']=io.BytesIO(raw);env['HTTP_X_WAFFO_SIGNATURE']='invalid'
            self.assertEqual(hooks.webhook(SimpleNamespace(),env,reply)[0],'400 Bad Request')
    def test_redirect_only_created_checkout_never_settles(self):
        from backend.pancake import hooks
        row=dict(owner='owner',state='waiting',ref='MG-EXAMPLE',email='buyer@example.invalid')
        reply=lambda status,body,headers=():(status,headers)
        with patch.dict('os.environ',{'WAFFO_ENABLED':'1'}),patch.object(hooks,'service',return_value=self.service):
            status,headers=hooks.pay(None,row,'owner','en',reply)
            self.assertEqual(status,'303 See Other');self.assertEqual(headers[0][0],'Location')
        self.assertEqual(self.state(),'pending');self.assertEqual(self.count('pancake_outbox'),0)


    def test_existing_twelve_pound_snapshot_still_settles(self):
        with self.connect() as db:
            db.execute("UPDATE pancake_orders SET expected_amount='12.00',tax_included=1")
        self.event['data']['chargedAmount']='12.00'
        self.event['data']['listPrice'].update(subtotal='10.00',total='12.00',taxAmount='2.00')
        self.assertEqual(self.service.receive(*self.signed()),'paid')

if __name__=='__main__': unittest.main()
