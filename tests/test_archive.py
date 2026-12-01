from legacy_compare import public_record
"""Paired archive acceptance at the public operation seam."""
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch
import tempfile
import unittest
from aidb_plugin.operations import execute

FIXTURES = Path(os.environ["AIDB_VASP_FIXTURES"])

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.context = {"session_id": "archive-session", "workspace": str(self.workspace)}
        self.runtime = {"aidb_root": os.environ["AIDB_TEST_ROOT"], "python": os.environ["AIDB_TEST_PYTHON"]}
        from ase.db import connect
        with connect(str(self.root / "db.db")) as db:
            db.count()
        (self.root / "sidecar.json").write_text('{"records":{}}')
        config = self.root / "config.json"
        config.write_text(json.dumps({"database":{"backend":"ase_sqlite"}, "ase_sqlite":{
            "path":str(self.root / "db.db"),"json_sidecar_path":str(self.root / "sidecar.json"),
            "max_query_keys_per_row":64}}))
        self.assertEqual(self.call("bind", config_path=str(config))["status"], "bound")
    def call(self, operation, **args):
        return execute(operation, args, self.context, self.runtime)
    def copy(self, fixture, target=None):
        target = target or fixture
        shutil.copytree(FIXTURES / fixture, self.workspace / target)
        return target
    def record(self, receipt):
        detail = self.call("detail", result_id=receipt["result"]["result_id"], record_id=receipt["record_id"])
        self.assertEqual(detail["status"], "complete", detail)
        page = self.call("result", result_id=detail["result_id"])
        return page["records"][0]
    def test_real_static_relax_md_and_gzip_match_fixed_original_records(self):
        original_root = Path(os.environ["AIDB_LEGACY_ROOT"])
        old_code = """import json,sys
from pathlib import Path
from matcreator.aidb.service import SessionAIDB,InstalledSkillQuery
from matcreator.aidb.archive import archive_vasp_result
s=SessionAIDB(Path(sys.argv[1]),'original-parity',query_database=InstalledSkillQuery(Path(sys.argv[3])))
s.bind(sys.argv[2])
outcome=archive_vasp_result(s,sys.argv[4])
assert outcome['status']=='saved', outcome
print(json.dumps(s.detail(outcome['record_id'])['record']))
"""
        for fixture, energy, kind, frame in [
            ("nacl-static", -27.96859470, "static", 0),
            ("si-pbe-relax", -43.38227814, "relaxation", 2),
            ("si-md-1", -10.85400315, "molecular_dynamics", 2),
            ("si-r2scan-relax", None, "relaxation", None)]:
            with self.subTest(fixture=fixture):
                self.copy(fixture)
                from ase.db import connect
                db_path = self.root / (fixture + ".db")
                with connect(str(db_path)) as db: db.count()
                sidecar = self.root / (fixture + ".json")
                sidecar.write_text('{"records":{}}')
                config = json.loads((self.root / "config.json").read_text())
                config["ase_sqlite"].update(path=str(db_path),json_sidecar_path=str(sidecar))
                old_config = self.root / (fixture + ".config")
                old_config.write_text(json.dumps(config))
                env = {**os.environ, "PYTHONPATH":str(original_root / "src")+os.pathsep+self.runtime["aidb_root"],
                       "AI_READY_DB_ROOT":self.runtime["aidb_root"],"AI_READY_DB_PYTHON":self.runtime["python"]}
                old = json.loads(subprocess.check_output([self.runtime["python"],"-B","-c",old_code,
                    str(self.workspace),str(old_config),os.environ["AIDB_TEST_LEGACY_SKILL"],fixture],env=env,text=True))
                saved = self.call("archive", directory=fixture)
                self.assertEqual(saved["status"], "saved", saved)
                actual = self.record(saved)
                self.assertNotIn("logical_namespace", actual)
                self.assertEqual(actual, public_record(old))
                if energy is not None: self.assertEqual(actual["energy"], energy)
                self.assertEqual(actual["calculation_type"], kind)
                if frame is not None: self.assertEqual(actual["frame_index"], frame)
                if kind == "molecular_dynamics":
                    facts=actual["source_metadata"]["vasp_facts"]
                    self.assertEqual(facts["sampling"]["observed_temperature_kelvin"],289.76)

                    for value, expected in zip(actual["forces"][0],[-0.020744,0.158652,0.087005]):
                        self.assertAlmostEqual(value,expected,delta=5e-7)
        self.assertEqual(self.call("query",conditions={"formula":"Si"})["matched_count"],3)

    def test_repacked_same_frame_does_not_create_a_second_record(self):
        self.copy("si-pbe-relax","original")
        second=self.workspace/"repacked"; second.mkdir()
        for name in ("vasprun.xml","OUTCAR"):
            (second/(name+".gz")).write_bytes(gzip.compress((FIXTURES/"si-pbe-relax"/name).read_bytes()))
        first=self.call("archive",directory="original")
        second=self.call("archive",directory="repacked")
        self.assertEqual((first["status"],second["status"]),("saved","existing"))
        self.assertEqual(first["record_id"],second["record_id"])
        self.assertEqual(self.call("query",conditions={"formula":"Si"})["matched_count"],1)

    def test_unsafe_missing_mismatched_incomplete_and_unconverged_outputs_are_rejected(self):
        for path in ("",None,"..",str(self.root)):
            self.assertEqual(self.call("archive",directory=path)["status"],"invalid_output")
        for scenario,status in [("mismatch","source_conflict"),("xml-truncated","invalid_output"),
                ("outcar-truncated","invalid_output"),("electronic","not_converged"),("ionic","not_converged")]:
            self.copy("si-pbe-relax",scenario); folder=self.workspace/scenario
            xml,outcar=folder/"vasprun.xml",folder/"OUTCAR"
            if scenario=="mismatch": outcar.write_bytes(gzip.decompress((FIXTURES/"nacl-static/OUTCAR.gz").read_bytes()))
            elif scenario=="xml-truncated": xml.write_bytes(xml.read_bytes()[:-3000])
            elif scenario=="outcar-truncated": outcar.write_bytes(outcar.read_bytes()[:-3000])
            elif scenario=="electronic": outcar.write_bytes(outcar.read_bytes().replace(b"aborting loop because EDIFF is reached",b"iteration limit reached"))
            else: outcar.write_bytes(outcar.read_bytes().replace(b"reached required accuracy - stopping structural energy minimisation",b"ionic convergence not reached"))
            rejected=self.call("archive",directory=scenario)
            self.assertEqual(rejected["status"],status,rejected)
            self.assertNotIn("result",rejected)
        self.assertEqual(self.call("query",conditions={"formula":"Si"})["matched_count"],0)

    def test_lost_write_receipt_and_readback_failures_never_claim_success(self):
        self.copy("nacl-static")
        run=subprocess.run
        for failure in ("lost-write-receipt","read-failure","mismatch"):
            def inject(command,*args,**kwargs):
                proc=run(command,*args,**kwargs)
                if failure=="lost-write-receipt" and any(str(x).endswith("archive_database.py") for x in command):
                    proc.stdout="not a receipt"
                if "--conditions-json" in command:
                    if failure=="read-failure": proc.stdout='{"status":"error","message":"injected read failure"}'
                    if failure=="mismatch":
                        receipt=json.loads(proc.stdout)
                        details=Path(receipt["details_path"])
                        values=[json.loads(line) for line in details.read_text().splitlines()]
                        values[0]["energy"]=42
                        details.write_text("\n".join(json.dumps(value) for value in values)+"\n")
                return proc
            with patch("subprocess.run",side_effect=inject):
                outcome=self.call("archive",directory="nacl-static")
            self.assertEqual(outcome["status"],{"lost-write-receipt":"write_unverified",
                "read-failure":"readback_failed","mismatch":"readback_mismatch"}[failure],outcome)
            self.assertFalse(outcome["readback_verified"]); self.assertNotIn("result",outcome)
        verified=self.call("archive",directory="nacl-static")
        self.assertEqual(verified["status"],"existing",verified)
        self.assertEqual(self.call("query",conditions={"formula":"NaCl"})["matched_count"],1)

    def test_old_verified_identity_is_reused_but_missing_pair_evidence_is_ambiguous(self):
        seed = """import importlib.util,json,sys
from pathlib import Path
from matcreator.aidb.vasp_archive import parse_vasp_result
from ai_ready_db.core.normalization import normalize_json_record
from ai_ready_db.ai_ready_db_Renaissance.local.local_workspace import LocalASEWorkspace
spec=importlib.util.spec_from_file_location('ops',sys.argv[1]); ops=importlib.util.module_from_spec(spec); spec.loader.exec_module(ops)
raw=parse_vasp_result(Path(sys.argv[3]))
source=raw['source_metadata']['vasp_facts']['source']
raw['source_id']=source['sha256']['vasprun.xml']
source['file_sha256']=source.pop('sha256')
raw['functional']=ops.vasp_method(raw['calculation_parameters']) or 'PBE'
raw.pop('pbe_header')
if sys.argv[4]=='ambiguous': source['file_sha256'].pop('OUTCAR',None); source['file_sha256'].pop('OUTCAR.gz',None)
record=normalize_json_record(raw,'prototype_vasp_files')
config,_=ops.workspace_config(sys.argv[2],reading=False)
with ops.database_lock(config): LocalASEWorkspace(config).write_record(record,'fine_tune_working','local_calculation','local_only')
print(record.record_id)
"""
        original_root=Path(os.environ["AIDB_LEGACY_ROOT"])
        for mode,fixture in [("legacy","nacl-static"),("ambiguous","si-pbe-relax")]:
            env={**os.environ,"PYTHONPATH":str(original_root/"src")+os.pathsep+self.runtime["aidb_root"]}
            old_id=subprocess.check_output([self.runtime["python"],"-B","-c",seed,
                str(original_root/"plugins/aidb/skills/ai-ready-db/scripts/aidb_ops.py"),
                str(self.root/"config.json"),str(FIXTURES/fixture),mode],env=env,text=True).strip()
            outcome=self.call("archive",directory=self.copy(fixture))
            self.assertEqual(outcome["status"],"existing" if mode=="legacy" else "source_unverified",outcome)
            if mode=="legacy":
                self.assertEqual(outcome["record_id"],old_id)
                self.assertTrue(outcome["readback_verified"])
            else:
                self.assertIn(old_id,outcome["candidate_ids"])
                self.assertFalse(outcome["readback_verified"])
                self.assertNotIn("result",outcome)

    def test_equal_labels_from_a_different_recorded_run_are_kept_distinct(self):
        self.copy("si-pbe-relax","first"); self.copy("si-pbe-relax","second")
        for name in ("vasprun.xml","OUTCAR"):
            path=self.workspace/"second"/name
            before=path.read_bytes(); after=before.replace(b"08:36:02",b"08:36:03",1)
            self.assertNotEqual(before,after);path.write_bytes(after)
        first=self.call("archive",directory="first");second=self.call("archive",directory="second")
        self.assertEqual((first["status"],second["status"]),("saved","saved"))
        self.assertNotEqual(first["record_id"],second["record_id"])
        self.assertEqual(self.call("query",conditions={"formula":"Si"})["matched_count"],2)

    def test_md_early_stop_scf_failure_and_unknown_temperature_keep_distinct_meanings(self):
        for scenario,expected in [("early-stop","invalid_output"),("scf-failed","not_converged"),("missing-temperature","saved")]:
            self.copy("si-md-1",scenario); folder=self.workspace/scenario
            outcar=folder/"OUTCAR.gz"; output=gzip.decompress(outcar.read_bytes())
            if scenario=="early-stop":
                output=output.replace(b"NSW = 3",b"NSW = 4").replace(b"NSW    =      3",b"NSW    =      4")
                xml=folder/"vasprun.xml.gz"
                before,_,runtime=gzip.decompress(xml.read_bytes()).partition(b"<parameters>")
                runtime=runtime.replace(b'<i type="int" name="NSW">     3</i>',b'<i type="int" name="NSW">     4</i>')
                xml.write_bytes(gzip.compress(before+b"<parameters>"+runtime))
            elif scenario=="scf-failed":
                head,marker,tail=output.rpartition(b"aborting loop because EDIFF is reached")
                self.assertTrue(marker);output=head+b"iteration limit reached"+tail
            else: output=output.replace(b"(temperature  289.76 K)",b"(temperature unavailable)")
            outcar.write_bytes(gzip.compress(output))
            outcome=self.call("archive",directory=scenario)
            self.assertEqual(outcome["status"],expected,outcome)
            if expected=="saved":
                sampling=self.record(outcome)["source_metadata"]["vasp_facts"]["sampling"]
                self.assertIsNone(sampling["observed_temperature_kelvin"])
                self.assertIn("observed_temperature_kelvin",sampling["unknown_reasons"])

    def test_write_timeout_has_no_verified_result(self):
        directory=self.copy("nacl-static")
        outcome=execute("archive",{"directory":directory},self.context,{**self.runtime,"query_timeout":0.001})
        self.assertEqual(outcome["status"],"write_unverified",outcome)
        self.assertFalse(outcome["readback_verified"]);self.assertNotIn("result",outcome)

    def test_durable_receipt_cannot_refer_to_a_different_record(self):
        saved=self.call("archive",directory=self.copy("nacl-static"))
        receipt_path=next(self.workspace.rglob("receipt.json"))
        value=json.loads(receipt_path.read_text());value["record_id"]="another-record"
        receipt_path.write_text(json.dumps(value))
        self.assertEqual(self.call("archive_receipt",receipt_id=saved["receipt_id"])["status"],"incomplete")

    def test_receipt_is_bound_to_trusted_session_and_config_and_has_parent_attribution(self):
        self.context["parent_session_id"] = "parent"
        saved = self.call("archive", directory=self.copy("nacl-static"))
        self.assertEqual(saved["session_id"], "archive-session")
        self.assertEqual(saved["parent_session_id"], "parent")
        self.assertEqual(saved["result"]["parent_session_id"], "parent")
        self.assertEqual(self.call("archive_receipt", receipt_id=saved["receipt_id"]), saved)
        other = execute("archive_receipt", {"receipt_id":saved["receipt_id"]},
                        {**self.context, "session_id":"other"}, self.runtime)
        self.assertNotEqual(other["status"], "saved")
        self.call("bind", config_path=str(self.root / "config.json"))
        self.assertEqual(self.call("archive_receipt", receipt_id=saved["receipt_id"])["status"], "stale_binding")

    def test_static_pair_is_independently_read_back_and_repeated_save_is_existing(self):
        directory = self.copy("nacl-static")
        saved = self.call("archive", directory=directory)
        self.assertEqual(saved["status"], "saved", saved)
        self.assertTrue(saved["readback_verified"])
        record = self.record(saved)
        self.assertEqual(record["energy"], -27.96859470)
        self.assertEqual(record["calculation_type"], "static")
        self.assertEqual(record["frame_index"], 0)
        self.assertEqual(len(record["forces"]), 8)
        self.assertEqual(record["stress_unit"], "eV/Angstrom^3")
        self.assertEqual(record["stress_convention"], "tensile_positive")
        self.assertEqual(record["virial_unit"], "eV")
        self.assertIsNone(record["source_metadata"]["vasp_facts"]["labels"]["ionic_converged"])
        existing = self.call("archive", directory=directory)
        self.assertEqual(existing["status"], "existing", existing)
        self.assertEqual(existing["record_id"], saved["record_id"])
        self.assertTrue(existing["readback_verified"])

if __name__ == "__main__": unittest.main()
