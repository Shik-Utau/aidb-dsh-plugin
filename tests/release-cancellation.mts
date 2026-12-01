/** Actual gateway interruption returns a public durable batch reference and preserves outcomes. */
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdtemp,cp,writeFile,access,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'

import {createRequire} from 'node:module'
const runtimePlugin=process.env.AIDB_RELEASE_ROOT!
const observed:unknown[]=[]
const require=createRequire(fileURLToPath(new URL('../package.json',import.meta.url))),load=async(name:string)=>import(require.resolve(name))
const {Context}=await load('@deepseek-ai/cordis')
const {default:Tools}=await load('@deepseek-ai/dsh-tools')
const {default:SystemPrompt}=await load('@deepseek-ai/dsh-system-prompt')
const {default:Projections}=await load('@deepseek-ai/dsh-session-projection')
const {executeToolFixture}=await load('@deepseek-ai/dsh-tool-testkit')
const Aidb=await import(runtimePlugin+'/lib/index.js')
type RuntimeConfig={aidb_root:string,python:string,batch_timeout?:number}
async function operate(operation:string,args:unknown,trusted:{session_id:string,workspace:string},runtime:RuntimeConfig,signal?:AbortSignal){
 const ctx=new Context()
 try{
  await ctx.plugin(Projections);await ctx.plugin(SystemPrompt);await ctx.plugin(Tools);await ctx.plugin(Aidb,runtime)
  const agent={ctx,session:{header:{id:trusted.session_id,cwd:trusted.workspace}}}
  const result=await executeToolFixture(ctx,{name:'aidb_'+operation,arguments:args,agent,callId:'relocated-'+operation,signal:signal??new AbortController().signal})
  observed.push({operation,args,value:result.value,error:result.error}); return result.value??{status:'host_aborted',host_error:result.error}
 }finally{await ctx.fiber.dispose()}
}

const runtime:RuntimeConfig={aidb_root:process.env.AIDB_TEST_ROOT!,python:process.env.AIDB_TEST_PYTHON!}
const root=await mkdtemp(join(tmpdir(),'aidb-batch-cancel-')),plugin=fileURLToPath(new URL('..',import.meta.url))
const trusted={session_id:'batch-cancel',workspace:root}
const obj=(v:unknown):Record<string,unknown>=>{assert.ok(v&&typeof v==='object'&&!Array.isArray(v));return v as Record<string,unknown>}
try{
 execFileSync(runtime.python,['-B',join(plugin,'tests/create_demo_db.py'),root],{env:{...process.env,PYTHONPATH:join(plugin,'python'),PYTHONDONTWRITEBYTECODE:'1'}})
 assert.equal(obj(await operate('bind',{config_path:join(root,'db.yaml')},trusted,runtime)).status,'bound')
 for(const name of ['nacl-static','si-md-1','si-pbe-relax'])await cp(join(process.env.AIDB_VASP_FIXTURES!,name),join(root,name),{recursive:true})
 const early=new AbortController();early.abort()
 assert.equal(obj(await operate('archive_batch',{directories:['nacl-static']},trusted,runtime,early.signal)).status,'host_aborted')
 const decoy=obj(await operate('archive_batch',{directories:['missing-decoy']},trusted,runtime))
 assert.equal(decoy.status,'partial')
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
  let interrupted=obj(await pending)
  if(mode==='cancel'){
   assert.equal(interrupted.status,'host_aborted')
   assert.equal((interrupted.host_error as {info:{code:string}}).info.code,'ABORTED')
   assert.equal(interrupted.batch_id,undefined)
   const discovered=obj(await operate('archive_batch_receipt',{},trusted,runtime))
   assert.equal(discovered.kind,'aidb_batch_candidates')
   assert.equal(discovered.requires_explicit_selection,true)
   assert.equal(discovered.batch_id,undefined)
   const candidates=discovered.batches as Record<string,unknown>[]
   assert.equal(candidates.length,2,'A decoy prevents automatic recovery selection')
   const matching=candidates.filter(row=>JSON.stringify(row.directories)===JSON.stringify(['nacl-static','si-md-1','si-pbe-relax']))
   assert.equal(matching.length,1)
   interrupted=obj(await operate('archive_batch_receipt',{batch_id:matching[0]!.batch_id},trusted,runtime))
  }else assert.equal(interrupted.interrupted,true,JSON.stringify(interrupted))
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
 const candidates=obj(await operate('archive_batch_receipt',{},trusted,runtime))
 const original=(candidates.batches as {batch_id:string}[]).find(row=>row.batch_id!==decoy.batch_id)!.batch_id
 const foreign={...trusted,session_id:'foreign-compiled'}
 assert.equal(obj(await operate('bind',{config_path:join(root,'db.yaml')},foreign,runtime)).status,'bound')
 assert.deepEqual(obj(await operate('archive_batch_receipt',{},foreign,runtime)).batches,[])
 assert.equal(obj(await operate('archive_batch_receipt',{batch_id:original},foreign,runtime)).status,'not_found')
 assert.equal(obj(await operate('bind',{config_path:join(root,'db.yaml')},trusted,runtime)).status,'bound')
 assert.deepEqual(obj(await operate('archive_batch_receipt',{},trusted,runtime)).batches,[])
 assert.equal(obj(await operate('archive_batch_receipt',{batch_id:original},trusted,runtime)).status,'stale_binding')
 await writeFile(process.env.AIDB_RELEASE_EVIDENCE!,JSON.stringify({status:'passed',package:runtimePlugin,observed},null,2))
 console.log('PASS compiled Tools recovery: native ABORTED no value, bounded ambiguous candidates, explicit original selection/retry, timeout receipt, foreign/current-binding guards')
}finally{await rm(root,{recursive:true,force:true})}
