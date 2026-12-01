#!/usr/bin/env python3
"""Deterministically package the prebuilt portable plugin, without scientific wheels."""
import argparse
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tarfile
from package import ROOT, FIXED, runtime_bytes, aidb_source, AIDB_SOURCE_REVISION, DEVELOPER_PATH


def package(destination, checkout):
    """Export the fixed patched source and closed allowlist; refuse development payloads."""
    payload={name:runtime_bytes(name) for name in FIXED}
    for source in sorted((ROOT/'python/aidb_plugin').glob('*.py')):
        name=source.relative_to(ROOT).as_posix()
        payload[name]=runtime_bytes(name)
    payload['README.md']=runtime_bytes('release/README.md')
    payload['requirements-science.lock']=runtime_bytes('release/requirements-science.lock')
    metadata=json.loads(runtime_bytes('package.json'))
    metadata.pop('scripts',None)
    metadata.pop('private',None)
    payload['package.json']=(json.dumps(metadata,indent=2)+'\n').encode()
    payload.update(aidb_source(checkout))
    provenance=json.loads(runtime_bytes('docs/source-fingerprints.json'))
    provenance['portable_runtime']={'aidb_revision':AIDB_SOURCE_REVISION,'patches':['Pass has_hubbard_u to generate_record_id'],
        'platform':'linux-x86_64','python_abi':'cp312','scientific_dependencies':'requirements-science.lock'}
    payload['PROVENANCE.json']=(json.dumps(provenance,indent=2,sort_keys=True)+'\n').encode()
    if not payload['lib/client.js'].lstrip().startswith(b'window.__ModuleLoader__.load'):
        raise ValueError('Build the official ModuleLoader client first')
    for name,data in payload.items():
        if name.endswith('.map') or 'sourceMappingURL'.encode() in data or DEVELOPER_PATH.search(data):
            raise ValueError('Development payload: '+name)
    payload['PAYLOAD.sha256.json']=(json.dumps({name:hashlib.sha256(data).hexdigest() for name,data in sorted(payload.items())},indent=2,sort_keys=True)+'\n').encode()
    target=Path(destination).absolute()
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as stream:
        with gzip.GzipFile(filename='',fileobj=stream,mode='wb',mtime=0) as compressed:
            with tarfile.open(fileobj=compressed,mode='w') as archive:
                for name,data in sorted(payload.items()):
                    entry=tarfile.TarInfo('package/'+name)
                    entry.size=len(data);entry.mode=0o644;entry.mtime=0
                    archive.addfile(entry,BytesIO(data))
    print(json.dumps({'file':str(target),'bytes':target.stat().st_size,'files':len(payload),'sha256':hashlib.sha256(target.read_bytes()).hexdigest()}))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination')
    parser.add_argument('--aidb-source',required=True)
    options=parser.parse_args()
    package(options.destination,options.aidb_source)
