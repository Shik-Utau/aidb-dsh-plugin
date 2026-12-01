/** Actual gateway interruption returns a public durable batch reference and preserves outcomes. */
import assert from 'node:assert/strict'
import {execFile} from 'node:child_process'
import { promisify } from 'node:util'
const execFileAsync=promisify(execFile)
import {mkdtemp,cp,writeFile,access,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {operate,type RuntimeConfig} from './gateway-fixture.ts'
const runtime:RuntimeConfig={python:process.env.AIDB_TEST_PYTHON!}
const root=await mkdtemp(join(tmpdir(),'aidb-batch-cancel-')),plugin=fileURLToPath(new URL('..',import.meta.url))
const trusted={session_id:'batch-cancel',workspace:root}
const obj=(v:unknown):Record<string,unknown>=>{assert.ok(v&&typeof v==='object'&&!Array.isArray(v));return v as Record<string,unknown>}
try{
 await execFileAsync(runtime.python,['-B',join(plugin,'tests/create_demo_db.py'),root],{env:{...process.env,PYTHONPATH:join(plugin,'python'),PYTHONDONTWRITEBYTECODE:'1'}})
 assert.equal(obj(await operate('bind',{config_path:join(root,'db.yaml')},trusted,runtime)).status,'bound')
 for(const name of ['nacl-static','si-md-1','si-pbe-relax'])await cp(join(process.env.AIDB_VASP_FIXTURES!,name),join(root,name),{recursive:true})
 const early=new AbortController();early.abort()
 assert.equal(obj(await operate('archive_batch',{directories:['nacl-static']},trusted,runtime,early.signal)).status,'cancelled')
 const marker=join(root,'written'),wrapper=join(root,'delayed-python')
 const source=[
 '#!'+runtime.python,
 'import json,os,runpy,sys,time',
 'from pathlib import Path',
 "if len(sys.argv)>2 and sys.argv[1]=='-B' and sys.argv[2].endswith('archive_database.py'):",
 "    raw=json.loads((Path(sys.argv[-1])/'verified-source.json').read_text())",
 "    if raw['calculation_type']=='molecular_dynamics':",
 '        sys.argv=sys.argv[2:]',
 "        runpy.run_path(sys.argv[0],run_name='__main__')",
 '        sys.stdout.flush()',
 '        Path('+JSON.stringify(marker)+").write_text('written')",
 '        time.sleep(30)',
 'os.execv('+JSON.stringify(runtime.python)+',['+JSON.stringify(runtime.python)+']+sys.argv[1:])',''
 ].join(String.fromCharCode(10))
 await writeFile(wrapper,source,{mode:0o700})
 for(const mode of ['cancel','timeout']){
  await rm(marker,{force:true})
  const controller=new AbortController()
  const pending=operate('archive_batch',{directories:['nacl-static','si-md-1','si-pbe-relax']},trusted,
    {...runtime,python:wrapper,batch_timeout:mode==='timeout'?8:60},controller.signal)
  if(mode==='cancel'){
   let ready=false
   for(let i=0;i<400;i++){
    try{await access(marker);ready=true;break}catch{/* Wait for the external write fault marker only. */}
    await new Promise(resolve=>setTimeout(resolve,25))
   }
   assert.ok(ready,'Actual MD write marker did not appear')
   controller.abort()
  }
  const interrupted=obj(await pending)
  assert.equal(interrupted.interrupted,true,JSON.stringify(interrupted))
  assert.equal(interrupted.status,'partial',JSON.stringify(interrupted))
  assert.equal(typeof interrupted.batch_id,'string')
  const items=interrupted.items as Record<string,unknown>[]
  assert.deepEqual(items.map(item=>item.status),[mode==='cancel'?'saved':'existing','write_unverified','not_executed'])
  const restored=obj(await operate('archive_batch_receipt',{batch_id:String(interrupted.batch_id)},trusted,runtime))
  assert.equal(restored.binding_id,interrupted.binding_id)
  const retry=obj(await operate('archive_batch_retry',{batch_id:String(interrupted.batch_id)},trusted,runtime))
  assert.equal(retry.status,'complete',JSON.stringify(retry))
  assert.deepEqual((retry.items as Record<string,unknown>[]).map(item=>item.status),[mode==='cancel'?'saved':'existing','existing',mode==='cancel'?'saved':'existing'])
  assert.equal(obj(await operate('query',{conditions:{source_dataset:'local_dft'}},trusted,runtime)).matched_count,3)
  console.log('PASS gateway '+mode+': public original batch/binding, verified success, unknown write, unexecuted, explicit retry and 3 actual records')
 }
}finally{await rm(root,{recursive:true,force:true})}
