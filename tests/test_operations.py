import os
import tempfile
import unittest
from pathlib import Path

from aidb_plugin.operations import execute


class ExplicitRuntimeTests(unittest.TestCase):
    def test_binding_requires_trusted_session_and_explicit_scientific_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            context = {"session_id": "session-a", "workspace": folder}
            self.assertEqual(execute("bind", {"config_path": "missing"}, {}, {})["status"], "needs_configuration")
            missing = execute("bind", {"config_path": "missing", "session_id": "forged"}, context, {})
            self.assertEqual(missing["status"], "needs_configuration")
            self.assertIn("aidb_root", missing["message"])
            config = Path(folder)/"db.yaml"
            config.write_text("ase_sqlite: {path: db.sqlite, json_sidecar_path: sidecar.json}\n")
            runtime = {"aidb_root": os.environ["AIDB_TEST_ROOT"], "python": os.environ["AIDB_TEST_PYTHON"]}
            bound = execute("bind", {"config_path": str(config)}, context, runtime)
            self.assertEqual(bound["status"], "bound", bound)
            self.assertEqual(bound["session_id"], "session-a")
            self.assertEqual(Path(bound["runtime"]["aidb_root"]), Path(runtime["aidb_root"]))
            self.assertEqual(Path(bound["runtime"]["python"]), Path(runtime["python"]).absolute())


if __name__ == "__main__":
    unittest.main()
