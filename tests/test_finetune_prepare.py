"""Prepare and confirm through operations.execute with real scientific files."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from aidb_plugin.operations import execute


class FinetuneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.context = {'session_id': 'finetune', 'workspace': str(self.root)}
        self.runtime = {'aidb_root': os.environ['AIDB_TEST_ROOT'], 'python': os.environ['AIDB_TEST_PYTHON'],
                        'finetune_checkpoint': os.environ['AIDB_TEST_CHECKPOINT'],
                        'finetune_branch': 'Omat24', 'finetune_output_root': str(self.root / 'plans')}
        from ase.db import connect
        with connect(str(self.root / 'ase.db')) as database:
            database.count()
        (self.root / 'sidecar.json').write_text('{"records":{}}')
        self.config = self.root / 'database.json'
        self.config.write_text(json.dumps({'database': {'backend': 'ase_sqlite'}, 'ase_sqlite': {
            'path': str(self.root / 'ase.db'), 'json_sidecar_path': str(self.root / 'sidecar.json'),
            'max_query_keys_per_row': 64}}))
        self.assertEqual(self.call('bind', config_path=str(self.config))['status'], 'bound')

    def call(self, operation, **args):
        return execute(operation, args, self.context, self.runtime)

    def archive(self, fixture, domain='bulk', task=None):
        target = self.root / (task or fixture)
        shutil.copytree(Path(os.environ['AIDB_TASK_FIXTURES']) / fixture, target)
        result = self.call('record_vasp_task', task_snapshot={'source': {'provider': 'test', 'task_id': task or fixture},
            'status': 'succeeded', 'domain': domain, 'result_dir': str(target)})
        self.assertEqual(result['status'], 'saved', result)
        return target

    def prepare(self, **args):
        result = self.call('prepare_finetune', domain='bulk', **args)
        self.assertEqual(result['status'], 'prepared', result)
        return result

    def test_single_element_exports_disjoint_train_and_validation(self):
        self.archive('si-relax')
        plan = self.prepare()
        self.assertEqual(plan['energy_definition'], 'e_fr_energy')
        self.assertEqual(plan['confirmation_state'], 'pending_confirmation')
        config = json.loads(Path(plan['input_json']['path']).read_text())
        train = config['training']['training_data']['systems']
        valid = config['training']['validation_data']['systems']
        self.assertTrue(train and valid)
        self.assertFalse(set(train) & set(valid))
        self.assertTrue(all(not Path(p).is_absolute() for p in train + valid))
        self.assertEqual([f['split'] for f in plan['frames']], ['train', 'train', 'validation'])
        self.assertTrue(any(a['path'].endswith('type.raw') for a in plan['artifacts']))

    def test_unconverged_early_frame_preserves_valid_frames_and_source_indices(self):
        import copy
        import numpy as np
        from xml.etree import ElementTree as ET
        source = self.root / 'partially-converged'
        shutil.copytree(Path(os.environ['AIDB_TASK_FIXTURES']) / 'si-relax', source)
        xml = source / 'vasprun.xml'
        tree = ET.parse(xml)
        calculations = tree.findall('calculation')
        first = calculations[0]
        nelm = int(tree.find(".//parameters//i[@name='NELM']").text)
        while len(first.findall('scstep')) < nelm:
            first.append(copy.deepcopy(first.find('scstep')))
        tree.write(xml, encoding='utf-8', xml_declaration=True)
        archived = self.call('record_vasp_task', task_snapshot={
            'source': {'provider': 'test', 'task_id': 'partially-converged'},
            'status': 'succeeded', 'domain': 'bulk', 'result_dir': str(source)})
        self.assertEqual(archived['status'], 'saved', archived)
        plan = self.prepare()
        self.assertEqual(plan['skipped'], [])
        self.assertEqual([(f['source_frame_index'], f['split']) for f in plan['frames']],
                         [(1, 'train'), (2, 'validation')])
        for frame in plan['frames']:
            step = calculations[frame['source_frame_index']]
            energy = float(step.find("energy/i[@name='e_fr_energy']").text)
            system = Path(plan['working_directory']) / frame['system']
            np.testing.assert_allclose(np.load(system / 'set.000/energy.npy')[frame['export_frame_index']],
                                       energy, atol=1e-8)

    def test_compressed_sources_prepare_and_confirm_with_original_file_fingerprints(self):
        import gzip
        import hashlib
        source = self.root / 'compressed'
        source.mkdir()
        expected_files = []
        for name in ('vasprun.xml', 'OUTCAR'):
            path = source / (name + '.gz')
            path.write_bytes(gzip.compress((Path(os.environ['AIDB_TASK_FIXTURES']) / 'si-relax' / name).read_bytes()))
            expected_files.append({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        archived = self.call('record_vasp_task', task_snapshot={
            'source': {'provider': 'test', 'task_id': 'compressed'},
            'status': 'succeeded', 'domain': 'bulk', 'result_dir': str(source)})
        self.assertEqual(archived['status'], 'saved', archived)
        plan = self.prepare()
        self.assertEqual(plan['skipped'], [])
        self.assertEqual(plan['sources'][0]['files'], expected_files)
        self.assertEqual([frame['source_frame_index'] for frame in plan['frames']], [0, 1, 2])
        confirmed = self.call('confirm_finetune', plan_id=plan['plan_id'])
        self.assertEqual(confirmed['confirmation_state'], 'confirmed', confirmed)
        self.assertEqual(confirmed['sources'][0]['files'], expected_files)
        self.assertEqual(confirmed, self.call('confirm_finetune', plan_id=plan['plan_id']))

    def test_multi_element_free_energy_virial_and_global_type_indices(self):
        import numpy as np
        from xml.etree import ElementTree as ET
        source = self.archive('multi-relax')
        plan = self.prepare(steps=12)
        config = json.loads(Path(plan['input_json']['path']).read_text())
        self.assertEqual(config['training']['numb_steps'], 12)
        type_map = config['model']['type_map']
        self.assertLess(type_map.index('O'), type_map.index('Si'))
        calculations = ET.parse(source / 'vasprun.xml').getroot().findall('calculation')
        for frame in plan['frames']:
            system = Path(plan['working_directory']) / frame['system']
            self.assertEqual((system / 'type_map.raw').read_text().split(), type_map)
            types = np.loadtxt(system / 'type.raw', dtype=int, ndmin=1)
            self.assertEqual(set(types), {type_map.index('Si'), type_map.index('O')})
            step = calculations[frame['source_frame_index']]
            energy = float(step.find("energy/i[@name='e_fr_energy']").text)
            extrapolated = float(step.find("energy/i[@name='e_0_energy']").text)
            self.assertNotEqual(energy, extrapolated)
            i = frame['export_frame_index']
            np.testing.assert_allclose(np.load(system / 'set.000/energy.npy')[i], energy, atol=1e-8)
            cell = np.array([[float(x) for x in row.text.split()] for row in step.findall("structure/crystal/varray[@name='basis']/v")])
            stress = np.array([[float(x) for x in row.text.split()] for row in step.findall("varray[@name='stress']/v")])
            expected = stress * np.linalg.det(cell) / 1602.176621
            self.assertTrue(np.any(expected != 0))
            np.testing.assert_allclose(np.load(system / 'set.000/virial.npy')[i].reshape(3, 3), expected, rtol=1e-6, atol=1e-9)
            force = np.array([[float(x) for x in row.text.split()] for row in step.findall("varray[@name='forces']/v")])
            # The fixture has four Si atoms first, four O atoms second; exported atoms follow global type order.
            np.testing.assert_allclose(np.load(system / 'set.000/force.npy')[i].reshape(-1, 3), force[[4, 5, 6, 7, 0, 1, 2, 3]], atol=1e-8)

    def test_source_missing_or_tampered_is_skipped_without_losing_valid_sources(self):
        self.archive('si-relax')
        missing = self.archive('multi-relax')
        tampered = self.archive('si-relax', task='tampered')
        (missing / 'OUTCAR').unlink()
        with (tampered / 'vasprun.xml').open('ab') as handle:
            handle.write(b'\n')
        plan = self.prepare()
        self.assertEqual(len(plan['sources']), 1)
        self.assertEqual(len(plan['skipped']), 2)
        self.assertTrue(any('source_missing' in s['reason'] for s in plan['skipped']))
        self.assertTrue(any('source_tampered' in s['reason'] for s in plan['skipped']))

    def test_zero_hits_single_frame_and_invalid_branch_do_not_publish_input(self):
        self.assertEqual(self.call('prepare_finetune', domain='bulk')['status'], 'invalid_dataset')
        self.archive('single-frame')
        self.assertEqual(self.call('prepare_finetune', domain='bulk')['status'], 'invalid_dataset')
        self.assertEqual(self.call('prepare_finetune', domain='bulk', branch='absent')['status'], 'invalid_model')
        self.assertFalse(list(self.root.rglob('input.json')))

    def test_uncovered_elements_and_incomplete_architecture_reject_before_input(self):
        import torch
        self.archive('si-relax')
        for params in ({'type_map': ['O'], 'descriptor': {'type': 'dpa3'}, 'fitting_net': {'type': 'ener'}},
                       {'type_map': ['Si'], 'descriptor': {}, 'fitting_net': {'type': 'ener'}}):
            checkpoint = self.root / 'small.pt'
            torch.save({'model': {'_extra_state': {'model_params': {'model_dict': {'test': params}}}}}, checkpoint)
            result = self.call('prepare_finetune', domain='bulk', model=str(checkpoint), branch='test')
            self.assertEqual(result['status'], 'invalid_model', result)
            self.assertFalse(list(self.root.rglob('input.json')))

    def test_confirmation_idempotence_replacement_and_failed_prepare_preserves_latest(self):
        self.archive('si-relax')
        superseded = self.prepare()
        first = self.prepare()
        self.assertEqual(self.call('confirm_finetune', plan_id=superseded['plan_id'])['status'], 'stale_plan')
        self.assertEqual(self.call('prepare_finetune', domain='absent')['status'], 'invalid_dataset')
        confirmed = self.call('confirm_finetune', plan_id=first['plan_id'])
        self.assertEqual(confirmed['confirmation_state'], 'confirmed', confirmed)
        self.assertEqual(confirmed, self.call('confirm_finetune', plan_id=first['plan_id']))
        second = self.prepare(confirm='skip')
        self.assertEqual(second['confirmation_state'], 'skipped')
        self.assertEqual(self.call('confirm_finetune', plan_id=first['plan_id'])['status'], 'stale_plan')
        self.assertEqual(self.call('confirm_finetune', plan_id=second['plan_id'])['confirmation_state'], 'confirmed')

    def test_session_workspace_and_binding_isolation(self):
        self.archive('si-relax')
        plan = self.prepare()
        other = {**self.context, 'session_id': 'other'}
        self.assertEqual(execute('confirm_finetune', {'plan_id': plan['plan_id']}, other, self.runtime)['status'], 'stale_plan')
        with tempfile.TemporaryDirectory() as workspace:
            self.assertEqual(execute('confirm_finetune', {'plan_id': plan['plan_id']},
                {**self.context, 'workspace': workspace}, self.runtime)['status'], 'stale_plan')
        self.call('bind', config_path=str(self.config))
        self.assertEqual(self.call('confirm_finetune', plan_id=plan['plan_id'])['status'], 'stale_binding')

    def test_locked_data_input_and_checkpoint_tampering_rejected_even_after_confirmation(self):
        self.archive('si-relax')
        checkpoint = self.root / 'copy.pt'
        shutil.copyfile(self.runtime['finetune_checkpoint'], checkpoint)
        for artifact in ('type.raw', 'type_map.raw', 'energy.npy', 'input', 'checkpoint', 'extra'):
            plan = self.prepare(model=str(checkpoint))
            self.assertEqual(self.call('confirm_finetune', plan_id=plan['plan_id'])['confirmation_state'], 'confirmed')
            if artifact == 'checkpoint':
                target = checkpoint
            elif artifact == 'input':
                target = Path(plan['input_json']['path'])
            elif artifact == 'extra':
                target = Path(plan['working_directory']) / 'data/extra.npy'
                target.touch()
            else:
                target = Path(next(a['path'] for a in plan['artifacts'] if a['path'].endswith(artifact)))
            original = target.read_bytes()
            target.write_bytes(original + b'changed')
            result = self.call('confirm_finetune', plan_id=plan['plan_id'])
            self.assertEqual(result['status'], 'artifact_tampered', result)
            target.write_bytes(original)

    def test_precise_domain_filters_and_forged_host_parameters(self):
        self.archive('si-relax')
        self.archive('multi-relax', domain='bulk-other')
        self.prepare(filter={'elements': ['Si'], 'formulas': ['Si2'], 'functional': 'PBE', 'allow_dft_u': False})
        self.assertEqual(self.call('prepare_finetune', domain='bulk', filter={'tags': ['absent']})['status'], 'invalid_dataset')
        for field in ('session_id', 'workspace', 'binding_id', 'logical_namespace'):
            self.assertEqual(self.call('prepare_finetune', domain='bulk', **{field: 'forged'})['status'], 'needs_clarification')
            self.assertEqual(self.call('prepare_finetune', domain='bulk', filter={field: 'forged'})['status'], 'needs_clarification')


if __name__ == '__main__':
    unittest.main()
