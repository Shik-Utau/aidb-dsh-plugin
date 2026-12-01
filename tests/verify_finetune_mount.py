"""Verify the existing test overlay startup without changing its fixtures or configuration."""
import json
from pathlib import Path
import re
import sys

raw = Path(sys.argv[1]).read_text()
registry = json.loads(next(line.split(' ', 1)[1] for line in raw.splitlines()
                           if line.startswith('AIDB_TEST_REGISTRY ')))
assert 'aidb_record_vasp_task' in registry['tools'], registry
assert {'aidb_prepare_finetune', 'aidb_confirm_finetune'} <= set(registry['tools']), registry
assert len(registry['tools']) == 12, registry
assert sorted(registry['skills']) == ['ai-ready-db', 'aidb-test-adapter'], registry
Path(sys.argv[2]).write_text(re.sub(r'\?token=\S+', '?token=<redacted>', raw))
started = 'dsh web: http://127.0.0.1:' in raw
print(json.dumps({'status': 'passed' if started else 'blocked', 'profile': 'web',
                  'registration': 'passed', 'http_started': started, **registry}, ensure_ascii=False))
if not started:
    raise SystemExit(1)
