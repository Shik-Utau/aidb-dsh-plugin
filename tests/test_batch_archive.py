"""Batch archive user paths at the public structured operation seam."""
import json
import subprocess
import os
from pathlib import Path
import signal
import time
import unittest
from unittest.mock import patch
import test_archive as archive_tests

class BatchArchiveTests(unittest.TestCase):
    setUp=archive_tests.ArchiveTests.setUp
    call=archive_tests.ArchiveTests.call
    copy=archive_tests.ArchiveTests.copy
    record=archive_tests.ArchiveTests.record
    def test_missing_batch_id_lists_owned_current_binding_candidates_without_selecting_or_retrying(self):
        first=self.call("archive_batch",directories=["missing-one"])
        second=self.call("archive_batch",directories=["missing-two"])
        discovered=self.call("archive_batch_receipt",limit=1)
        self.assertEqual(discovered["status"],"complete",discovered)
        self.assertEqual(discovered["kind"],"aidb_batch_candidates")
        self.assertTrue(discovered["requires_explicit_selection"])
        self.assertNotIn("batch_id",discovered)
        self.assertEqual(discovered["total"],2)
        self.assertEqual(len(discovered["batches"]),1)
        following=self.call("archive_batch_receipt",offset=discovered["next_offset"],limit=1)
        rows=discovered["batches"]+following["batches"]
        self.assertEqual({r["batch_id"] for r in rows},{first["batch_id"],second["batch_id"]})
        self.assertEqual({r["directories"][0] for r in rows},{"missing-one","missing-two"})
        self.assertTrue(all(r["status"]=="partial" and r["summary"]["failed"]==1 for r in rows))
        self.assertTrue(all(r["created_at"] for r in rows))
        self.assertEqual(self.call("archive_batch_receipt",batch_id=first["batch_id"]),first)
        from aidb_plugin.operations import execute
        foreign={**self.context,"session_id":"foreign"}
        self.assertEqual(execute("bind",{"config_path":str(self.root/"config.json")},foreign,self.runtime)["status"],"bound")
        self.assertEqual(execute("archive_batch_receipt",{},foreign,self.runtime)["batches"],[])
        self.call("bind",config_path=str(self.root/"config.json"))
        self.assertEqual(self.call("archive_batch_receipt")["batches"],[])
        self.assertEqual(self.call("archive_batch_receipt",batch_id=first["batch_id"])["status"],"stale_binding")

    def test_mixed_batch_retains_per_directory_receipts_and_explicit_retry(self):
        self.copy("nacl-static")
        first=self.call("archive_batch",directories=["nacl-static","repair-me","nacl-static"])
        self.assertEqual(first["status"],"partial",first)
        self.assertEqual(first["summary"],{"total":3,"saved":1,"existing":1,"failed":1,"unverified":0,"not_executed":0})
        self.assertEqual([i["status"] for i in first["items"]],["saved","invalid_output","existing"])
        self.assertEqual(first["items"][0]["record_id"],first["items"][2]["record_id"])
        self.copy("si-md-1","repair-me")
        retry=self.call("archive_batch_retry",batch_id=first["batch_id"])
        self.assertEqual(retry["status"],"complete",retry)
        self.assertEqual(retry["summary"],{"total":3,"saved":2,"existing":1,"failed":0,"unverified":0,"not_executed":0})
        self.assertEqual([len(i["attempts"]) for i in retry["items"]],[1,2,1])
        self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],2)
        for item in retry["items"]:
            receipt=self.call("archive_receipt",receipt_id=item["receipt_id"])
            self.assertTrue(receipt["readback_verified"])
            self.assertEqual(self.record(receipt)["record_id"],item["record_id"])
        self.assertEqual(self.call("archive_batch_receipt",batch_id=first["batch_id"]),retry)

    def test_write_side_effect_exception_is_unverified_and_retry_does_not_duplicate(self):
        self.copy("nacl-static")
        run=subprocess.run
        def inject(command,*args,**kwargs):
            proc=run(command,*args,**kwargs)
            if any(str(x).endswith("archive_database.py") for x in command):
                payload=json.loads(proc.stdout)
                payload.update(status="write_unverified",message="injected sidecar failure after database write")
                proc.stdout=json.dumps(payload)
            return proc
        with patch("subprocess.run",side_effect=inject):
            result=self.call("archive_batch",directories=["nacl-static","missing"])
        self.assertEqual(result["items"][0]["status"],"write_unverified",result)
        self.assertEqual(result["items"][0]["record_id"],result["items"][0]["attempts"][0]["record_id"])
        self.assertEqual(result["summary"]["unverified"],1)
        retry=self.call("archive_batch_retry",batch_id=result["batch_id"],indices=[1])
        self.assertEqual(retry["items"][0]["status"],"existing",retry)
        self.assertEqual(self.call("query",conditions={"formula":"NaCl"})["matched_count"],1)

    def test_cancelled_batch_retains_success_unknown_write_and_unexecuted_then_reconciles(self):
        self.copy("nacl-static");self.copy("si-md-1");self.copy("si-pbe-relax")
        marker=self.root/"written"
        wrapper=self.root/"delayed-python"
        wrapper.write_text("#!"+self.runtime["python"]+chr(10)+"""import json,os,runpy,sys,time
from pathlib import Path
if len(sys.argv)>2 and sys.argv[1]=='-B' and sys.argv[2].endswith('archive_database.py'):
    raw=json.loads((Path(sys.argv[-1])/'verified-source.json').read_text())
    if raw['calculation_type']=='molecular_dynamics':
        sys.argv=sys.argv[2:]
        runpy.run_path(sys.argv[0],run_name='__main__')
        sys.stdout.flush()
        Path("""+repr(str(marker))+""").write_text('written')
        time.sleep(30)
os.execv("""+repr(self.runtime["python"])+""",["""+repr(self.runtime["python"])+"""]+sys.argv[1:])
""")
        wrapper.chmod(0o700)
        request={"operation":"archive_batch","args":{"directories":["nacl-static","si-md-1","si-pbe-relax"]},
                 "trusted_context":{**self.context,"archive_batch_id":"cd"*16},"runtime":{**self.runtime,"python":str(wrapper)}}
        script=Path(__file__).resolve().parents[1]/"scripts/operate.py"
        proc=subprocess.Popen([self.runtime["python"],"-B",str(script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,text=True,start_new_session=True)
        proc.stdin.write(json.dumps(request));proc.stdin.close()
        try:
            deadline=time.monotonic()+25
            while not marker.exists() and time.monotonic()<deadline and proc.poll() is None: time.sleep(0.05)
            self.assertTrue(marker.exists(),"did not reach actual completed MD write")
        finally:
            if proc.poll() is None: os.killpg(proc.pid,signal.SIGTERM)
            proc.wait(timeout=10)
            proc.stdout.close();proc.stderr.close()
        batch_id="cd"*16
        receipt=self.call("archive_batch_receipt",batch_id=batch_id)
        self.assertEqual([item["status"] for item in receipt["items"]],["saved","write_unverified","not_executed"],receipt)
        self.assertEqual(receipt["summary"],{"total":3,"saved":1,"existing":0,"failed":0,"unverified":1,"not_executed":1})
        retry=self.call("archive_batch_retry",batch_id=batch_id)
        self.assertEqual([item["status"] for item in retry["items"]],["saved","existing","saved"],retry)
        self.assertEqual([len(item["attempts"]) for item in retry["items"]],[1,2,1])
        self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],3)

    def test_batch_read_refuses_mismatched_verified_record_reference(self):
        result=self.call("archive_batch",directories=[self.copy("nacl-static")])
        path=next(self.workspace.rglob("batch.json"))
        stored=json.loads(path.read_text());stored["items"][0]["record_id"]="different-record"
        path.write_text(json.dumps(stored))
        self.assertEqual(self.call("archive_batch_receipt",batch_id=result["batch_id"])["status"],"incomplete")

    def test_retry_does_not_rewrite_a_changed_source_after_unknown_write(self):
        self.copy("nacl-static","original")
        run=subprocess.run
        def inject(command,*args,**kwargs):
            proc=run(command,*args,**kwargs)
            if any(str(x).endswith("archive_database.py") for x in command): proc.stdout="lost receipt"
            return proc
        with patch("subprocess.run",side_effect=inject):
            result=self.call("archive_batch",directories=["original"])
        import shutil
        shutil.rmtree(self.workspace/"original")
        self.copy("si-md-1","original")
        retry=self.call("archive_batch_retry",batch_id=result["batch_id"])
        self.assertEqual(retry["items"][0]["status"],"source_conflict",retry)
        self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],1)

    def test_write_and_readback_faults_preserve_neighbors_and_retry_without_duplicates(self):
        self.copy("si-pbe-relax");self.copy("nacl-static")
        run=subprocess.run
        for fault,expected in [("before-write","lookup_failed"),("receipt","write_unverified"),
                               ("readback","readback_failed"),("mismatch","readback_mismatch")]:
            state={"target":False}
            def inject(command,*args,**kwargs):
                if any(str(x).endswith("archive_database.py") for x in command):
                    raw=json.loads((Path(command[-1])/"verified-source.json").read_text())
                    state["target"]=raw["calculation_type"]=="static"
                    if state["target"] and fault=="before-write":
                        return subprocess.CompletedProcess(command,0,json.dumps({"status":"lookup_failed","message":"injected before write"}),"")
                proc=run(command,*args,**kwargs)
                if state["target"] and fault=="receipt" and any(str(x).endswith("archive_database.py") for x in command):
                    proc.stdout="lost write receipt"
                if state["target"] and "--conditions-json" in command:
                    if fault=="readback": proc.stdout='{"status":"error","message":"injected temporary read outage"}'
                    if fault=="mismatch":
                        data=json.loads(proc.stdout);path=Path(data["details_path"])
                        records=[json.loads(line) for line in path.read_text().splitlines()]
                        records[0]["energy"]=42
                        path.write_text(chr(10).join(json.dumps(record) for record in records)+chr(10))
                return proc
            with self.subTest(fault=fault),patch("subprocess.run",side_effect=inject):
                result=self.call("archive_batch",directories=["si-pbe-relax","nacl-static"])
            self.assertIn(result["items"][0]["status"],["saved","existing"])
            self.assertTrue(result["items"][0]["readback_verified"])
            self.assertEqual(result["items"][1]["status"],expected,result)
            self.assertFalse(result["items"][1]["readback_verified"])
            before=self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"]
            self.assertEqual(before,1 if fault=="before-write" else 2)
            retry=self.call("archive_batch_retry",batch_id=result["batch_id"])
            self.assertEqual(retry["status"],"complete",retry)
            self.assertEqual([len(item["attempts"]) for item in retry["items"]],[1,2])
            self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],2)

    def test_explicit_scope_paging_and_session_binding_guards(self):
        for directories in [None,[],"folder",[""],[None],["missing"]*101]:
            self.assertEqual(self.call("archive_batch",directories=directories)["status"],"needs_clarification")
        self.assertFalse(list(self.workspace.rglob("batch.json")))
        result=self.call("archive_batch",directories=["missing"]*21)
        self.assertEqual(result["summary"]["failed"],21)
        self.assertEqual(len(result["items"]),20);self.assertEqual(result["next_offset"],20)
        last=self.call("archive_batch_receipt",batch_id=result["batch_id"],offset=20)
        self.assertEqual(len(last["items"]),1);self.assertIsNone(last["next_offset"])
        from aidb_plugin.operations import execute
        foreign=execute("archive_batch_receipt",{"batch_id":result["batch_id"]},{**self.context,"session_id":"foreign"},self.runtime)
        self.assertEqual(foreign["status"],"not_found")
        for indices in [[],[0],[22],[1,1],[{}],["1"]]:
            self.assertEqual(self.call("archive_batch_retry",batch_id=result["batch_id"],indices=indices)["status"],"needs_clarification")
        self.call("bind",config_path=str(self.root/"config.json"))
        self.assertEqual(self.call("archive_batch_receipt",batch_id=result["batch_id"])["status"],"stale_binding")
        self.assertEqual(self.call("archive_batch_retry",batch_id=result["batch_id"])["status"],"stale_binding")

    def test_same_frame_copy_and_independent_real_run_keep_original_identity_rules(self):
        self.copy("si-pbe-relax","first");self.copy("si-r2scan-relax","independent")
        import gzip
        copy=self.workspace/"gzip-copy";copy.mkdir()
        for name in ("vasprun.xml","OUTCAR"):
            (copy/(name+".gz")).write_bytes(gzip.compress((self.workspace/"first"/name).read_bytes()))
        result=self.call("archive_batch",directories=["first","gzip-copy","independent","first"])
        self.assertEqual([item["status"] for item in result["items"]],["saved","existing","saved","existing"],result)
        self.assertEqual(result["summary"],{"total":4,"saved":2,"existing":2,"failed":0,"unverified":0,"not_executed":0})
        self.assertEqual(self.call("query",conditions={"formula":"Si"})["matched_count"],2)

    def test_many_retries_have_bounded_receipt_pages_and_explicit_attempt_history(self):
        result=self.call("archive_batch",directories=["missing"])
        for _ in range(7):
            result=self.call("archive_batch_retry",batch_id=result["batch_id"])
        self.assertEqual(result["items"][0]["attempt_count"],8)
        self.assertEqual(len(result["items"][0]["attempts"]),5)
        history=self.call("archive_batch_receipt",batch_id=result["batch_id"],item_index=1,attempt_offset=0)
        self.assertEqual(history["items"][0]["attempts"][0]["attempt"],1)
        self.assertEqual(len(history["items"][0]["attempts"]),8)

    def test_ambiguous_historical_source_does_not_hide_verified_neighbor(self):
        archive_tests.ArchiveTests.test_old_verified_identity_is_reused_but_missing_pair_evidence_is_ambiguous(self)
        self.copy("si-md-1")
        result=self.call("archive_batch",directories=["nacl-static","si-pbe-relax","si-md-1"])
        self.assertEqual([item["status"] for item in result["items"]],["existing","source_unverified","saved"],result)
        self.assertEqual(result["summary"],{"total":3,"saved":1,"existing":1,"failed":0,"unverified":1,"not_executed":0})
        self.assertEqual(len(result["items"][1]["candidate_ids"]),1)
        self.assertEqual(result["unique_verified_record_count"],2)

    def test_receipt_persistence_failure_keeps_public_batch_and_unknown_write(self):
        self.copy("si-pbe-relax");self.copy("nacl-static")
        replace=Path.replace
        def fail_receipt(path,target):
            target=Path(target)
            raw=target.parent/"verified-source.json"
            if target.name=="receipt.json" and raw.is_file() and json.loads(raw.read_text())["calculation_type"]=="static":
                raise OSError("injected receipt persistence failure")
            return replace(path,target)
        with patch.object(Path,"replace",fail_receipt):
            result=self.call("archive_batch",directories=["si-pbe-relax","nacl-static"])
        self.assertEqual(result["status"],"partial",result)
        self.assertEqual([item["status"] for item in result["items"]],["saved","write_unverified"])
        restored=self.call("archive_batch_receipt",batch_id=result["batch_id"])
        self.assertEqual(restored["summary"]["unverified"],1)
        retry=self.call("archive_batch_retry",batch_id=result["batch_id"])
        self.assertEqual([item["status"] for item in retry["items"]],["saved","existing"])
        self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],2)

    def test_mixed_pairing_and_convergence_failures_leave_completed_items_visible(self):
        import gzip
        self.copy("si-pbe-relax","good");self.copy("si-pbe-relax","mismatch")
        self.copy("si-pbe-relax","unconverged");self.copy("si-md-1","md")
        fixture=archive_tests.FIXTURES
        (self.workspace/"mismatch"/"OUTCAR").write_bytes(gzip.decompress((fixture/"nacl-static"/"OUTCAR.gz").read_bytes()))
        path=self.workspace/"unconverged"/"OUTCAR"
        path.write_bytes(path.read_bytes().replace(b"aborting loop because EDIFF is reached",b"iteration limit reached"))
        result=self.call("archive_batch",directories=["good","mismatch","unconverged","md"])
        self.assertEqual([item["status"] for item in result["items"]],["saved","source_conflict","not_converged","saved"],result)
        self.assertEqual(result["summary"],{"total":4,"saved":2,"existing":0,"failed":2,"unverified":0,"not_executed":0})
        self.assertEqual(self.call("query",conditions={"formula":"Si"})["matched_count"],2)

    def test_batch_progress_write_failure_returns_recoverable_original_batch_and_stops(self):
        self.copy("nacl-static");self.copy("si-md-1")
        replace=Path.replace
        def fail_progress(path,target):
            target=Path(target)
            if target.name=="batch.json" and json.loads(path.read_text())["items"][0]["status"]=="saved":
                raise OSError("injected batch progress persistence failure")
            return replace(path,target)
        with patch.object(Path,"replace",fail_progress):
            result=self.call("archive_batch",directories=["nacl-static","si-md-1"])
        self.assertEqual(result["status"],"partial",result)
        self.assertEqual([item["status"] for item in result["items"]],["saved","not_executed"])
        self.assertIn("batch_id",result)
        self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],1)
        retry=self.call("archive_batch_retry",batch_id=result["batch_id"])
        self.assertEqual([item["status"] for item in retry["items"]],["saved","saved"])
        self.assertEqual([item["attempt_count"] for item in retry["items"]],[1,1])
        self.assertEqual(self.call("query",conditions={"source_dataset":"local_dft"})["matched_count"],2)

if __name__=="__main__":
    import unittest
    unittest.main()
