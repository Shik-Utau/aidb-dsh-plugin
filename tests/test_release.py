"""Public release archive acceptance."""
import json
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from package import DEVELOPER_PATH
class ReleaseTests(unittest.TestCase):
    def test_release_is_reproducible_and_has_no_development_state(self):
        scientific_packages = subprocess.check_output(
            [os.environ["AIDB_TEST_PYTHON"], "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
            text=True,
        ).strip()
        with tempfile.TemporaryDirectory() as folder:
            first, second=Path(folder)/"first.zip",Path(folder)/"second.zip"
            for target in (first,second):
                subprocess.run([
                    sys.executable, str(ROOT/"scripts/package.py"), str(target),
                    "--aidb-source", os.environ.get("AIDB_TEST_SOURCE",os.environ["AIDB_TEST_ROOT"]), "--site-packages", scientific_packages,
                ], check=True)
            with first.open("rb") as a, second.open("rb") as b:
                self.assertEqual(hashlib.file_digest(a, "sha256").digest(), hashlib.file_digest(b, "sha256").digest())
            with zipfile.ZipFile(first) as bundle:
                names=set(bundle.namelist())
                self.assertTrue({"plugin.yaml","package.json","cordis.patch.yml","locale/zh.json","README.md","lib/index.js","lib/client.js","scripts/operate.py","skills/ai-ready-db/SKILL.md","skills/ai-ready-db/scripts/aidb_ops.py","skills/ai-ready-db/references/interface-contract.md","skills/ai-ready-db/templates/renaissance_config.yaml","runtime/aidb/skills/dpa-fine-tuning/scripts/utils/config_extractor.py","runtime/aidb/ai_ready_db/cli.py","runtime/site-packages/ase/__init__.py"}<=names)
                for name in names:
                    self.assertFalse(any(part in name.split("/") for part in ("node_modules",".venv","__pycache__",".aidb-sessions")))
                    self.assertFalse(name.endswith(".pyc"))
                    if not name.startswith("runtime/site-packages/"):
                        self.assertFalse(name.endswith((".map",".db")))
                        self.assertIsNone(DEVELOPER_PATH.search(bundle.read(name)),name)
                metadata=json.loads(bundle.read("package.json"))
                self.assertEqual(metadata["exports"]["."],"./lib/index.js")
                self.assertEqual(metadata["exports"]["./client"],"./lib/client.js")
                self.assertEqual(metadata["dsh"]["bundle"]["patch"],"./cordis.patch.yml")
                self.assertIn(metadata["name"].encode(),bundle.read("cordis.patch.yml"))
                installed = Path(folder) / "relocated"
                bundle.extractall(installed)
            sources = os.pathsep.join(str(installed / path) for path in ("runtime/aidb", "runtime/site-packages"))
            subprocess.run([sys.executable, "-B", "-c", """
from ai_ready_db.core.normalization import normalize_json_record
record = normalize_json_record({"source_id": "release-test", "structure": {
    "lattice": {"matrix": [[4, 0, 0], [0, 4, 0], [0, 0, 4]]},
    "sites": [{"species": [{"element": "Si", "occu": 1}], "abc": [0, 0, 0]}],
}}, "release")
assert len(record.record_id) == 32
"""], env={**os.environ, "PYTHONPATH": sources}, check=True)
            missing=subprocess.run([sys.executable,str(installed/"scripts/operate.py")],input=json.dumps({"operation":"bind","args":{},"trusted_context":{"session_id":"release-check","workspace":folder},"runtime":{}}),text=True,capture_output=True,check=True)
            self.assertEqual(json.loads(missing.stdout)["status"],"needs_configuration")
if __name__=="__main__":unittest.main()
