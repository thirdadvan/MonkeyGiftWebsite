import importlib.util
from pathlib import Path
import unittest
from unittest.mock import MagicMock,patch
from urllib.error import URLError,HTTPError
spec=importlib.util.spec_from_file_location('my_gifts_deploy',Path(__file__).resolve().parents[1]/'backend/my_gifts/deploy.py')
deploy=importlib.util.module_from_spec(spec);spec.loader.exec_module(deploy)
class ReadinessTests(unittest.TestCase):
 def test_waits_for_gunicorn_socket(self):
  response=MagicMock();response.__enter__.return_value.status=200
  with patch.object(deploy.urllib.request,'urlopen',side_effect=[URLError(ConnectionRefusedError()),response]) as opened,patch.object(deploy.time,'sleep'):
   deploy.wait_for_account()
   self.assertEqual(opened.call_count,2)
 def test_application_error_is_not_hidden_as_startup_delay(self):
  error=HTTPError('http://localhost/',500,'error',{},None)
  with patch.object(deploy.urllib.request,'urlopen',side_effect=error),patch.object(deploy.time,'sleep') as slept:
   with self.assertRaisesRegex(RuntimeError,'HTTP 500'):deploy.wait_for_account()
   slept.assert_not_called()
 def test_timeout_remains_a_failure_for_rollback(self):
  with patch.object(deploy.time,'monotonic',side_effect=[0,1,31]),patch.object(deploy.time,'sleep'),patch.object(deploy.urllib.request,'urlopen',side_effect=URLError(ConnectionRefusedError())):
   with self.assertRaisesRegex(RuntimeError,'roll back'):deploy.wait_for_account()
