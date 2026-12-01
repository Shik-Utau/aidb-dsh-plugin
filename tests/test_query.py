from legacy_compare import public_record
"""Public operation tests use real AIDB records, SQLite and sidecar in a temp directory."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, os.environ["AIDB_TEST_ROOT"])
from ai_ready_db.config import load_config
from ai_ready_db.core.normalization import normalize_json_record
from ai_ready_db.ai_ready_db_Renaissance.local.local_workspace import LocalASEWorkspace
from aidb_plugin.operations import execute
from aidb_plugin.service import SessionAIDB


class QueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.config = cls.root/"db.yaml"
        cls.config.write_text("ase_sqlite: {path: db.db, json_sidecar_path: sidecar.json}\n")
        config = load_config(cls.config)
        config["ase_sqlite"].update(path=str(cls.root/"db.db"), json_sidecar_path=str(cls.root/"sidecar.json"))
        db = LocalASEWorkspace(config)
        structure={"lattice": {"matrix": [[4,0,0],[0,4,0],[0,0,4]]}, "sites": [{"species":[{"element":"Si","occu":1}],"abc":[0,0,0],"label":"Si"}]}
        for name, run, known, forces, stress, start, end in [
            ("original", "run-a", False, True, True, 300, 300),
            ("copy", "run-a", False, True, True, 300, 300),
            ("independent", "run-b", True, True, False, 300, 600),
            ("unknown", None, None, False, False, None, None),
        ]:
            raw={"source_id":name,"structure":structure,"energy":-5,"functional":"PBE",
                 "calculation_type":"static", "calculation_parameters":{} if known is None else {"LDAU":known},
                 "forces":[[0,0,0]] if forces else None,
                 "stress":[[0,0,0],[0,0,0],[0,0,0]] if stress else None,
                 "stress_unit":"eV/Angstrom^3", "stress_convention":"tensile_positive",
                 "source_metadata":{"vasp_facts":{"spacegroup":"P1","initial_structure":{"spacegroup":"Fd-3m"},
                    "sampling":{"target_start_kelvin":start,"target_end_kelvin":end,"observed_temperature_kelvin":300},
                    "source":{"run_fingerprint":run} if run else {}}}, "frame_index":2 if run else None}
            record=normalize_json_record(raw,"test_local")
            record.record_id=name
            record.hubbard_u={"Si":1} if known else None
            db.write_record(record,"fine_tune_working","local_calculation","local_only")
        cls.runtime={"aidb_root":os.environ["AIDB_TEST_ROOT"],"python":os.environ["AIDB_TEST_PYTHON"]}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.context={"session_id":self.id(),"workspace":str(self.root)}
        result=execute("bind",{"config_path":str(self.config)},self.context,self.runtime)
        self.assertEqual(result["status"],"bound",result)

    def query(self, conditions, **extra):
        return execute("query", {"conditions":conditions, **extra}, self.context, self.runtime)

    def test_first_query_selects_default_until_explicit_rebind(self):
        context = {**self.context, "session_id": self.id() + "-fresh"}
        runtime = {**self.runtime, "default_config_path": str(self.config)}
        args = {"conditions": {"formula": "Si"}}
        self.assertEqual(execute("query", args, context, self.runtime)["status"], "needs_configuration")
        result = execute("query", args, context, runtime)
        self.assertEqual(result["status"], "complete", result)
        self.assertEqual(result["matched_count"], 3)
        again = execute("query", args, context, self.runtime)
        self.assertEqual(again["binding_id"], result["binding_id"])
        detail = execute("detail", {"result_id": result["result_id"], "index": 1}, context, self.runtime)
        self.assertEqual(detail["status"], "complete", detail)
        for operation, selection in (("archive", {"directory": "results"}), ("archive_batch", {"directories": ["results"]})):
            error = execute(operation, selection, context, runtime)
            self.assertEqual(error["status"], "needs_configuration", error)
            self.assertIn("aidb_bind", error["message"])

        explicit = execute("bind", {"config_path": str(self.config)}, context, runtime)
        query = execute("query", args, context, {**runtime, "default_config_path": "invalid-relative-path"})
        self.assertEqual(query["binding_id"], explicit["binding_id"])
        old = execute("result", {"result_id": result["result_id"]}, context, runtime)
        self.assertEqual(old["status"], "stale_binding")

    def test_invalid_default_does_not_select_a_library(self):
        context = {**self.context, "session_id": self.id() + "-fresh"}
        args = {"conditions": {"formula": "Si"}}
        for config in ("relative.yaml", str(self.root / "missing.yaml")):
            runtime = {**self.runtime, "default_config_path": config}
            result = execute("query", args, context, runtime)
            self.assertEqual(result["status"], "needs_configuration", result)
        service = SessionAIDB(self.root, context["session_id"])
        self.assertIsNone(service.binding(allow_missing=True))

    def test_explicit_bind_during_default_preflight_wins(self):
        service = SessionAIDB(self.root, self.id() + "-fresh", query_database=lambda *args: ([], {}))
        explicit = self.root / "explicit.yaml"
        explicit.write_text(self.config.read_text())

        def select_default():
            service.bind(explicit)
            return self.config

        query = service.query({"formula": "Si"}, select_default=select_default)
        binding = service.binding(writable=True)
        self.assertEqual(query["binding_id"], binding["binding_id"])
        self.assertEqual(binding["config_path"], str(explicit))

    def test_real_query_is_persisted_bounded_and_owned_by_the_host_session(self):
        result=self.query({"formula":"Si"}, session_id="forged",workspace="/tmp/forged")
        self.assertEqual(result["status"],"complete",result)
        self.assertEqual(result["matched_count"],3)
        self.assertEqual(result["duplicates"],1)
        self.assertEqual(result["coverage"]["unverified_records"],1)
        self.assertEqual(result["session_id"],self.context["session_id"])
        page=execute("result",{"result_id":result["result_id"],"limit":2},self.context,self.runtime)
        self.assertEqual(page["total"],3)
        self.assertEqual(len(page["records"]),2)
        self.assertEqual(page["next_offset"],2)
        self.assertIn("structure",page["records"][0])
        other={**self.context,"session_id":"other-session"}
        execute("bind",{"config_path":str(self.config)},other,self.runtime)
        self.assertEqual(execute("result",{"result_id":result["result_id"]},other,self.runtime)["status"],"not_found")
        execute("bind",{"config_path":str(self.config)},self.context,self.runtime)
        self.assertEqual(execute("result",{"result_id":result["result_id"]},self.context,self.runtime)["status"],"stale_binding")

    def test_ten_native_conditions_keep_intersection_false_and_unknown(self):
        cases=[({"record_id":"copy"},["copy"]),({"formula":"Si2"},["original","independent","unknown"]),
            ({"elements":["Si"]},["original","independent","unknown"]),
            ({"functional":"PBE"},["original","independent","unknown"]),
            ({"calculation_type":"static"},["original","independent","unknown"]),
            ({"source_dataset":"test_local"},["original","independent","unknown"]),
            ({"source_id":"independent"},["independent"]),
            ({"has_hubbard_u":False},["original"]),({"has_hubbard_u":True},["independent"]),
            ({"has_forces":False},["unknown"]),({"has_stress":False},["independent","unknown"]),
            ({"formula":"Si","has_hubbard_u":False,"has_stress":True},["original"])]
        for conditions, expected in cases:
            with self.subTest(conditions=conditions):
                result=self.query(conditions)
                self.assertEqual(result["status"],"complete",result)
                self.assertEqual([r["record_id"] for r in result["records"]],expected)

    def test_postfilters_require_native_conditions_and_use_recorded_role_and_constant_target(self):
        for conditions in [{"target_kelvin":300},{"formula":"Si","spacegroup":"P1"},
                           {"formula":"Si","structure_role":"final"}]:
            self.assertEqual(self.query(conditions)["status"],"needs_clarification")
        initial=self.query({"formula":"Si","structure_role":"initial","spacegroup":"Fd-3m","target_kelvin":300})
        self.assertEqual([r["record_id"] for r in initial["records"]],["original"])
        self.assertEqual(initial["excluded_count"],2)
        final=self.query({"formula":"Si","structure_role":"final","spacegroup":"Fd-3m"})
        self.assertEqual(final["outcome"],"zero_hits")
        for key in ["tags","has_energy","energy_min"]:
            self.assertEqual(self.query({"formula":"Si",key:True})["status"],"needs_clarification" if key == "tags" else "unsupported")
        self.assertEqual(self.query({})["status"],"needs_clarification")

    def test_config_change_and_runtime_failure_cannot_succeed_using_another_config(self):
        copied=self.root/"temporary-config.yaml"
        copied.write_text(self.config.read_text())
        execute("bind",{"config_path":str(copied)},self.context,self.runtime)
        result=self.query({"formula":"Si"})
        copied.write_text(copied.read_text()+"#changed\n")
        self.assertEqual(execute("result",{"result_id":result["result_id"]},self.context,self.runtime)["status"],"stale_binding")
        self.assertEqual(self.query({"formula":"Si"})["status"],"stale_binding")
        broken={**self.runtime,"aidb_root":str(self.root/"missing")}
        self.assertEqual(execute("query",{"conditions":{"formula":"Si"}},self.context,broken)["status"],"needs_configuration")

    def test_timeout_error_receipt_and_incomplete_receipt_are_distinct(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        timed=execute("query",{"conditions":{"formula":"Si"}},self.context,{**self.runtime,"query_timeout":0.001})
        self.assertEqual(timed["status"],"timeout",timed)
        for stdout, code, status in [("[]",0,"incomplete"),
                ('{"status":"error","message":"database read failed"}',1,"failed"),
                ('{"status":"query_complete","complete":false}',0,"incomplete")]:
            with patch("subprocess.run",return_value=SimpleNamespace(stdout=stdout,returncode=code)):
                self.assertEqual(self.query({"formula":"Si"})["status"],status)

    def test_migrated_query_matches_original_public_service_on_the_same_database(self):
        from unittest.mock import patch
        repo=Path(os.environ["AIDB_LEGACY_ROOT"])
        sys.path.insert(0,str(repo/"src"))
        from matcreator.aidb.service import SessionAIDB, InstalledSkillQuery
        legacy_skill=os.environ["AIDB_TEST_LEGACY_SKILL"]
        previous=SessionAIDB(self.root,"legacy-query",query_database=InstalledSkillQuery(legacy_skill,self.runtime["python"]))
        previous.bind(self.config)
        for conditions in [{"formula":"Si"},{"has_hubbard_u":False},{"formula":"Si","spacegroup":"Fd-3m","structure_role":"initial","target_kelvin":300}]:
            with patch.dict(os.environ,{"_AIDB_OPS_RUNTIME":"1","PYTHONPATH":self.runtime["aidb_root"]}):
                before=previous.query(conditions)
            after=self.query(conditions)
            snapshot=execute("result",{"result_id":after["result_id"]},self.context,self.runtime)
            self.assertEqual(public_record(before["records"]),snapshot["records"])
            self.assertEqual(before["duplicates"],after["duplicates"])
            self.assertEqual(before["coverage"],after["coverage"])
            self.assertEqual(before["status"],after["status"])


if __name__ == "__main__": unittest.main()
