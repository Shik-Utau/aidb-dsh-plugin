"""Verify the existing test overlay startup without changing its fixtures or configuration."""
import json
from pathlib import Path
import re
import sys

raw = Path(sys.argv[1]).read_text()
registry = json.loads(next(line.split(' ', 1)[1] for line in raw.splitlines()
                           if line.startswith('AIDB_TEST_REGISTRY ')))
assert 'aidb_record_vasp_task' in registry['tools'], registry
assert len(registry['tools']) == 10, registry
assert sorted(registry['skills']) == ['ai-ready-db', 'aidb-test-adapter'], registry
assert 'dsh web: http://127.0.0.1:' in raw
Path(sys.argv[2]).write_text(re.sub(r'\?token=\S+', '?token=<redacted>', raw))
print(json.dumps({'status': 'passed', 'profile': 'web', **registry}, ensure_ascii=False))
