import { tmpdir } from 'node:os'
/** Configuration and platform refusals occur before the interpreter can run. */
import assert from 'node:assert/strict'
import { mkdtemp, writeFile, access, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { AidbGateway } from '../src/gateway.ts'
import { Config } from '../src/index.ts'
import type { JsonValue } from '@deepseek-ai/dsh-util-values'
const obj=(value:JsonValue)=>{assert.ok(value&&typeof value==='object'&&!Array.isArray(value));return value}
const root=await mkdtemp(join(tmpdir(),'aidb-config-'))
const trusted={session_id:'config',workspace:root}
const originalPlatform=Object.getOwnPropertyDescriptor(process,'platform')!, originalArch=Object.getOwnPropertyDescriptor(process,'arch')!
try {
 const interpreter=join(root,'python'),marker=join(root,'spawned')
 await writeFile(interpreter,`#!/bin/sh\ntouch '${marker}'\n`,{mode:0o755})
 const missing=new AidbGateway({})
 assert.equal(obj(await missing.operate('query',{},trusted)).status,'needs_configuration')
 assert.ok(!('aidb_root' in Config.dict!))
 for(const [key,value] of [['platform','darwin'],['arch','arm64']]){
  Object.defineProperty(process,key,{value})
  const gateway=new AidbGateway({python:interpreter})
  const receipt=obj(await gateway.operate('query',{},trusted))
  assert.equal(receipt.status,'needs_configuration');assert.match(String(receipt.message),/x86-64/)
  await gateway.dispose()
  Object.defineProperty(process,'platform',originalPlatform);Object.defineProperty(process,'arch',originalArch)
 }
 const gateway=new AidbGateway({python:interpreter,default_config_path:join(root,'missing.yaml')})
 assert.equal(obj(await gateway.operate('query',{},trusted)).status,'needs_configuration')
 await assert.rejects(access(marker),{code:'ENOENT'})
 await gateway.dispose();await missing.dispose()
 console.log('PASS missing python, removed aidb_root, platform/arch and config-path refusal before spawn')
} finally {Object.defineProperty(process,'platform',originalPlatform);Object.defineProperty(process,'arch',originalArch);await rm(root,{recursive:true,force:true})}
