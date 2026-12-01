import { tmpdir } from 'node:os'
/** Public gateway disposal must own accepted work and its process group. */
import assert from 'node:assert/strict'
import { mkdtemp, writeFile, readFile, rm } from 'node:fs/promises'
import { join } from 'node:path'
import type { JsonValue } from '@deepseek-ai/dsh-util-values'
import { AidbGateway } from '../src/gateway.ts'
const obj=(value:JsonValue)=>{assert.ok(value&&typeof value==='object'&&!Array.isArray(value));return value}
const base=await mkdtemp(join(tmpdir(),'aidb-gateway-'))
const trusted={session_id:'lifecycle',workspace:base}
try {
 const missing=new AidbGateway({})
 assert.equal(obj(await missing.operate('query',{},trusted)).status,'needs_configuration')
 await missing.dispose()
 const executable=join(base,'python')
 await writeFile(executable,`#!/usr/bin/env node\nimport fs from 'node:fs';\nfs.writeFileSync(${JSON.stringify(join(base,'pid'))},String(process.pid));\nprocess.on('SIGTERM',()=>{});\nprocess.stdin.resume();\nsetInterval(()=>{},1000);\n`,{mode:0o755})
 const gateway=new AidbGateway({python:executable})
 const controller=new AbortController()
 let settled=false
 const pending=gateway.operate('archive',{},trusted,controller.signal).then(value=>{settled=true;return value})
 for(let n=0;n<100;n++){try{await readFile(join(base,'pid'));break}catch{await new Promise(r=>setTimeout(r,20))}}
 const pid=Number(await readFile(join(base,'pid'),'utf8'))
 controller.abort()
 await new Promise(r=>setTimeout(r,30))
 assert.equal(settled,false,'cancellation waits for process exit')
 const closing=gateway.dispose()
 assert.equal(obj(await gateway.operate('query',{},trusted)).status,'unavailable')
 await closing
 assert.equal(obj(await pending).status,'write_unverified')
 assert.throws(()=>process.kill(pid,0),{code:'ESRCH'})
 await gateway.dispose()
 console.log('PASS missing configuration, cancellation settlement, SIGKILL escalation and disposal admission')
} finally {await rm(base,{recursive:true,force:true})}
