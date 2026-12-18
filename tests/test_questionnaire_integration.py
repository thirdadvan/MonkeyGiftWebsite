"""Exercises the real patched questionnaire against synthetic authenticated orders.
MG_PATCHED_BACKEND points to a staging directory made by applying integration.patch
against the versioned server files; no production database or login is accessed.
"""
import importlib.util
import io
import json
import os
import secrets
import sqlite3
import sys
import time
import types
import unittest
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch
import test_pancake as fixtures
from backend.pancake import hooks

@unittest.skipUnless(os.environ.get('MG_PATCHED_BACKEND'),'Requires staged server modules')
class JourneyTests(unittest.TestCase):
    setUpClass=fixtures.PancakeTests.__dict__['setUpClass']
    signed=fixtures.PancakeTests.signed
    count=fixtures.PancakeTests.count
    state=fixtures.PancakeTests.state
    def setUp(self):
        fixtures.PancakeTests.setUp(self)
        folder=Path(os.environ['MG_PATCHED_BACKEND'])
        self.patchmods=patch.dict(sys.modules,{'identity':types.ModuleType('identity'),'pancake':__import__('backend.pancake',fromlist=['hooks'])})
        self.patchmods.start();self.addCleanup(self.patchmods.stop)
        def load(name):
            spec=importlib.util.spec_from_file_location(name,folder/(name+'.py'));module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module);return module
        self.accounts=load('accounts');self.ordering=load('ordering')
        self.envpatch=patch.dict(os.environ,{'WAFFO_ENABLED':'1','WAFFO_MODE':'test'});self.envpatch.start();self.addCleanup(self.envpatch.stop)
        self.servicepatch=patch.object(hooks,'service',return_value=self.service);self.servicepatch.start();self.addCleanup(self.servicepatch.stop)
        self.session=secrets.token_urlsafe(32);self.csrf=secrets.token_urlsafe(32);self.flow=secrets.token_urlsafe(32)
        with self.connect() as db:
            db.executescript('CREATE TABLE submissions(id TEXT PRIMARY KEY,token_hash TEXT,created_utc TEXT,version TEXT,email TEXT,order_ref TEXT,answers TEXT);'+self.accounts.SCHEMA+self.ordering.SCHEMA)
            db.execute('INSERT INTO gift_accounts VALUES(?,?)',('owner','buyer@example.invalid'))
            db.execute('INSERT INTO gift_sessions VALUES(?,?,?)',(self.accounts.digest(self.session),'owner',int(time.time())+600))
        def connect():
            db=self.connect();db.row_factory=sqlite3.Row;return db
        self.app=types.SimpleNamespace(connect=connect,FORM='shared-memory/1',QUESTIONS=tuple((k,k,k) for k in ('recipient','occasion','moment','detail','message')),layout=lambda title,body,lang:body)
    def post(self,action,revision='',extra=None):
        data={'action':action,'flow':self.flow,'revision':revision,'csrf':self.csrf};data.update(extra or {})
        body=urlencode(data).encode()
        env={'REQUEST_METHOD':'POST','CONTENT_TYPE':'application/x-www-form-urlencoded','CONTENT_LENGTH':str(len(body)),'wsgi.input':io.BytesIO(body),'HTTP_COOKIE':f'__Host-mg-session={self.session}; __Host-mg-csrf={self.csrf}','HTTP_SEC_FETCH_SITE':'same-origin'}
        return self.ordering.handle(self.app,env,'zh',lambda status,body,headers=():(status,body,headers))
    def test_authenticated_questionnaire_checkout_settlement_and_resume(self):
        extra=dict(email='buyer@example.invalid',**{k:'Synthetic memory' for k,*_ in self.app.QUESTIONS})
        self.assertEqual(self.post('review',extra=extra)[0],'200 OK')
        with self.connect() as db:rev=db.execute('SELECT revision FROM checkout_orders WHERE flow=?',(self.flow,)).fetchone()[0]
        response=self.post('confirm',rev);self.assertEqual(response[0],'200 OK');self.assertIn('测试付款',response[1])
        self.assertEqual(self.post('pay',rev)[0],'422 Unprocessable Entity')
        for missing in ('terms','privacy','ai_policy'):
            agreement = dict(terms='1',privacy='1',ai_policy='1');agreement.pop(missing)
            self.assertEqual(self.post('pay',rev,agreement)[0],'422 Unprocessable Entity')
        self.assertEqual(self.post('skip',rev)[0],'200 OK')
        response=self.post('pay',rev,{'terms':'1','privacy':'1','ai_policy':'1'});self.assertEqual(response[0],'303 See Other')
        with self.connect() as db:ref=db.execute('SELECT ref FROM checkout_orders WHERE flow=?',(self.flow,)).fetchone()[0]
        self.event['data']['orderMerchantExternalId']=ref;self.event['data']['orderMetadata']['monkeygiftOrder']=ref
        self.assertEqual(self.service.receive(*self.signed()),'paid')
        response=self.post('resume');self.assertIn('测试付款已确认',response[1]);self.assertNotIn('name="promo"',response[1])
        with self.app.connect() as db:
            user=db.execute('SELECT * FROM gift_accounts WHERE sub=?',('owner',)).fetchone()
            page=self.accounts.dashboard(db,user,self.csrf)
            self.assertIn('Sandbox payment confirmed',page)
            self.assertEqual(db.execute('SELECT count(*) FROM pancake_outbox WHERE ref=?',(ref,)).fetchone()[0],1)
        # Original local coupon state remains untouched, no false production dispatch.
        with self.connect() as db:self.assertEqual(db.execute('SELECT state FROM checkout_orders WHERE flow=?',(self.flow,)).fetchone()[0],'waiting')
    def test_csrf_rejected(self):
        self.csrf='wrong'
        self.assertEqual(self.post('review')[0],'403 Forbidden')

    def test_optional_photo_review_and_production_reference(self):
        import tempfile
        from PIL import Image
        from backend.pancake import reference_photo
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ,MG_REFERENCE_PHOTOS=folder):
            out=io.BytesIO();Image.new('RGB',(3,3),'blue').save(out,format='PNG')
            values=dict(action='review',flow=self.flow,revision='',csrf=self.csrf,email='buyer@example.invalid',**{k:'Synthetic memory' for k,*_ in self.app.QUESTIONS})
            body=b''
            for key,value in values.items():
                body+=f'--boundary\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
            body+=b'--boundary\r\nContent-Disposition: form-data; name="photo"; filename="test.png"\r\nContent-Type: image/png\r\n\r\n'+out.getvalue()+b'\r\n--boundary--\r\n'
            env={'REQUEST_METHOD':'POST','CONTENT_TYPE':'multipart/form-data; boundary=boundary','CONTENT_LENGTH':str(len(body)),'wsgi.input':io.BytesIO(body),'HTTP_COOKIE':f'__Host-mg-session={self.session}; __Host-mg-csrf={self.csrf}','HTTP_SEC_FETCH_SITE':'same-origin'}
            response=self.ordering.handle(self.app,env,'en',lambda status,body,headers=():(status,body,headers))
            self.assertEqual(response[0],'200 OK');self.assertIn('reference photo is saved',response[1])
            with self.app.connect() as db:
                row=db.execute('SELECT * FROM checkout_orders WHERE flow=?',(self.flow,)).fetchone()
                photo=reference_photo.get(db,self.flow);self.assertIsNotNone(photo)
                self.assertEqual(set(json.loads(row['answers'])),set(k for k,*_ in self.app.QUESTIONS))
            with patch.dict(sys.modules,{'app':self.app}):
                answers=self.ordering.production_answers(row)
            self.assertIn(reference_photo.url(photo),answers['detail'])
            self.assertEqual(answers['recipient'],'Synthetic memory')
