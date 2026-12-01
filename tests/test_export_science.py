"""Known scientific literals and existing VASP outputs seed isolated records, then public export reads them."""
import base64
from io import StringIO
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import numpy as np
from ase.io import read
from pymatgen.core import Lattice, Structure
from aidb_plugin.operations import execute
sys.path.insert(0,os.environ['AIDB_TEST_ROOT'])
from ai_ready_db.config import load_config
from ai_ready_db.core.normalization import normalize_json_record
from ai_ready_db.ai_ready_db_Renaissance.local.local_workspace import LocalASEWorkspace

class ScientificExportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.config=self.root/'db.yaml';self.config.write_text('ase_sqlite: {path: db.db, json_sidecar_path: sidecar.json}\n')
        config=load_config(self.config);config['ase_sqlite'].update(path=str(self.root/'db.db'),json_sidecar_path=str(self.root/'sidecar.json'))
        self.db=LocalASEWorkspace(config)
        self.runtime={'aidb_root':os.environ['AIDB_TEST_ROOT'],'python':os.environ['AIDB_TEST_PYTHON']}
        self.context={'session_id':self.id(),'workspace':str(self.root)}
        self.assertEqual(execute('bind',{'config_path':str(self.config)},self.context,self.runtime)['status'],'bound')
    def tearDown(self):self.temp.cleanup()
    def store(self,raw,name,stored_updates=None):
        record=normalize_json_record(raw,'export_fixture');record.record_id=name
        for key,value in (stored_updates or {}).items():setattr(record,key,value)
        self.db.write_record(record,'fine_tune_working','local_calculation','local_only')
    def download(self,receipt,fmt):
        item=next(f for f in receipt['files'] if f['format']==fmt);offset=0;content=b''
        while True:
            chunk=execute('export_file',{'export_id':receipt['export_id'],'record_id':receipt['record_id'],'file_id':item['file_id'],'offset':offset},self.context,self.runtime)
            self.assertEqual(chunk['status'],'complete',chunk);content+=base64.b64decode(chunk['base64'])
            if chunk['next_offset'] is None:break
            offset=chunk['next_offset']
        self.assertEqual(len(content),item['bytes'])
        return content.decode()
    def test_nonorthogonal_order_coordinates_energy_and_optional_tensor_evidence(self):
        raw={'source_id':'synthetic-nonorthogonal','structure':Structure(Lattice([[3,0,0],[1,4,0],[0,0,5]],pbc=(True,False,True)),['Na','Cl','Na'],[[0,0,0],[.25,.5,.25],[.75,.5,.25]]).as_dict(),
             'frame_index':4,'energy':-8.25,'forces':[[.1,0,0],[0,.2,0],[-.1,-.2,0]],
             'stress':[[.1,0,0],[0,.2,0],[0,0,.3]],'stress_unit':'eV/Angstrom^3','stress_convention':'tensile_positive',
             'virial':[[-6,0,0],[0,-12,0],[0,0,-18]],'virial_unit':'eV',
             'source_metadata':{'vasp_facts':{'labels':{'energy_definition':'e_0_energy','energy_unit':'eV/cell','force_unit':'eV/Angstrom'}}}}
        for label,update,stress,virial in [('valid',{},True,True),('absent',{'virial':None},True,False),('no-frame',{'frame_index':None},False,False)]:
            self.store(raw,label,update)
            receipt=execute('export',{'record_id':label,'formats':['extxyz']},self.context,self.runtime)
            self.assertEqual(receipt['status'],'complete',receipt)
            atoms=read(StringIO(self.download(receipt,'extxyz')),format='extxyz')
            self.assertEqual(atoms.get_chemical_symbols(),['Na','Cl','Na'])
            self.assertEqual(atoms.cell.array.tolist(),[[3,0,0],[1,4,0],[0,0,5]])
            self.assertEqual(atoms.pbc.tolist(),[True,False,True])
            self.assertEqual(atoms.positions.tolist(),[[0,0,0],[1.25,2,1.25],[2.75,2,1.25]])
            self.assertEqual(atoms.get_potential_energy(),-8.25)
            self.assertEqual(atoms.get_forces().tolist(),[[.1,0,0],[0,.2,0],[-.1,-.2,0]])
            self.assertEqual('stress' in atoms.calc.results,stress)
            self.assertEqual('virial' in atoms.info,virial)
            if stress:self.assertEqual(atoms.get_stress().tolist(),[.1,.2,.3,0,0,0])
            if virial:self.assertEqual(atoms.info['virial'].tolist(),[[-6,0,0],[0,-12,0],[0,0,-18]])
    def test_existing_real_static_relaxation_md_and_r2scan_outputs(self):
        # Legacy parser is only the independent fixture producer; the product operation never imports MatCreator.
        repo=Path(os.environ["AIDB_LEGACY_ROOT"]);sys.path.insert(0,str(repo/'src'))
        from matcreator.aidb.vasp_archive import parse_vasp_result
        from aidb_plugin.operations import SKILL_SCRIPT
        import importlib.util
        spec=importlib.util.spec_from_file_location('scientific_seed_ops',SKILL_SCRIPT);ops=importlib.util.module_from_spec(spec);spec.loader.exec_module(ops)
        for name,energy in [('nacl-static',-27.96859470),('si-pbe-relax',-43.38227814),('si-md-1',-10.85400315),('si-r2scan-relax',None)]:
            with self.subTest(name=name):
                raw=parse_vasp_result(repo/'tests/aidb/fixtures/vasp'/name,include_temperature=True)
                raw['functional']=ops.vasp_method(raw['calculation_parameters']) or ('PBE' if raw.pop('pbe_header') else None)
                self.store(raw,name)
                formats=['extxyz','temperature'] if name=='si-md-1' else ['extxyz']
                result=execute('export',{'record_id':name,'formats':formats},self.context,self.runtime)
                self.assertEqual(result['status'],'complete',result)
                atoms=read(StringIO(self.download(result,'extxyz')),format='extxyz')
                record=self.db.get_record(name)
                if energy is not None:self.assertAlmostEqual(atoms.get_potential_energy(),energy,places=8)
                np.testing.assert_allclose(atoms.get_forces(),record.forces,atol=5e-9)
                np.testing.assert_allclose(atoms.get_stress(voigt=False),record.stress,atol=5e-9)
                np.testing.assert_allclose(atoms.info['virial'],-atoms.get_volume()*np.asarray(record.stress),atol=1e-7)
                poscar=read(StringIO(self.download(result,'poscar')),format='vasp')
                self.assertEqual(atoms.get_chemical_symbols(),poscar.get_chemical_symbols())
                np.testing.assert_allclose(atoms.positions,poscar.positions,atol=1e-7)
                if name=='si-md-1':
                    np.testing.assert_allclose(atoms.get_forces()[0],[-.020744,.158652,.087005],atol=5e-7)
                    temperature=self.download(result,'temperature');self.assertIn('289.76',temperature);self.assertIn('OUTCAR SHA-256',temperature)
