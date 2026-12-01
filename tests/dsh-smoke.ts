/** Keyless real dsh registry → TypeScript → Python → AIDB smoke. */
import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
const execFileAsync=promisify(execFile)
import { mkdtemp, rm, cp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { Context } from '@deepseek-ai/cordis'
import Tools from '@deepseek-ai/dsh-tools'
import SystemPrompt from '@deepseek-ai/dsh-system-prompt'
import Projections from '@deepseek-ai/dsh-session-projection'
import { executeToolFixture } from '@deepseek-ai/dsh-tool-testkit'
import { brandString } from '@deepseek-ai/dsh-brand'
import type { ToolCallId } from '@deepseek-ai/dsh-llm'
import type { Agent } from '@deepseek-ai/dsh-agent'
import Skills from '@deepseek-ai/dsh-skill'
import * as SkillFilesystem from '@deepseek-ai/dsh-skill-filesystem'
import * as Aidb from '../src/index.ts'
import { checkClient } from './client-smoke.tsx'

const directory = await mkdtemp(join(tmpdir(), 'aidb-dsh-'))
const pluginRoot=fileURLToPath(new URL('..',import.meta.url))
await execFileAsync(process.env.AIDB_TEST_PYTHON!,['-B',join(pluginRoot,'tests/create_demo_db.py'),directory],{
  env:{...process.env,PYTHONDONTWRITEBYTECODE:'1',PYTHONPATH:join(pluginRoot,'python')},encoding:'utf8',
})
const ctx=new Context()
try {
  await ctx.plugin(Projections)
  await ctx.plugin(SystemPrompt)
  await ctx.plugin(Tools)
  await ctx.plugin(Skills)
  await ctx.plugin(SkillFilesystem,{includeDefaultRoots:false,customSkillDirs:[join(pluginRoot,'skills')],watch:false})
  const skill=await ctx.skills.get('ai-ready-db')
  assert.ok(skill)
  assert.ok(skill.content.includes('aidb_query'))
  assert.equal(skill.resourceBase?.kind,'directory')
  console.log('Skill: actual dsh filesystem provider loaded package-local ai-ready-db.')
  await ctx.plugin(Aidb,{python:process.env.AIDB_TEST_PYTHON!})
  assert.deepEqual(ctx.tools.schemas().map(x=>x.name).sort(),['aidb_confirm_finetune','aidb_prepare_finetune','aidb_archive_batch','aidb_archive_batch_receipt','aidb_archive_batch_retry','aidb_archive_vasp','aidb_bind','aidb_detail','aidb_export','aidb_query','aidb_record_vasp_task','aidb_result'].sort())
  // A host-owned identity fixture: no model argument supplies these fields.
  const agent={ctx,session:{header:{id:'real-host-session',cwd:directory}}} as unknown as Agent
  let counter=0
  const invoke=async(name:string,args:unknown,owner:Agent|null=agent)=>{
    const result=await executeToolFixture(ctx,{name,arguments:args,agent:owner??undefined,
      callId:brandString<ToolCallId>('aidb-'+ ++counter),signal:new AbortController().signal})
    assert.equal(result.isError,false,JSON.stringify(result))
    return result
  }
  const bound=await invoke('aidb_bind',{config_path:join(directory,'db.yaml'),session_id:'forged'})
  assert.equal((bound.value as {status:string}).status,'bound')
  const query=await invoke('aidb_query',{conditions:{formula:'Si'},session_id:'forged'})
  const value=query.value as {status:string;session_id:string;matched_count:number;duplicates:number;result_id:string}
  assert.equal(value.status,'complete')
  assert.equal(value.session_id,'real-host-session')
  assert.equal(value.matched_count,3)
  assert.equal(value.duplicates,1)
  assert.equal((query.meta as {result_id:string}).result_id,value.result_id)
  const detail=await invoke('aidb_detail',{record_id:'original',result_id:value.result_id})
  assert.equal((detail.value as {expanded_record_id:string}).expanded_record_id,'original')
  assert.equal((detail.meta as {operation:string}).operation,'detail')
  const exported=await invoke('aidb_export',{record_id:'original',result_id:value.result_id,formats:['extxyz']})
  assert.equal((exported.value as {status:string}).status,'partial')
  assert.equal((exported.meta as {kind:string}).kind,'aidb_export')
  assert.deepEqual((exported.value as {files:{format:string}[]}).files.map(file=>file.format),['poscar','html'])
  const page=await invoke('aidb_result',{result_id:value.result_id,limit:2})
  assert.equal((page.value as {records:unknown[]}).records.length,2)
  assert.equal(((await invoke('aidb_query',{conditions:{formula:'Si'}},null)).value as {status:string}).status,'needs_configuration')
  await cp(join(process.env.AIDB_VASP_FIXTURES!,'nacl-static'),join(directory,'nacl-static'),{recursive:true})
  const archive=await invoke('aidb_archive_vasp',{directory:'nacl-static',session_id:'forged'})
  const receipt=archive.value as {status:string;readback_verified:boolean;session_id:string}
  assert.equal(receipt.status,'saved',JSON.stringify(receipt))
  assert.equal(receipt.session_id,'real-host-session')
  assert.equal(receipt.readback_verified,true)
  const {checkArchive}=await import('./client-archive.tsx')
  const {operate}=await import('./gateway-fixture.ts')
  await checkArchive(archive.meta,async(operation,args,signal)=>operate(operation,args,{session_id:'real-host-session',workspace:directory},{python:process.env.AIDB_TEST_PYTHON!},signal))
  const batch=await invoke('aidb_archive_batch',{directories:['nacl-static','repair-me']})
  const batchValue=batch.value as {status:string;batch_id:string;summary:{saved:number;existing:number;failed:number}}
  assert.equal(batchValue.status,'partial',JSON.stringify(batchValue))
  assert.equal(batchValue.summary.existing,1);assert.equal(batchValue.summary.failed,1)
  const {checkBatch}=await import('./client-batch.tsx')
  await checkBatch(batch.meta,async(operation,args,signal)=>operate(operation,args,{session_id:'real-host-session',workspace:directory},{python:process.env.AIDB_TEST_PYTHON!},signal),async()=>{
    await cp(join(process.env.AIDB_VASP_FIXTURES!,'si-md-1'),join(directory,'repair-me'),{recursive:true})
    const retried=await invoke('aidb_archive_batch_retry',{batch_id:batchValue.batch_id})
    assert.equal((retried.value as {status:string}).status,'complete',JSON.stringify(retried))
  })
  await checkClient(query.meta)
  console.log(JSON.stringify({status:'passed',registered:ctx.tools.schemas().map(x=>x.name),matched:3,duplicates:1,persistedReference:value.result_id}))
} finally {
  await ctx.fiber.dispose()
  await rm(directory,{recursive:true,force:true})
}
