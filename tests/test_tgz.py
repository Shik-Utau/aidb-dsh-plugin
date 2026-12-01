"""Prebuilt tarball is deterministic and contains only the portable runtime closure."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from package import DEVELOPER_PATH
class TgzTests(unittest.TestCase):
    def test_tarball_closure_hashes_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as folder:
            archives=[Path(folder)/name for name in ('one.tgz','two.tgz')]
            for archive in archives:
                subprocess.run([sys.executable,str(ROOT/'scripts/package-tgz.py'),str(archive),'--aidb-source',os.environ.get('AIDB_TEST_SOURCE',os.environ['AIDB_TEST_ROOT'])],check=True)
            self.assertEqual(archives[0].read_bytes(),archives[1].read_bytes())
            with tarfile.open(archives[0]) as archive:
                payload={member.name.removeprefix('package/'):archive.extractfile(member).read() for member in archive}
            self.assertTrue({'README.md','lib/index.js','lib/client.js','runtime/aidb/ai_ready_db/cli.py','runtime/aidb/skills/dpa-fine-tuning/scripts/utils/config_extractor.py','requirements-science.lock','PROVENANCE.json','PAYLOAD.sha256.json'}<=payload.keys())
            hashes=json.loads(payload['PAYLOAD.sha256.json'])
            self.assertEqual(set(hashes),payload.keys()-{'PAYLOAD.sha256.json'})
            self.assertTrue(all(hashlib.sha256(payload[name]).hexdigest()==digest for name,digest in hashes.items()))
            self.assertTrue(payload['lib/client.js'].lstrip().startswith(b'window.__ModuleLoader__.load'))
            for name,data in payload.items():
                self.assertNotIn('site-packages',name)
                self.assertFalse(name.endswith('.map'))
                self.assertIsNone(DEVELOPER_PATH.search(data),name)
                self.assertNotIn(b'sourceMappingURL',data)
            self.assertNotIn('scripts',json.loads(payload['package.json']))
