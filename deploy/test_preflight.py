import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import contextlib
import io

import private_corpus as corpus
import measure_arm as arm


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.name = 'backend/.cache/sec_companyfacts/sample.json'
        self.src = self.root / self.name
        self.src.parent.mkdir(parents=True)
        self.src.write_bytes(b'{}')
        (self.root / 'corpus').mkdir()
        (self.root / 'corpus/manifest.json').write_text(json.dumps({
            self.name: {'sha256':corpus.sha(self.src),'bytes':2}}))
        self.archive = self.root / 'test.zip'

    def test_existing_data_cannot_be_replaced(self):
        corpus.pack(self.root, self.archive)
        self.src.write_bytes(b'xx')
        with self.assertRaises(ValueError):
            corpus.unpack(self.root, self.archive, corpus.sha(self.archive))
        self.assertEqual(self.src.read_bytes(), b'xx')

    def test_archive_digest(self):
        corpus.pack(self.root, self.archive)
        with self.assertRaises(ValueError):
            corpus.unpack(self.root, self.archive, '0' * 64)

    def test_zip_traversal(self):
        with zipfile.ZipFile(self.archive,'w') as z:
            z.writestr('../file',b'{}')
        with self.assertRaises(ValueError):
            corpus.unpack(self.root, self.archive, corpus.sha(self.archive))

    def test_invalid_member(self):
        with zipfile.ZipFile(self.archive,'w') as z:
            z.writestr(self.name,b'xx')
        with self.assertRaises(ValueError):
            corpus.unpack(self.root, self.archive, corpus.sha(self.archive), True)

    def test_rate(self):
        self.assertEqual(arm.rate(dict(eval_count=8,eval_duration=2000000000)),4)
        self.assertIsNone(arm.rate(dict(eval_count=1,eval_duration=0)))

    def test_refuse_wrong_arch(self):
        with patch.object(arm.platform, 'machine',return_value='x86_64'), patch.object(arm,'call') as fn:
            with self.assertRaises(SystemExit):
                arm.main()
            fn.assert_not_called()

    def test_fallback_not_counted(self):
        def fake(port, route, data=None):
            if route == '/api/ps':
                return {'models':[] if not getattr(fake,'started',False) else [dict(name=arm.MODEL,size_vram=0)]}, 0
            if route == '/api/tags':
                return {'models':[dict(name=arm.MODEL,digest='test')]}, 0
            if route == '/api/version':
                return {'version':'fixture'},0
            if route == '/api/generate':
                fake.started=True
                return dict(done=True,response='fixture',eval_duration=1,eval_count=1),1
            return dict(status='extractive_fallback',sources=[{}],agent_trace=[]),1
        with contextlib.chdir(self.root), patch.object(arm.platform,'machine',return_value='aarch64'), \
                patch.object(arm.platform,'system',return_value='Linux'), patch.object(arm,'call',side_effect=fake), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                arm.main()
            log=next(Path('measurements').glob('*.jsonl'))
            self.assertFalse(json.loads(log.read_text().splitlines()[-1])['success'])


if __name__=='__main__':
    unittest.main()
