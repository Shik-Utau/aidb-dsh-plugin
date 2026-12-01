"""Preflight failures must precede all session/storage writes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from aidb_plugin.operations import execute

class PreflightTests(unittest.TestCase):
    def test_missing_base_dependency_is_structured_and_has_zero_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime={'python':os.environ['AIDB_TEST_PYTHON'],'aidb_root':os.environ['AIDB_TEST_ROOT']}
            with patch('importlib.import_module',side_effect=ImportError('absent scientific dependency')):
                value=execute('query',{'conditions':{}},{'session_id':'preflight','workspace':folder},runtime)
            self.assertEqual(value['status'],'needs_configuration',value)
            self.assertEqual(value['capability'],'base')
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_corrupt_runtime_is_structured_before_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch('importlib.import_module',side_effect=SyntaxError('corrupt bundled module')):
                value=execute('query',{}, {'session_id':'corrupt','workspace':folder},
                    {'python':os.environ['AIDB_TEST_PYTHON'],'aidb_root':os.environ['AIDB_TEST_ROOT']})
            self.assertEqual(value['status'],'needs_configuration',value)
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_missing_finetune_configuration_has_zero_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            value=execute('prepare_finetune',{'domain':'test'},{'session_id':'preflight','workspace':folder},
                {'python':os.environ['AIDB_TEST_PYTHON'],'aidb_root':os.environ['AIDB_TEST_ROOT']})
            self.assertEqual(value['status'],'needs_configuration',value)
            self.assertEqual(value['capability'],'finetune')
            self.assertEqual(list(Path(folder).iterdir()),[])

    def test_wire_missing_science_never_emits_traceback(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run(['/usr/bin/python3','-B',str(root/'scripts/operate.py')],input=json.dumps({
            'operation':'query','args':{},'trusted_context':{'session_id':'wire','workspace':str(root)},
            'runtime':{'python':'/usr/bin/python3','aidb_root':os.environ['AIDB_TEST_ROOT']}}),text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'],'needs_configuration')
