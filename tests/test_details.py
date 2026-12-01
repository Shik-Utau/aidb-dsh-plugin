from legacy_compare import public_record
"""Public detail reads use real temporary AIDB storage; faults enter at subprocess boundary."""
import json
from unittest.mock import patch
from types import SimpleNamespace
import test_query as fixtures
from aidb_plugin.operations import execute
import unittest

class DetailTests(unittest.TestCase):
    setUpClass=classmethod(fixtures.QueryTests.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.QueryTests.tearDownClass.__func__)
    setUp=fixtures.QueryTests.setUp
    query=fixtures.QueryTests.query

    def test_detail_is_fresh_persistent_and_selects_only_the_referenced_record(self):
        query=self.query({"formula":"Si"})
        args={"result_id":query["result_id"],"index":1}
        detail=execute("detail",args,self.context,self.runtime)
        self.assertEqual(detail["status"],"complete",detail)
        self.assertEqual(detail["expanded_record_id"],"original")
        self.assertTrue(detail["fresh_read"])
        self.assertNotIn("structure",detail["records"][0])
        recovered=execute("content",{"result_id":detail["result_id"],"record_id":"original"},dict(self.context),self.runtime)
        record=json.loads(recovered["text"])
        self.assertEqual(record["record_id"],"original")
        self.assertEqual(record["energy"],-5)
        self.assertEqual(record["stress_convention"],"tensile_positive")
        direct=execute("detail",{"record_id":"independent"},self.context,self.runtime)
        self.assertEqual(direct["expanded_record_id"],"independent")
        for invalid in [{"index":1},{"result_id":query["result_id"],"index":0},
                        {"result_id":query["result_id"],"index":True},
                        {"result_id":query["result_id"],"record_id":"outside"},
                        {"result_id":query["result_id"],"record_id":"unknown","index":1}]:
            self.assertEqual(execute("detail",invalid,self.context,self.runtime)["status"],"needs_clarification")
        self.assertEqual(execute("content",{"result_id":detail["result_id"],"record_id":"unknown"},self.context,self.runtime)["status"],"not_found")
        execute("bind",{"config_path":str(self.config)},self.context,self.runtime)
        self.assertEqual(execute("detail",args,self.context,self.runtime)["status"],"stale_binding")
        self.assertEqual(execute("content",{"result_id":detail["result_id"],"record_id":"original"},self.context,self.runtime)["status"],"stale_binding")

    def test_result_selected_detail_rejects_rebind_before_fresh_read_without_caller_binding(self):
        from aidb_plugin import operations
        from test_query import LocalASEWorkspace, load_config
        import tempfile
        selected=self.query({"record_id":"original"})
        self.assertEqual(selected["records"][0]["facts"]["labels"]["energy"]["value"],-5)
        with tempfile.TemporaryDirectory(dir=self.root) as other_root:
            from pathlib import Path
            other_root=Path(other_root)
            config_b=other_root/"other.yaml"
            config_b.write_text("ase_sqlite: {path: other.db, json_sidecar_path: other.json}\n")
            config=load_config(self.config)
            config["ase_sqlite"].update(path=str(self.root/"db.db"),json_sidecar_path=str(self.root/"sidecar.json"))
            record=LocalASEWorkspace(config).get_record("original")
            record.energy=record.energy_per_atom=-99
            other=load_config(config_b)
            other["ase_sqlite"].update(path=str(other_root/"other.db"),json_sidecar_path=str(other_root/"other.json"))
            LocalASEWorkspace(other).write_record(record,"fine_tune_working","local_calculation","local_only")
            select=operations.selected_record
            def select_then_rebind(service,args):
                record_id=select(service,args)
                service.bind(config_b)
                return record_id
            with patch.object(operations,"selected_record",side_effect=select_then_rebind):
                detail=execute("detail",{"result_id":selected["result_id"],"index":1},self.context,self.runtime)
            self.assertEqual(detail["status"],"stale_binding",detail)
            self.assertNotIn("records",detail)

    def test_result_selected_detail_uses_snapshot_binding_and_rejects_conflicting_hints(self):
        selected=self.query({"record_id":"original"})
        args={"result_id":selected["result_id"],"record_id":"original"}
        for conflicting in ("different-binding", ""):
            with self.subTest(binding_id=conflicting):
                detail=execute("detail",{**args,"binding_id":conflicting},self.context,self.runtime)
                self.assertEqual(detail["status"],"stale_binding",detail)
                self.assertNotIn("records",detail)
        detail=execute("detail",{**args,"binding_id":selected["binding_id"]},self.context,self.runtime)
        self.assertEqual(detail["status"],"complete",detail)
        self.assertEqual(detail["binding_id"],selected["binding_id"])
        self.assertTrue(detail["fresh_read"])
        self.assertEqual(detail["records"][0]["facts"]["labels"]["energy"]["value"],-5)

    def test_missing_and_invalid_receipts_never_fall_back_to_query_snapshots(self):
        query=self.query({"record_id":"original"})
        self.assertEqual(execute("detail",{"record_id":"missing"},self.context,self.runtime)["status"],"not_found")
        for receipt in ['{"status":"query_complete","complete":false}', '[]']:
            with patch("subprocess.run",return_value=SimpleNamespace(stdout=receipt,returncode=0)):
                result=execute("detail",{"record_id":"original","result_id":query["result_id"]},self.context,self.runtime)
            self.assertEqual(result["status"],"incomplete",result)

    def test_detail_keeps_false_null_not_provided_and_not_applicable(self):
        detail=execute("detail",{"record_id":"original"},self.context,self.runtime)
        facts=detail["records"][0]["facts"]
        self.assertIs(facts["method"]["LDAU"],False)
        self.assertIsNone(facts["labels"]["electronic_converged"])
        self.assertEqual(facts["labels"]["ionic_converged"],"not_applicable")
        self.assertEqual(facts["optional_results"]["charge"]["status"],"null")
        self.assertEqual(facts["training_suitability"],"not_assessed")

    def test_large_full_result_survives_reopen_and_detail_reads_updated_database(self):
        from test_query import LocalASEWorkspace, load_config
        config=load_config(self.config)
        config["ase_sqlite"].update(path=str(self.root/"db.db"),json_sidecar_path=str(self.root/"sidecar.json"))
        db=LocalASEWorkspace(config)
        original=db.get_record("original")
        before=self.query({"record_id":"original"})
        try:
            changed=db.get_record("original")
            changed.energy=-7
            changed.energy_per_atom=-7
            changed.source_metadata["long_array"]=list(range(40000))
            db.write_record(changed,"fine_tune_working","local_calculation","local_only")
            detail=execute("detail",{"record_id":"original","result_id":before["result_id"]},self.context,self.runtime)
            self.assertEqual(detail["records"][0]["facts"]["labels"]["energy"]["value"],-7)
            self.assertLess(len(json.dumps(detail)),32768)
            listing=execute("result",{"result_id":detail["result_id"],"summary":True},self.context,self.runtime)
            self.assertFalse("source_metadata" in listing["records"][0],"summary must omit unbounded raw fields")
            self.assertEqual(listing["records"][0]["facts"]["labels"]["energy"]["value"],-7)
            snapshot=execute("content",{"record_id":"original","result_id":before["result_id"]},self.context,self.runtime)
            self.assertEqual(json.loads(snapshot["text"])["energy"],-5)
            content,offset="",0
            while True:
                page=execute("content",{"record_id":"original","result_id":detail["result_id"],"offset":offset},dict(self.context),self.runtime)
                self.assertEqual(page["status"],"complete",page)
                self.assertLessEqual(len(page["text"]),65536)
                content+=page["text"]
                if page["next_offset"] is None: break
                offset=page["next_offset"]
            record=json.loads(content)
            self.assertEqual(record["energy"],-7)
            self.assertEqual(record["source_metadata"]["long_array"][-1],39999)
        finally:
            db.write_record(original,"fine_tune_working","local_calculation","local_only")

    def test_child_execution_has_its_own_binding_and_attribution(self):
        child={**self.context,"session_id":"child-"+self.context["session_id"],"parent_session_id":self.context["session_id"]}
        query=self.query({"formula":"Si"})
        self.assertEqual(execute("detail",{"record_id":"original"},child,self.runtime)["status"],"needs_configuration")
        execute("bind",{"config_path":str(self.config)},child,self.runtime)
        self.assertEqual(execute("detail",{"result_id":query["result_id"],"index":1},child,self.runtime)["status"],"not_found")
        child_query=execute("query",{"conditions":{"record_id":"original"}},child,self.runtime)
        self.assertEqual(child_query["parent_session_id"],self.context["session_id"])
        value=execute("detail",{"record_id":"original"},child,self.runtime)
        self.assertEqual(value["session_id"],child["session_id"])
        self.assertEqual(value["parent_session_id"],self.context["session_id"])

    def test_detail_matches_fixed_legacy_service_and_published_facts(self):
        import os,sys
        from pathlib import Path
        repo=Path(os.environ["AIDB_LEGACY_ROOT"])
        sys.path.insert(0,str(repo/"src"))
        from matcreator.aidb.service import SessionAIDB,InstalledSkillQuery
        previous=SessionAIDB(self.root,"legacy-detail",query_database=InstalledSkillQuery(os.environ["AIDB_TEST_LEGACY_SKILL"],self.runtime["python"]))
        previous.bind(self.config)
        with patch.dict(os.environ,{"_AIDB_OPS_RUNTIME":"1","PYTHONPATH":self.runtime["aidb_root"]}):
            before=previous.detail("original")
            facts=previous.publish(before)["records"]
        after=execute("detail",{"record_id":"original"},self.context,self.runtime)
        full=execute("content",{"result_id":after["result_id"],"record_id":"original"},self.context,self.runtime)
        self.assertEqual(json.loads(full["text"]),public_record(before["record"]))
        self.assertEqual(after["records"],facts)

    def test_duplicate_id_receipt_is_incomplete_instead_of_a_unique_detail(self):
        from pathlib import Path
        import hashlib
        scope=self.root/".aidb-sessions"/hashlib.sha256(self.context["session_id"].encode()).hexdigest()
        report=scope/"fault-report.json";records=scope/"fault-records.jsonl"
        report.write_text(json.dumps({"conditions":{"record_id":"original"},"complete":True,"match_count":2}))
        records.write_text('{"record_id":"original"}\n{"record_id":"original"}\n')
        receipt=json.dumps({"status":"query_complete","complete":True,"match_count":2,"report_path":str(report),"details_path":str(records)})
        with patch("subprocess.run",return_value=SimpleNamespace(stdout=receipt,returncode=0)):
            value=execute("detail",{"record_id":"original"},self.context,self.runtime)
        self.assertEqual(value["status"],"incomplete",value)
