"""Isolated synthetic export demo; no calculation or production library."""
import os,sys,subprocess
from pathlib import Path
subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('create_demo_db.py')),sys.argv[1]],check=True)
sys.path.insert(0,os.environ['AIDB_TEST_ROOT'])
from ai_ready_db.config import load_config
from ai_ready_db.ai_ready_db_Renaissance.local.local_workspace import LocalASEWorkspace
root=Path(sys.argv[1]);config=load_config(root/'db.yaml')
config['ase_sqlite'].update(path=str(root/'db.db'),json_sidecar_path=str(root/'sidecar.json'))
db=LocalASEWorkspace(config);record=db.get_record('original')
record.source_metadata['vasp_facts']['labels']={'energy_definition':'e_0_energy','energy_unit':'eV/cell','force_unit':'eV/Angstrom'}
db.write_record(record,'fine_tune_working','local_calculation','local_only')
