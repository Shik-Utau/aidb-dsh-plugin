"""Prepare immutable DPA datasets and confirm their bytes without running training."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
from tempfile import NamedTemporaryFile
from uuid import uuid4
from xml.etree import ElementTree as ET
import gzip

from .service import AIDBError, _save
from .vasp_archive import file_digest


def _reject(message, status='invalid_dataset'):
    raise AIDBError(message, status)


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _artifact(path):
    return {'path': str(path), 'sha256': file_digest(path)}


def _source_files(record):
    meta = record.get('source_metadata') or {}
    files = []
    for field, name in (('vasprun_xml', 'vasprun.xml'), ('outcar', 'OUTCAR')):
        path = Path(meta.get(field) or '')
        expected = (meta.get('sha256') or {}).get(name)
        if not path.is_file():
            _reject('source_missing: ' + name)
        if not expected or file_digest(path) != expected:
            _reject('source_tampered: ' + name)
        files.append({'path': str(path), 'sha256': expected})
    return files


def _frames(xml):
    """Keep electronically converged, finite ionic frames with positive volume."""
    import dpdata
    import numpy as np
    opener = gzip.open if xml.suffix == '.gz' else open
    with opener(xml, 'rb') as handle:
        tree = ET.parse(handle)
    nelm = tree.find(".//parameters//i[@name='NELM']")
    if nelm is None:
        _reject('Missing electronic iteration limit NELM')
    calculations = tree.findall('calculation')
    if xml.suffix == '.gz':
        with NamedTemporaryFile(suffix='.xml') as temporary:
            with gzip.open(xml, 'rb') as handle:
                shutil.copyfileobj(handle, temporary)
            temporary.flush()
            system = dpdata.LabeledSystem(temporary.name, fmt='vasp/xml', convergence_check=False)
    else:
        system = dpdata.LabeledSystem(str(xml), fmt='vasp/xml', convergence_check=False)
    if len(system) != len(calculations):
        _reject('XML and dpdata ionic frame counts differ')
    accepted = []
    for index, calculation in enumerate(calculations):
        if not 0 < len(calculation.findall('scstep')) < int(nelm.text):
            continue
        frame = system.sub_system([index])
        n = frame.get_natoms()
        expected = {'cells': (1, 3, 3), 'coords': (1, n, 3), 'energies': (1,),
                    'forces': (1, n, 3)}
        if 'virials' in frame.data:
            expected['virials'] = (1, 3, 3)
        if any(np.asarray(frame.data[key]).shape != dims or not np.isfinite(frame.data[key]).all()
               for key, dims in expected.items()):
            continue
        if np.linalg.det(frame.data['cells'][0]) <= 0:
            continue
        accepted.append((index, frame))
    return accepted


def prepare_finetune(service, args, runtime):
    """Resolve defaults, verify sources, export disjoint systems, then publish one plan."""
    if (not isinstance(args, dict) or set(args) - {'domain', 'filter', 'model', 'branch', 'steps', 'confirm'}
            or not isinstance(args.get('domain'), str) or not args['domain'].strip()):
        _reject('Provide domain and supported preparation parameters only', 'needs_clarification')
    filters = args.get('filter', {})
    if not isinstance(filters, dict) or set(filters) - {'elements', 'formulas', 'functional', 'allow_dft_u', 'tags'}:
        _reject('Unsupported finetune filter', 'needs_clarification')
    steps = args.get('steps', 10000)
    if type(steps) is not int or steps <= 0 or args.get('confirm') not in (None, 'skip'):
        _reject('steps must be positive; confirm may only be skip', 'needs_clarification')
    model = args.get('model', runtime.get('finetune_checkpoint'))
    branch = args.get('branch', runtime.get('finetune_branch'))
    output = runtime.get('finetune_output_root', str(service.root / 'finetune-data'))
    if not isinstance(model, str) or not model or not isinstance(branch, str) or not branch:
        _reject('Configure finetune_checkpoint and finetune_branch', 'needs_configuration')
    checkpoint = Path(model).expanduser().resolve(strict=True)
    output = Path(output).expanduser().resolve()
    extractor_path = Path(runtime['aidb_root']) / 'skills/dpa-fine-tuning/scripts/utils/config_extractor.py'
    spec = importlib.util.spec_from_file_location('aidb_finetune_extractor', extractor_path)
    extractor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(extractor)
    with service.binding_guard():
        binding = service.binding()
        checkpoint_hash = file_digest(checkpoint)
        try:
            params = extractor.extract_model_params(checkpoint, branch)
        except (KeyError, ValueError) as exc:
            _reject('Invalid checkpoint branch: ' + str(exc), 'invalid_model')
        type_map = params.get('type_map')
        if (not isinstance(type_map, list) or not type_map or len(set(type_map)) != len(type_map)
                or any(not isinstance(el, str) or not el for el in type_map)
                or any(not isinstance(params.get(key), dict) or not params[key].get('type')
                       for key in ('descriptor', 'fitting_net'))):
            _reject('Checkpoint requires valid descriptor, fitting_net and type_map', 'invalid_model')
        result = service.query({'functional': 'PBE', 'allow_dft_u': False, **filters, 'domain': args['domain']},
                               deduplicate=False)
        groups, sources, skipped = {}, [], []
        seen = set()
        for record in result['records']:
            identity = {'record_id': record['record_id'], 'task_id': (record.get('source_metadata') or {}).get('task_id')}
            try:
                files = _source_files(record)
                key = tuple(f['sha256'] for f in files)
                if key in seen:
                    skipped.append({**identity, 'reason': 'duplicate_source'})
                    continue
                frames = _frames(Path(files[0]['path']))
                if not frames:
                    _reject('No converged finite ionic frames')
                if files != _source_files(record):
                    _reject('source_tampered: files changed during extraction')
            except (AIDBError, OSError, ValueError, RuntimeError, IndexError, AssertionError, ET.ParseError) as exc:
                skipped.append({**identity, 'reason': str(exc)})
                continue
            seen.add(key)
            sources.append({**identity, 'files': files})
            for index, frame in frames:
                elements = {el for el, count in zip(frame.data['atom_names'], frame.data['atom_numbs']) if count}
                if not elements.issubset(type_map):
                    _reject('model.type_map does not cover exported elements', 'invalid_model')
                frame.sort_atom_names(type_map=type_map)
                formula = frame.formula
                groups.setdefault(formula, []).append((frame, {**identity, 'source_frame_index': index}))
        if not groups or any(len(frames) < 2 for frames in groups.values()):
            raise AIDBError('No usable formula groups, or a group has fewer than two frames; skipped=' + json.dumps(skipped), 'invalid_dataset')
        plan_id = uuid4().hex
        folder = output / plan_id
        folder.mkdir(parents=True, exist_ok=False)
        train, valid, exported = [], [], []
        import numpy as np
        for number, (formula, frames) in enumerate(sorted(groups.items())):
            cut = len(frames) - max(1, len(frames) // 5)
            for split, subset in (('train', frames[:cut]), ('validation', frames[cut:])):
                relative = f'data/{number}/{split}'
                system = subset[0][0].copy()
                for frame, _ in subset[1:]:
                    system.append(frame)
                destination = folder / relative
                system.to_deepmd_npy(str(destination))
                actual_map = (destination / 'type_map.raw').read_text().split()
                actual_types = np.loadtxt(destination / 'type.raw', dtype=int, ndmin=1)
                if actual_map != type_map or not np.array_equal(actual_types, system.data['atom_types']):
                    _reject('Exported type indices differ from model.type_map')
                (train if split == 'train' else valid).append(relative)
                exported.extend({**origin, 'formula': formula, 'split': split, 'system': relative,
                                 'export_frame_index': i} for i, (_, origin) in enumerate(subset))
        config = extractor.build_input_json(checkpoint, branch, train, valid, steps=steps)
        _save(folder / 'input.json', config)
        if file_digest(checkpoint) != checkpoint_hash:
            _reject('Checkpoint changed during preparation', 'artifact_tampered')
        service.binding(binding['binding_id'])
        plan = {'status': 'prepared', 'plan_id': plan_id, 'session_id': service.session_id,
                'workspace': str(service.workspace), 'binding_id': binding['binding_id'],
                'config_sha256': binding['config_sha256'], 'configuration_sha256': _fingerprint({'args': args, 'runtime': runtime}),
                'matched': [{'record_id': r['record_id'], 'task_id': (r.get('source_metadata') or {}).get('task_id')}
                            for r in result['records']], 'skipped': skipped, 'sources': sources, 'frames': exported,
                'artifacts': [_artifact(p) for p in sorted((folder / 'data').rglob('*')) if p.is_file()],
                'checkpoint': {'path': str(checkpoint), 'sha256': checkpoint_hash},
                'input_json': _artifact(folder / 'input.json'), 'energy_definition': 'e_fr_energy',
                'force_unit': 'eV/Angstrom', 'virial_definition': '+sigma_VASP * V = -sigma_tensile * V (eV)',
                'working_directory': str(folder),
                'command': shlex.join(['dp', '--pt', 'train', 'input.json', '--finetune',
                                       os.path.relpath(checkpoint, folder), '--model-branch', branch]),
                'confirmation_state': 'skipped' if args.get('confirm') == 'skip' else 'pending_confirmation'}
        path = service.root / 'finetune-plans' / (plan_id + '.json')
        _save(path, plan)
        _save(service.root / 'finetune-latest.json', {'plan_id': plan_id, 'sha256': file_digest(path),
                                                    'confirmation_state': plan['confirmation_state']})
        return plan


def confirm_finetune(service, args):
    """Confirm only the newest owned plan with its complete locked artifact inventory."""
    if not isinstance(args, dict) or set(args) != {'plan_id'} or not isinstance(args['plan_id'], str) or not re.fullmatch(r'[a-f0-9]{32}', args['plan_id']):
        _reject('Provide one valid plan_id', 'stale_plan')
    with service.binding_guard():
        path = service.root / 'finetune-plans' / (args['plan_id'] + '.json')
        if not path.is_file():
            _reject('Plan does not belong to this session and workspace', 'stale_plan')
        plan = json.loads(path.read_text())
        service.binding(plan['binding_id'])
        latest = json.loads((service.root / 'finetune-latest.json').read_text())
        if latest['plan_id'] != args['plan_id']:
            _reject('A newer preparation replaced this plan', 'stale_plan')
        if file_digest(path) != latest['sha256']:
            _reject('Plan manifest changed', 'artifact_tampered')
        if plan['session_id'] != service.session_id or plan['workspace'] != str(service.workspace):
            _reject('Plan owner differs', 'stale_plan')
        for artifact in [plan['input_json'], plan['checkpoint'], *plan['artifacts']]:
            candidate = Path(artifact['path'])
            if not candidate.is_file() or file_digest(candidate) != artifact['sha256']:
                _reject('Locked artifact missing or changed: ' + str(candidate), 'artifact_tampered')
        expected = {a['path'] for a in plan['artifacts']}
        actual = {str(p) for p in (Path(plan['working_directory']) / 'data').rglob('*') if p.is_file()}
        if actual != expected:
            _reject('Exported file inventory changed', 'artifact_tampered')
        plan['confirmation_state'] = 'confirmed'
        # The manifest stays immutable; one atomic record owns confirmation state.
        _save(service.root / 'finetune-latest.json', {**latest, 'confirmation_state': 'confirmed'})
        return plan
