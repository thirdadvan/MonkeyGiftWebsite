import io
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch
from PIL import Image
from backend.pancake import reference_photo as photo

class PhotoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.env=patch.dict(os.environ,MG_REFERENCE_PHOTOS=self.tmp.name);self.env.start();self.addCleanup(self.env.stop)
        self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row;self.db.executescript(photo.SCHEMA);self.addCleanup(self.db.close)
    def image(self):
        out=io.BytesIO();Image.new('RGB',(4,4),'red').save(out,format='PNG');return out.getvalue()
    def test_valid_image_reencoded_and_private(self):
        raw=photo.normalise(self.image());photo.save(self.db,'flow',raw)
        row=photo.get(self.db,'flow');self.assertEqual(row['mime'],'image/jpeg')
        self.assertEqual((Path(self.tmp.name)/row['token']).stat().st_mode & 0o777,0o600)
        self.assertNotIn('flow',photo.url(row))
    def test_invalid_and_oversize_rejected(self):
        for raw in [b'<svg onload="alert(1)"/>',b'not an image',b'x'*(photo.MAX_PHOTO+1)]:
            with self.assertRaises(ValueError):photo.normalise(raw)
    def test_expiry_and_physical_cleanup(self):
        photo.save(self.db,'flow',photo.normalise(self.image()));row=photo.get(self.db,'flow');path=Path(self.tmp.name)/row['token']
        old=int(time.time())-photo.TTL-10
        self.db.execute('UPDATE reference_photos SET created=?',(old,));os.utime(path,(old,old))
        self.assertIsNone(photo.get(self.db,'flow'));photo.cleanup(self.db);self.assertFalse(path.exists())
    def test_multipart_duplicate_and_one_photo_only(self):
        body=b'--test\r\nContent-Disposition: form-data; name="email"\r\n\r\na@example.invalid\r\n--test\r\nContent-Disposition: form-data; name="photo"; filename="private.png"\r\nContent-Type: image/png\r\n\r\n'+self.image()+b'\r\n--test--\r\n'
        data,pic=photo.parse(dict(CONTENT_LENGTH=str(len(body)),CONTENT_TYPE='multipart/form-data; boundary=test',**{'wsgi.input':io.BytesIO(body)}))
        self.assertEqual(data['email'],'a@example.invalid');self.assertTrue(pic.startswith(b'\xff\xd8'))
        bad=body.replace(b'name="photo"; filename="private.png"',b'name="email"; filename="private.png"')
        with self.assertRaises(ValueError):photo.parse(dict(CONTENT_LENGTH=str(len(bad)),CONTENT_TYPE='multipart/form-data; boundary=test',**{'wsgi.input':io.BytesIO(bad)}))
