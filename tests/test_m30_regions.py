import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from backend import db
from backend.regions import sync_regions


class TestRegions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'tmp.db'
        db.init_db(self.path)
        with db.get_conn(self.path) as conn:
            for user in ('u1','u2'):
                conn.execute('INSERT INTO users (id,email,created_at) VALUES (?,?,?)', (user,user,'2026'))
        self.item = dict(id='r', name='色块', note='第一行\n<b>纯文本</b>', color='#feaead', opacity=.65,
                         visible=True, z=1, map_id='e123', event_code='C109', cell_keys=['e123:カ:12','e123:オ:13'])

    def sync(self, *changes, uid='u1', **kwargs):
        body = dict(user_id=uid, event_code='C109', map_id='e123', changes=list(changes))
        body.update(kwargs)
        return sync_regions(uid, 'C109', body, self.path)['regions']

    def test_roundtrip(self):
        saved = self.sync(self.item)
        self.assertEqual(saved, self.sync(self.item))
        self.assertEqual(saved[0]['note'], self.item['note'])
        self.assertEqual(self.sync(uid='u2'), [])
        self.assertEqual(self.sync(map_id='e7'), [])
        self.assertEqual(self.sync(dict(self.item, visible=False))[0]['version'], 2)
        self.assertEqual(self.sync(dict(id='r',deleted=True)), [])

    def test_invalid_scope_or_geometry_is_atomic(self):
        for key, value in [('user_id','u2'),('event_code','C110'),('map_id','e7')]:
            with self.assertRaises(ValueError):
                self.sync(self.item, **{key:value})
        for patch in [dict(cell_keys=['aisle']),dict(cell_keys=[]),dict(color='black'),dict(opacity=2)]:
            with self.assertRaises(ValueError):
                self.sync(self.item, dict(self.item,id='bad',**patch))
        self.assertEqual(self.sync(), [])

    @unittest.skipUnless(shutil.which('node'), 'Node required')
    def test_region_client(self):
        subprocess.run(['node',str(Path(__file__).with_suffix('.js'))],check=True)
