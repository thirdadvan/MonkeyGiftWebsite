import contextvars
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import time
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/'backend/my_gifts'
def module(name):
 spec=importlib.util.spec_from_file_location('test_'+name,ROOT/(name+'.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
sync=module('sync_gifts')

class CatalogueTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
  self.db.executescript('''ATTACH ':memory:' AS studio;
   CREATE TABLE gift_library(ref,sub); CREATE TABLE checkout_orders(ref,owner,email,flow,state,receipt);
   CREATE TABLE sandbox_flows(flow,ref,scope,requested); CREATE TABLE sandbox_proofs(ref,scope,event_sha,packet_sha);
   CREATE TABLE pancake_orders(ref,owner,email,mode,state,payment,provider_order);
   CREATE TABLE pancake_outbox(ref,mode,payment,provider_order,status);
   CREATE TABLE studio.sandbox_authorizations_v1(ref,scope,slug,test_payment,provider_order,event_sha,packet_sha,event_body,raw_sha,mail_sha);
   CREATE TABLE studio.jobs(ref,slug,qa,game,page,result,raw,mail,seq,paid_seq,oid,payment,amount,currency,bounced,ack);
   CREATE TABLE studio.events(seq,body,eid);CREATE TABLE studio.independent_release_qa(ref,artifact_sha);
   CREATE TABLE studio.mg_access_v1(ref,seq,source,mode,revoked,delivered,game_sha,page_sha,receipt_sha);
   CREATE TABLE studio.mail_permits(ref,oid,receipt_sha);CREATE TABLE studio.mg_cutover_v1(paused);
   CREATE TABLE studio.coupon_exemptions(ref);CREATE TABLE studio.formal_order_cancellations(ref);''')
  game_hash=hashlib.sha256(b'game').hexdigest();page_hash=hashlib.sha256(b'page').hexdigest();
  ref='MG-SYNTHETIC';slug='a'*32;self.ref=ref;raw='{"detail":"Synthetic"}';mail='test@example.invalid';proof=sync.digest('receipt')
  event=dict(type='sandbox_test',authorization='sandbox_test',mode='test',status='authorized',livemode=False,test=True,received_funds=False,amount=0,ref=ref,raw_sha=sync.digest(raw),mail_sha=sync.digest(mail),packet_sha='packet',event_sha='event',scope='scope',test_payment='PAY_example',provider_order='ORD_example')
  self.event=event;body=json.dumps(event)
  def add(table,values):self.db.execute('INSERT INTO '+table+' VALUES('+','.join('?' for _ in values)+')',values)
  for table,v in [
   ('gift_library',(ref,'owner')),('checkout_orders',(ref,'owner',mail,'flow','waiting',None)),
   ('sandbox_flows',('flow',ref,'scope',1)),('sandbox_proofs',(ref,'scope','event','packet')),
   ('pancake_orders',(ref,'owner',mail,'test','paid','PAY_example','ORD_example')),
   ('pancake_outbox',(ref,'test','PAY_example','ORD_example','accepted')),
   ('studio.sandbox_authorizations_v1',(ref,'scope',slug,'PAY_example','ORD_example','event','packet',body,sync.digest(raw),sync.digest(mail))),
   ('studio.jobs',(ref,slug,json.dumps(dict(ref=ref,sha256=game_hash)),b'game',b'page','receipt',raw,mail,7,9,'oid',None,0,'gbp',0,'ack')),
   ('studio.events',(9,body,'sandbox_test:'+ref)),('studio.independent_release_qa',(ref,game_hash)),
   ('studio.mg_access_v1',(ref,7,ref,'prod',0,time.time()-10,game_hash,page_hash,proof)),
   ('studio.mail_permits',(ref,'oid',proof)),('studio.mg_cutover_v1',(0,))]:add(table,v)
 def eligible(self):return list(sync.sandbox_eligible(self.db))
 def test_delivered_waiting_checkout_is_ready_without_mutation(self):
  self.assertEqual(self.eligible()[0][:2],(self.ref,self.ref))
  self.assertEqual(self.db.execute('SELECT state,receipt FROM checkout_orders').fetchone(),('waiting',None))
 def test_failed_evidence_never_creates_ready_card(self):
  for sql in ["UPDATE studio.mg_access_v1 SET revoked=1","UPDATE studio.mg_access_v1 SET delivered=0","UPDATE studio.mail_permits SET receipt_sha='wrong'","UPDATE studio.jobs SET qa=NULL","UPDATE studio.jobs SET bounced=1","UPDATE pancake_outbox SET status='pending'","UPDATE pancake_orders SET owner='other'","UPDATE studio.mg_cutover_v1 SET paused=1","INSERT INTO studio.formal_order_cancellations VALUES('MG-SYNTHETIC')"]:
   with self.subTest(sql=sql):
    self.db.execute('SAVEPOINT test');self.db.execute(sql);self.assertEqual(self.eligible(),[]);self.db.execute('ROLLBACK TO test');self.db.execute('RELEASE test')
 def test_claimed_live_event_does_not_pass_as_test(self):
  self.event['livemode']=True;body=json.dumps(self.event)
  self.db.execute('UPDATE studio.events SET body=?',(body,));self.db.execute('UPDATE studio.sandbox_authorizations_v1 SET event_body=?',(body,))
  self.assertEqual(self.eligible(),[])
 def test_account_resolution_is_owner_scoped(self):
  self.db.row_factory=sqlite3.Row
  with patch.dict(sys.modules,{'account_language':types.SimpleNamespace(t=lambda x:x,language=contextvars.ContextVar('test_lang',default='en'))}):
   ready=module('ready_gifts')
  row=self.db.execute('SELECT ref AS id,state,receipt FROM checkout_orders').fetchone()
  self.assertEqual(ready.resolve(self.db,'other',row)['receipt'],None)
  resolved=ready.resolve(self.db,'owner',row)
  self.assertEqual(resolved['receipt'],self.ref);self.assertTrue(resolved['test_payment'])
  self.assertEqual(self.db.execute('SELECT state FROM checkout_orders').fetchone()[0],'waiting')

 def test_full_snapshot_and_route_revocation_remove_ready_assets(self):
  import tempfile
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);forms=root/'forms.sqlite3';studio=root/'studio.sqlite3';catalog=root/'catalog.sqlite3'
   self.db.execute('ALTER TABLE studio.coupon_exemptions ADD COLUMN browser_hash')
   self.db.execute('ALTER TABLE studio.mg_cutover_v1 ADD COLUMN last_job DEFAULT 0')
   self.db.execute('CREATE TABLE studio.mg_routes_v1(digest,ref,kind)')
   slug='a'*32;gift='/gift/'+'b'*32+'/'
   for kind,url in [('game','/play/memory-'+slug+'/'),('page',gift)]:
    self.db.execute('INSERT INTO studio.mg_routes_v1 VALUES(?,?,?)',(sync.digest(url),self.ref,kind))
   self.db.commit()
   with sqlite3.connect(forms) as target:self.db.backup(target)
   with sqlite3.connect(studio) as target:self.db.backup(target,name='studio')
   with patch.multiple(sync,FORMS=forms,STUDIO=studio,CATALOGUE=catalog):
    sync.sync(lambda game:gift,lambda entry:b'synthetic QR')
    with sqlite3.connect(catalog) as cat:self.assertEqual(cat.execute('SELECT count(*) FROM gifts').fetchone()[0],1)
    with sqlite3.connect(studio) as change:change.execute("DELETE FROM mg_routes_v1 WHERE kind='page'")
    sync.sync(lambda game:gift,lambda entry:b'synthetic QR')
    with sqlite3.connect(catalog) as cat:
     self.assertEqual(cat.execute('SELECT count(*) FROM gifts').fetchone()[0],0)
     self.assertEqual(cat.execute('SELECT code FROM gift_states').fetchone()[0],'unavailable')

 def test_card_identity_stays_stable_when_coupon_gets_receipt(self):
  self.db.row_factory=sqlite3.Row
  with patch.dict(sys.modules,{'account_language':types.SimpleNamespace(t=lambda x:x,language=contextvars.ContextVar('stable_id_lang',default='en'))}):ready=module('ready_gifts')
  self.db.execute('DELETE FROM pancake_orders');self.db.execute('DELETE FROM pancake_outbox')
  self.db.execute("UPDATE checkout_orders SET state='checking'")
  row=dict(self.db.execute('SELECT ref AS id,state,receipt FROM checkout_orders').fetchone())
  before=ready.presentation(self.db,'owner',row)['token']
  row.update(state='paid',receipt='MG-DIFFERENT-PRODUCTION-ID',created_utc='2026-12-19')
  after=ready.presentation(self.db,'owner',row)['token']
  self.assertEqual(before,after)
  html=ready.ticket(row,('Synthetic gift','/play/demo/','/gift/demo/','image/webp'))
  self.assertIn('id="gift-'+before+'"',html)
  self.assertIn('/account/gift/'+ready.key(row['id'],row['receipt'])+'/qr',html)

class PresentationTests(CatalogueTests):
 def test_structured_statuses_and_no_duplicate_payment_action(self):
  self.db.row_factory=sqlite3.Row
  with patch.dict(sys.modules,{'account_language':types.SimpleNamespace(t=lambda x:x,language=contextvars.ContextVar('lang_ui',default='en'))}):ready=module('ready_gifts')
  row=self.db.execute('SELECT ref AS id,state,receipt FROM checkout_orders').fetchone()
  import tempfile
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);ready.CATALOGUE=Path(temp.name)/'catalogue.sqlite3'
  with sqlite3.connect(ready.CATALOGUE) as cat:cat.execute('CREATE TABLE gifts(token,expires)')
  result=ready.presentation(self.db,'owner',row,sandbox=True)
  self.assertEqual(result['code'],'queued');self.assertIsNone(result['action']);self.assertTrue(result['poll'])
  self.db.execute("UPDATE pancake_outbox SET status='pending'")
  self.assertEqual(ready.presentation(self.db,'owner',row)['code'],'confirmed')
  self.db.execute("UPDATE pancake_orders SET state='hold'")
  result=ready.presentation(self.db,'owner',row);self.assertEqual(result['code'],'review');self.assertEqual(result['action'],'support')
 def test_unpaid_and_coupon_checking_are_separate(self):
  self.db.row_factory=sqlite3.Row
  with patch.dict(sys.modules,{'account_language':types.SimpleNamespace(t=lambda x:x,language=contextvars.ContextVar('lang_ui2',default='zh'))}):ready=module('ready_gifts')
  self.db.execute('DELETE FROM pancake_orders');self.db.execute('DELETE FROM pancake_outbox')
  row=self.db.execute('SELECT ref AS id,state,receipt FROM checkout_orders').fetchone()
  self.assertEqual(ready.presentation(self.db,'owner',row)['action'],'checkout')
  self.db.execute("UPDATE checkout_orders SET state='checking'")
  row=self.db.execute('SELECT ref AS id,state,receipt FROM checkout_orders').fetchone()
  self.assertEqual(ready.presentation(self.db,'owner',row)['label'],'优惠码核对中')
 def test_expired_display_survives_removal_of_private_content(self):
  import tempfile
  self.db.row_factory=sqlite3.Row
  with patch.dict(sys.modules,{'account_language':types.SimpleNamespace(t=lambda x:x,language=contextvars.ContextVar('expired_lang',default='en'))}):ready=module('ready_gifts')
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);ready.CATALOGUE=Path(temp.name)/'catalogue.sqlite3'
  token=ready.key(self.ref,self.ref)
  with sqlite3.connect(ready.CATALOGUE) as cat:
   cat.execute('CREATE TABLE gifts(token,expires)');cat.execute('CREATE TABLE gift_states(token,code,expires)')
   cat.execute('INSERT INTO gift_states VALUES(?,?,?)',(token,'expired',0))
  row=self.db.execute('SELECT ref AS id,state,receipt FROM checkout_orders').fetchone()
  result=ready.presentation(self.db,'owner',row)
  self.assertEqual(result['code'],'expired');self.assertEqual(result['action'],'support');self.assertFalse(result['poll'])
 def test_scene_and_qr_remain_owner_scoped(self):
  import tempfile
  self.db.row_factory=sqlite3.Row
  with patch.dict(sys.modules,{'account_language':types.SimpleNamespace(t=lambda x:x,language=contextvars.ContextVar('media_lang',default='en'))}):ready=module('ready_gifts')
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);ready.CATALOGUE=Path(temp.name)/'catalogue.sqlite3'
  token=ready.key(self.ref,self.ref)
  with sqlite3.connect(ready.CATALOGUE) as cat:
   cat.execute('CREATE TABLE gifts(token,title,game,entry,mime,scene,qr,expires)')
   cat.execute('INSERT INTO gifts VALUES(?,?,?,?,?,?,?,?)',(token,'Synthetic','/play/demo/','/gift/demo/','image/webp',b'scene',b'qr',time.time()+60))
  self.assertIsNone(ready.media(self.db,'other',token,'qr'))
  self.assertEqual(ready.media(self.db,'owner',token,'qr'),('image/png',b'qr'))
  with sqlite3.connect(ready.CATALOGUE) as cat:cat.execute('UPDATE gifts SET expires=0')
  self.assertIsNone(ready.media(self.db,'owner',token,'scene'))
