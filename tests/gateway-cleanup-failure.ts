import { tmpdir } from 'node:os'
/** Failed OS termination must remain visible after the original call rejects. */
import assert from 'node:assert/strict'
import { mock } from 'node:test'
import fs from 'node:fs'
import { mkdtemp, writeFile, readFile, rm } from 'node:fs/promises'
import { syncBuiltinESMExports } from 'node:module'
import { join } from 'node:path'
import { AidbGateway } from '../src/gateway.ts'
const root=await mkdtemp(join(tmpdir(),'aidb-cleanup-'))
try {
 const executable=join(root,'python'),marker=join(root,'pid')
 await writeFile(executable,`#!/usr/bin/env node\nimport fs from 'node:fs';fs.writeFileSync(${JSON.stringify(marker)},String(process.pid));process.stdin.resume();setTimeout(()=>process.exit(),400);\n`,{mode:0o755})
 const gateway=new AidbGateway({python:executable})
 const pending=gateway.operate('query',{}, {session_id:'cleanup-failure',workspace:root})
 const rejected=assert.rejects(pending,process.argv.includes('--inspection-denied')?/proc inspection/:/无法确认/)
 for(let n=0;n<100;n++){try{await readFile(marker);break}catch{await new Promise(done=>setTimeout(done,10))}}
 const pid=Number(await readFile(marker,'utf8'))
 const original=fs.readFileSync
 // Model an unkillable descendant after its parent closes the pipes.
 mock.method(fs,'readdirSync',()=>{if(process.argv.includes('--inspection-denied'))throw Object.assign(new Error('proc inspection denied'),{code:'EACCES'});return ['900001']})
 mock.method(fs,'readFileSync',(path:fs.PathOrFileDescriptor,...args:[])=>(String(path)==='/proc/900001/stat'?`900001 (descendant) worker) S 1 ${pid} 0`:original(path,...args)))
 mock.method(process,'kill',()=>true)
 syncBuiltinESMExports()
 await rejected
 await assert.rejects(gateway.dispose(),/清理未确认/)
 await assert.rejects(gateway.dispose(),/清理未确认/)
 console.log('PASS unconfirmed process group remains a disposal failure')
} finally {mock.restoreAll();syncBuiltinESMExports();await rm(root,{recursive:true,force:true})}
