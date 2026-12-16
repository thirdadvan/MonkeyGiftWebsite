"""Isolated Sandbox receiver. No routes to live production or email delivery."""
import os
import sqlite3
from pathlib import Path
from .payments import Config, Payments, Rejected
from . import hooks
ROOT=Path(os.environ['MG_PANCAKE_TEST_ROOT'])
class App:
    @staticmethod
    def connect():return sqlite3.connect(ROOT/'test.sqlite3',timeout=5)
app=App()
def application(env,start):
    def reply(status,body,extra=()):
        data=body.encode();start(status,[('Content-Type','text/plain; charset=utf-8'),('Content-Length',str(len(data))),('Cache-Control','no-store'),('X-Robots-Tag','noindex, nofollow')]+list(extra));return [data]
    if os.environ.get('WAFFO_MODE')!='test':return reply('503 Service Unavailable','Test receiver requires test mode')
    return hooks.webhook(app,env,reply)
