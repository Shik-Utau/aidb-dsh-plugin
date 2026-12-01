"""Task snapshots through the public operation seam and real temporary ASE storage."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from aidb_plugin.operations import execute


class TaskArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.context = {"session_id": "task-session", "workspace": str(self.root)}
        self.runtime = {"aidb_root": os.environ["AIDB_TEST_ROOT"], "python": os.environ["AIDB_TEST_PYTHON"]}
        from ase.db import connect
        with connect(str(self.root / 'ase.db')) as database:
            database.count()
        (self.root / 'sidecar.json').write_text('{"records":{}}')
        self.config = self.root / "database.json"
        self.config.write_text(json.dumps({"database": {"backend": "ase_sqlite"}, "ase_sqlite": {
            "path": str(self.root / "ase.db"), "json_sidecar_path": str(self.root / "sidecar.json"),
            "max_query_keys_per_row": 64}}))
        self.assertEqual(self.call("bind", config_path=str(self.config))["status"], "bound")
        fixtures = Path(os.environ["AIDB_TASK_FIXTURES"])
        shutil.copytree(fixtures / "si-relax", self.root / "run")

    def call(self, operation, **args):
        return execute(operation, args, self.context, self.runtime)

    def snapshot(self, **fields):
        return self.call("record_vasp_task", task_snapshot={
            "source": {"provider": "test", "task_id": "task-1"}, **fields})

    def test_pending_success_repeat_and_domain_query(self):
        self.assertEqual(self.snapshot(status="pending", domain="catalysis")["reason"], "pending")
        saved = self.snapshot(status="succeeded", result_dir="run")
        self.assertEqual(saved["status"], "saved", saved)
        self.assertTrue(saved["readback_verified"])
        self.assertTrue(saved["archived"])
        repeated = self.snapshot(status="succeeded", result_dir="run")
        self.assertEqual(repeated["status"], "existing", repeated)
        self.assertEqual(repeated["record_id"], saved["record_id"])
        found = self.call("query", conditions={"domain": "catalysis", "functional": "PBE", "limit": 1})
        self.assertEqual(found["matched_count"], 1, found)
        detail = self.call("detail", record_id=saved["record_id"])
        page = self.call("result", result_id=detail["result_id"])
        record = page["records"][0]
        self.assertEqual(record["source_id"], "test:task-1")
        self.assertEqual(record["energy"], -43.38227814)
        metadata = record["source_metadata"]
        self.assertEqual(metadata["task_id"], "task-1")
        self.assertEqual(metadata["domain"], "catalysis")
        self.assertEqual(Path(metadata["vasprun_xml"]), self.root / "run/vasprun.xml")
        self.assertEqual(set(metadata["sha256"]), {"vasprun.xml", "OUTCAR"})

    def test_same_task_copied_outputs_are_existing_but_changed_outputs_conflict(self):
        saved = self.snapshot(status="succeeded", domain="bulk", result_dir="run")
        self.assertEqual(saved["status"], "saved", saved)
        shutil.copytree(self.root / "run", self.root / "copy")
        repeated = self.snapshot(status="succeeded", domain="bulk", result_dir="copy")
        self.assertEqual(repeated["status"], "existing", repeated)
        shutil.copytree(Path(os.environ["AIDB_TASK_FIXTURES"]) / "changed", self.root / "changed")
        conflict = self.snapshot(status="succeeded", result_dir="changed")
        self.assertEqual(conflict["status"], "source_conflict", conflict)
        self.assertEqual(self.call("query", conditions={"source_id": "test:task-1"})["matched_count"], 1)

    def test_first_snapshot_locks_domain_and_binding_before_success(self):
        self.snapshot(status="pending", domain="first")
        self.assertEqual(self.snapshot(status="succeeded", domain="second", result_dir="run")["status"], "metadata_conflict")
        self.call("bind", config_path=str(self.config))
        self.assertEqual(self.snapshot(status="succeeded", domain="first", result_dir="run")["status"], "stale_binding")

    def test_direct_success_needs_domain_and_locks_metadata(self):
        self.assertEqual(self.snapshot(status="succeeded", result_dir="run")["status"], "needs_clarification")
        self.assertEqual(self.snapshot(status="succeeded", domain="direct", result_dir="run")["status"], "saved")
        self.assertEqual(self.snapshot(status="succeeded", domain="other", result_dir="run")["status"], "metadata_conflict")
        self.call("bind", config_path=str(self.config))
        self.assertEqual(self.snapshot(status="succeeded", result_dir="run")["status"], "stale_binding")

    def test_domain_can_be_supplied_after_domainless_pending_but_never_changed(self):
        self.assertEqual(self.snapshot(status='pending'), {'archived': False, 'reason': 'pending'})
        self.assertEqual(self.snapshot(status='running', domain='late')['reason'], 'running')
        self.assertEqual(self.snapshot(status='running', domain='other')['status'], 'metadata_conflict')
        saved = self.snapshot(status='succeeded', result_dir='run')
        self.assertEqual(saved['status'], 'saved', saved)
        self.assertEqual(self.call('query', conditions={'domain': 'late'})['matched_count'], 1)

    def test_domainless_success_after_pending_never_archives_and_can_be_retried(self):
        self.snapshot(status='pending')
        rejected = self.snapshot(status='succeeded', result_dir='run')
        self.assertEqual(rejected['status'], 'needs_clarification', rejected)
        self.assertEqual(self.call('query', conditions={'formula': 'Si'})['matched_count'], 0)
        saved = self.snapshot(status='succeeded', domain='late', result_dir='run')
        self.assertEqual(saved['status'], 'saved', saved)

    def test_domainless_first_snapshot_still_locks_binding(self):
        self.snapshot(status='pending')
        self.call('bind', config_path=str(self.config))
        self.assertEqual(self.snapshot(status='succeeded', domain='late', result_dir='run')['status'], 'stale_binding')
        self.assertEqual(self.call('query', conditions={'formula': 'Si'})['matched_count'], 0)

    def test_each_non_success_state_locks_only_the_first_nonempty_domain(self):
        for status in ('pending', 'running', 'failed', 'cancelled', 'unknown'):
            with self.subTest(status=status):
                source = {'provider': 'test', 'task_id': status}
                self.assertEqual(self.snapshot(source=source, status=status), {'archived': False, 'reason': status})
                for invalid in ('', '   '):
                    self.assertEqual(self.snapshot(source=source, status=status, domain=invalid)['status'], 'needs_clarification')
                self.assertEqual(self.snapshot(source=source, status=status, domain='first')['reason'], status)
                self.assertEqual(self.snapshot(source=source, status=status, domain='second')['status'], 'metadata_conflict')
        self.assertEqual(self.call('query', conditions={'formula': 'Si'})['matched_count'], 0)

    def test_legacy_script_insert_normalizes_with_the_selected_upstream(self):
        script = Path(__file__).resolve().parents[1] / 'skills/ai-ready-db/scripts/aidb_ops.py'
        proc = subprocess.run([self.runtime['python'], '-B', str(script), '--config', str(self.config),
            '--workspace', str(self.root), 'insert', '--calculation-dir', str(self.root / 'run'),
            '--source-id', 'legacy-insert'], text=True, capture_output=True, timeout=30,
            env={**os.environ, 'PYTHONPATH': self.runtime['aidb_root'], '_AIDB_OPS_RUNTIME': '1'})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        receipt = json.loads(proc.stdout)
        self.assertEqual(receipt['status'], 'insert_complete', receipt)
        self.assertTrue(receipt['readback_verified'])
        detail = self.call('detail', record_id=receipt['record_id'])
        record = self.call('result', result_id=detail['result_id'])['records'][0]
        self.assertEqual(record['energy'], -43.38227814)
        self.assertEqual(self.call('query', conditions={'source_id': 'legacy-insert', 'has_hubbard_u': False})['matched_count'], 1)
        self.assertIsNone(record['hubbard_u'])

    def test_non_success_states_never_touch_the_database(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir() if p.suffix in ('.db', '.json')}
        for status in ('pending', 'running', 'failed', 'cancelled', 'unknown'):
            self.assertEqual(self.snapshot(status=status, domain="bulk", result_dir="does-not-exist"),
                             {"archived": False, "reason": status})
        after = {p.name: p.read_bytes() for p in self.root.iterdir() if p.suffix in ('.db', '.json')}
        self.assertEqual(before, after)

    def test_missing_and_invalid_pairs_allow_safe_replay(self):
        missing = self.snapshot(status="succeeded", domain="bulk", result_dir="missing")
        self.assertFalse(missing["archived"])
        self.assertEqual(missing["reason"], "invalid_output")
        for fixture in ('mismatched',):
            source = Path(os.environ["AIDB_TASK_FIXTURES"]) / fixture
            shutil.copytree(source, self.root / fixture)
            result = self.snapshot(status="succeeded", result_dir=fixture)
            self.assertFalse(result["archived"], result)
        self.assertEqual(self.snapshot(status="succeeded", result_dir="run")["status"], "saved")

    def test_truncated_and_unconverged_outputs_do_not_archive(self):
        for scenario in ('xml', 'outcar', 'electronic', 'ionic'):
            shutil.copytree(self.root / 'run', self.root / scenario)
            xml, outcar = self.root / scenario / 'vasprun.xml', self.root / scenario / 'OUTCAR'
            if scenario == 'xml':
                xml.write_bytes(xml.read_bytes()[:-3000])
            elif scenario == 'outcar':
                outcar.write_bytes(outcar.read_bytes()[:-3000])
            elif scenario == 'electronic':
                outcar.write_bytes(outcar.read_bytes().replace(b'aborting loop because EDIFF is reached', b'iteration limit reached'))
            else:
                outcar.write_bytes(outcar.read_bytes().replace(b'reached required accuracy - stopping structural energy minimisation', b'ionic convergence not reached'))
            result = self.snapshot(status='succeeded', domain='bulk', result_dir=scenario)
            self.assertFalse(result['archived'], result)
            self.assertEqual(result['status'], 'invalid_output' if scenario in ('xml', 'outcar') else 'not_converged', result)
        self.assertEqual(self.call('query', conditions={'domain': 'bulk'})['matched_count'], 0)

    def test_multi_element_labels_and_pbe_potential_header(self):
        shutil.copytree(Path(os.environ['AIDB_TASK_FIXTURES']) / 'multi-relax', self.root / 'multi')
        saved = self.snapshot(status='succeeded', domain='multi', result_dir='multi')
        self.assertEqual(saved['status'], 'saved', saved)
        detail = self.call('detail', record_id=saved['record_id'])
        record = self.call('result', result_id=detail['result_id'])['records'][0]
        self.assertEqual(record['functional'], 'PBE')
        self.assertNotIn('logical_namespace', record['source_metadata'])
        self.assertEqual(record['source_metadata']['vasp_facts']['labels']['energy_definition'], 'e_0_energy')
        self.assertEqual(record['stress_convention'], 'tensile_positive')
        self.assertTrue(any(value != 0 for row in record['stress'] for value in row))

    def test_manual_and_task_identities_coexist_in_either_order(self):
        manual = self.call("archive", directory="run")
        auto = self.snapshot(status="succeeded", domain="bulk", result_dir="run")
        self.assertEqual((manual["status"], auto["status"]), ("saved", "saved"), (manual, auto))
        self.assertNotEqual(manual["record_id"], auto["record_id"])
        self.assertEqual(self.call("archive", directory="run")["status"], "existing")
        second = self.call("record_vasp_task", task_snapshot={"source": {"provider": "other", "task_id": "task-1"},
            "status": "succeeded", "domain": "another", "result_dir": "run"})
        self.assertEqual(second["status"], "saved", second)
        self.assertEqual(self.call("query", conditions={"formula": "Si"}, deduplicate=False)["matched_count"], 3)
        selected = self.call("query", conditions={"domain": "another", "limit": 1, "elements": ["Si"],
            "formulas": ["Si2"], "functional": "PBE", "allow_dft_u": False})
        self.assertEqual(selected["matched_count"], 1, selected)
        self.assertEqual(self.call("query", conditions={"domain": "absent", "limit": 1})["matched_count"], 0)
        self.assertEqual(self.call("query", conditions={"tags": ["absent"]})["matched_count"], 0)

    def test_model_cannot_supply_host_identity_or_namespace(self):
        for field in ('session_id', 'workspace', 'binding_id', 'logical_namespace'):
            result = self.snapshot(status="pending", domain="bulk", **{field: "forged"})
            self.assertEqual(result["status"], "needs_clarification", result)
        result = self.call("query", conditions={"logical_namespace": "bulk_base_pbe"})
        self.assertEqual(result["status"], "unsupported")

    def test_outputs_replaced_after_parsing_are_rejected_before_writing(self):
        from aidb_plugin.vasp_archive import parse_vasp_result

        def replace_after_parse(folder):
            raw = parse_vasp_result(folder)
            outcar = folder / 'OUTCAR'
            outcar.write_bytes(outcar.read_bytes() + b'\n')
            return raw

        with patch('aidb_plugin.archive.parse_vasp_result', side_effect=replace_after_parse):
            result = self.snapshot(status='succeeded', domain='bulk', result_dir='run')
        self.assertFalse(result['archived'], result)
        self.assertEqual(result['status'], 'source_conflict', result)
        self.assertEqual(self.call('query', conditions={'domain': 'bulk'})['matched_count'], 0)


if __name__ == "__main__":
    unittest.main()
