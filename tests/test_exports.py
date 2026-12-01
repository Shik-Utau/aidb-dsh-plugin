"""Export public-operation tests on real temporary AIDB records."""
import base64
from io import StringIO
import json
import unittest
import test_query as fixtures
from aidb_plugin.operations import execute
from ase.io import read

class ExportTests(unittest.TestCase):
    setUpClass=classmethod(fixtures.QueryTests.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.QueryTests.tearDownClass.__func__)
    setUp=fixtures.QueryTests.setUp
    query=fixtures.QueryTests.query

    def test_extxyz_expands_formats_and_delivers_fresh_bytes(self):
        from test_query import LocalASEWorkspace, load_config
        config=load_config(self.config)
        config['ase_sqlite'].update(path=str(self.root/'db.db'),json_sidecar_path=str(self.root/'sidecar.json'))
        db=LocalASEWorkspace(config)
        old=db.get_record('original')
        listing=self.query({'record_id':'original'})
        changed=db.get_record('original')
        changed.energy=-7
        changed.source_metadata['vasp_facts']['labels']={'energy_definition':'e_0_energy','energy_unit':'eV/cell','force_unit':'eV/Angstrom'}
        db.write_record(changed,'fine_tune_working','local_calculation','local_only')
        try:
            receipt=execute('export',{'result_id':listing['result_id'],'index':1,'formats':['extxyz','poscar','extxyz']},self.context,self.runtime)
            self.assertEqual(receipt['status'],'complete',receipt)
            self.assertEqual([f['format'] for f in receipt['files']],['extxyz','poscar','html'])
            restored=execute('export_receipt',{'export_id':receipt['export_id'],'record_id':'original'},dict(self.context),self.runtime)
            self.assertEqual(restored,receipt)
            for item in receipt['files']:
                args={'export_id':receipt['export_id'],'record_id':'original','file_id':item['file_id']}
                one=execute('export_file',args,self.context,self.runtime)
                two=execute('export_file',args,dict(self.context),self.runtime)
                self.assertEqual(one,two)
                content=base64.b64decode(one['base64'])
                self.assertEqual(len(content),item['bytes'])
                if item['format']=='extxyz':
                    atoms=read(StringIO(content.decode()),format='extxyz')
                    self.assertEqual(atoms.get_potential_energy(),-7)
                    self.assertEqual(atoms.get_chemical_symbols(),['Si'])
                    self.assertEqual(atoms.info['energy_basis'],'cell_total')
                    self.assertEqual(atoms.info['energy_definition'],'e_0_energy')
                    self.assertEqual(atoms.get_stress().tolist(),[0,0,0,0,0,0])
                if item['format']=='poscar':
                    self.assertEqual(read(StringIO(content.decode()),format='vasp').get_chemical_symbols(),['Si'])
                if item['format']=='html': self.assertIn('完整 JSON',content.decode())
        finally: db.write_record(old,'fine_tune_working','local_calculation','local_only')

    def test_partial_unavailable_explicit_formats_and_local_failure(self):
        from unittest.mock import patch
        args={'record_id':'original','formats':['extxyz']}
        partial=execute('export',args,self.context,self.runtime)
        self.assertEqual(partial['status'],'partial',partial)
        self.assertEqual([f['format'] for f in partial['files']],['poscar','html'])
        self.assertIn('总能量定义',partial['issues']['extxyz'])
        for fmt in ['poscar','html']:
            only=execute('export',{'record_id':'original','formats':[fmt,fmt]},self.context,self.runtime)
            self.assertEqual(only['status'],'complete',only)
            self.assertEqual([f['format'] for f in only['files']],[fmt])
        missing=execute('export',{'record_id':'original','formats':['temperature']},self.context,self.runtime)
        self.assertEqual(missing['status'],'unavailable',missing)
        self.assertEqual(missing['files'],[])
        self.assertIn('OUTCAR',missing['issues']['temperature'])
        with patch('aidb_plugin.exports._detail_html',side_effect=RuntimeError('render failure')):
            broken=execute('export',{'record_id':'original','formats':['html','poscar']},self.context,self.runtime)
        self.assertEqual(broken['status'],'partial',broken)
        self.assertEqual([f['format'] for f in broken['files']],['poscar'])
        self.assertEqual(broken['issues']['html'],'render failure')
        for bad in [[],['unknown'],'poscar',None]:
            self.assertIn(execute('export',{'record_id':'original','formats':bad},self.context,self.runtime)['status'],['needs_clarification','unsupported'])
        self.assertEqual(execute('export',{'index':1,'formats':['html']},self.context,self.runtime)['status'],'needs_clarification')
        self.assertEqual(execute('export',{'record_id':'gone','formats':['html']},self.context,self.runtime)['status'],'not_found')

    def test_receipt_and_each_file_recheck_identity_binding_and_integrity(self):
        import hashlib
        value=execute('export',{'record_id':'original','formats':['html']},self.context,self.runtime)
        item=value['files'][0]
        args={'export_id':value['export_id'],'record_id':'original','file_id':item['file_id']}
        other={**self.context,'session_id':'another-export-session'}
        execute('bind',{'config_path':str(self.config)},other,self.runtime)
        for operation in ['export_receipt','export_file']:
            self.assertEqual(execute(operation,args,other,self.runtime)['status'],'not_found')
            self.assertEqual(execute(operation,{**args,'record_id':'independent'},self.context,self.runtime)['status'],'not_found')
        self.assertEqual(execute('export_file',{**args,'file_id':'../binding.json'},self.context,self.runtime)['status'],'not_found')
        folder=self.root/'.aidb-sessions'/hashlib.sha256(self.context['session_id'].encode()).hexdigest()/'exports'/value['export_id']
        data=(folder/item['file_id']).read_bytes()
        (folder/item['file_id']).write_bytes(b'x'+data[1:])
        self.assertEqual(execute('export_file',args,self.context,self.runtime)['status'],'incomplete')
        (folder/item['file_id']).write_bytes(data)
        execute('bind',{'config_path':str(self.config)},self.context,self.runtime)
        for operation in ['export_receipt','export_file']:
            self.assertEqual(execute(operation,args,self.context,self.runtime)['status'],'stale_binding')

    def test_long_html_is_chunked_without_changing_original_bytes(self):
        from test_query import LocalASEWorkspace,load_config
        config=load_config(self.config);config['ase_sqlite'].update(path=str(self.root/'db.db'),json_sidecar_path=str(self.root/'sidecar.json'))
        db=LocalASEWorkspace(config);old=db.get_record('original');changed=db.get_record('original')
        changed.source_metadata['large_text']='α'*70000
        db.write_record(changed,'fine_tune_working','local_calculation','local_only')
        try:
            value=execute('export',{'record_id':'original','formats':['html']},self.context,self.runtime)
            item=value['files'][0];offset=0;content=b'';pages=0
            while True:
                page=execute('export_file',{'export_id':value['export_id'],'record_id':'original','file_id':item['file_id'],'offset':offset},self.context,self.runtime)
                self.assertEqual(page['status'],'complete',page)
                chunk=base64.b64decode(page['base64']);self.assertLessEqual(len(chunk),65536)
                content+=chunk;pages+=1
                if page['next_offset'] is None:break
                offset=page['next_offset']
            self.assertGreater(pages,2)
            self.assertEqual(len(content),item['bytes'])
            self.assertIn('α'*70000,content.decode())
        finally:db.write_record(old,'fine_tune_working','local_calculation','local_only')

    def test_export_receipts_expire_as_a_bounded_set(self):
        first=None
        for index in range(33):
            result=execute('export',{'record_id':'original','formats':['poscar']},self.context,self.runtime)
            self.assertEqual(result['status'],'complete',result)
            if first is None:first=result
        self.assertEqual(execute('export_receipt',{'export_id':first['export_id'],'record_id':'original'},self.context,self.runtime)['status'],'not_found')
        self.assertEqual(execute('export_receipt',{'export_id':result['export_id'],'record_id':'original'},self.context,self.runtime)['status'],'complete')

    def test_one_file_write_failure_keeps_other_format_downloadable(self):
        from pathlib import Path
        from unittest.mock import patch
        original=Path.write_bytes
        def write(path,content):
            if content.startswith(b'<!doctype html>'):raise OSError('isolated disk failure')
            return original(path,content)
        with patch.object(Path,'write_bytes',write):
            value=execute('export',{'record_id':'original','formats':['poscar','html']},self.context,self.runtime)
        self.assertEqual(value['status'],'partial',value)
        self.assertEqual([f['format'] for f in value['files']],['poscar'])
        self.assertIn('isolated disk failure',value['issues']['html'])
        item=value['files'][0]
        downloaded=execute('export_file',{'export_id':value['export_id'],'record_id':'original','file_id':item['file_id']},self.context,self.runtime)
        self.assertEqual(downloaded['status'],'complete',downloaded)

    def test_download_does_not_follow_a_replaced_export_root(self):
        import hashlib,shutil,tempfile
        from pathlib import Path
        receipt=execute('export',{'record_id':'original','formats':['poscar']},self.context,self.runtime)
        root=self.root/'.aidb-sessions'/hashlib.sha256(self.context['session_id'].encode()).hexdigest()/'exports'
        with tempfile.TemporaryDirectory() as folder:
            moved=Path(folder)/'outside'
            shutil.move(str(root),moved)
            root.symlink_to(moved,target_is_directory=True)
            args={'export_id':receipt['export_id'],'record_id':'original','file_id':receipt['files'][0]['file_id']}
            self.assertEqual(execute('export_file',args,self.context,self.runtime)['status'],'not_found')

    def test_rebind_between_snapshot_selection_and_fresh_read_invalidates_export(self):
        from pathlib import Path
        from unittest.mock import patch
        listing=self.query({'record_id':'original'})
        original=Path.read_text;changed=False
        def read(path,*args,**kwargs):
            nonlocal changed
            text=original(path,*args,**kwargs)
            if path.name=='binding.json' and not changed:
                changed=True
                value=execute('bind',{'config_path':str(self.config)},self.context,self.runtime)
                self.assertEqual(value['status'],'bound',value)
            return text
        with patch.object(Path,'read_text',read):
            result=execute('export',{'result_id':listing['result_id'],'index':1,'formats':['poscar']},self.context,self.runtime)
        self.assertEqual(result['status'],'stale_binding',result)
