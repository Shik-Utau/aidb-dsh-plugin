/** Real authenticated HTTP RPC and ClientRemote mount; no model call. */
import assert from 'node:assert/strict'
import { Context } from '@deepseek-ai/cordis'
import SessionStore from '@deepseek-ai/dsh-session'
import TypertRegistry from '@deepseek-ai/dsh-typert-registry'
import TypertGateway from '@deepseek-ai/dsh-api-gateway'
import RemoteAccess from '@deepseek-ai/dsh-api-remote-access'
import { ConnectionAuthentication, HostConnectionService, Peer } from '@deepseek-ai/dsh-client-connection'
import { createWebConnectionRpc } from '@deepseek-ai/dsh-client-connection/src/client/rpc.ts'
import { apply as clientGateway } from '@deepseek-ai/dsh-api-gateway/client'
import { mkdtemp, rm, cp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
const execFileAsync=promisify(execFile)
import { fileURLToPath } from 'node:url'
import { AidbGateway } from '../src/gateway.ts'
import { operate } from './gateway-fixture.ts'
import { AidbRemote } from '../src/remote-host.ts'
import contribution from '../src/remote.ts'
import { checkExports } from './client-exports.tsx'
import { checkDetails } from './client-details.tsx'
declare module '@deepseek-ai/dsh-typert-protocol' {
 interface PrincipalMap { aidbTestGuest:{readonly kind:'aidbTestGuest'} }
}
const dir=await mkdtemp(join(tmpdir(),'aidb-remote-'))
const runtime={aidb_root:process.env.AIDB_TEST_ROOT!,python:process.env.AIDB_TEST_PYTHON!}
const host=new Context(),client=new Context()
try{
 await execFileAsync(runtime.python,['-B',fileURLToPath(new URL('./create_demo_db.py',import.meta.url)),dir],{env:{...process.env,PYTHONDONTWRITEBYTECODE:'1',PYTHONPATH:fileURLToPath(new URL('../python',import.meta.url))}})
 await host.plugin(SessionStore); await host.plugin(TypertRegistry); await host.plugin(RemoteAccess); await host.plugin(TypertGateway)
 await host.plugin((ctx)=>{new ConnectionAuthentication(ctx);new HostConnectionService(ctx,[])});
 ;(host.sessions as unknown as SessionStore).create('remote-session' as never,{meta:{cwd:dir}})
 ;(host.sessions as unknown as SessionStore).create('other-session' as never,{meta:{cwd:dir}})
 new AidbRemote(host,new AidbGateway(runtime))
 const trusted={session_id:'remote-session',workspace:dir}
 await operate('bind',{config_path:join(dir,'db.yaml')},trusted,runtime)
 const query=await operate('query',{conditions:{formula:'Si'}},trusted,runtime) as {result_id:string;binding_id:string}
 const connection=host.get('connection') as HostConnectionService
 const handler=connection.createSharedFetchHandler('/api')
 const guest=new Peer(host,{principal:{kind:'aidbTestGuest'}})
 const deniedRpc=createWebConnectionRpc(async(path,init)=>handler.fetch(new Request(new URL(path,'http://host'),init),guest))
 const refused=await deniedRpc.call('/api','aidb/read',{args:{sessionId:'remote-session',request:{operation:'result',args:{result_id:query.result_id}}}})
 assert.equal(refused.ok,false,JSON.stringify(refused))
 if(!refused.ok)assert.equal(refused.error.code,'remote-access/denied')
 await guest.dispose()
 const rpc=createWebConnectionRpc(async(path,init)=>handler.fetch(new Request(new URL(path,'http://host'),init),connection.browserPeer))
 await client.plugin(TypertRegistry)
 // Only Connection lifecycle is provided by fixture; unary RPC is the real authenticated Host handler.
 client.provide('connection',{rpc,path:'/api',interactions:'none',isLoopback:true} as never)
 await client.plugin({apply:clientGateway,inject:['typert','connection']})
 const dispose=await client.remote.$mount(contribution)
 const generated=await client.remote.aidb.read('remote-session',{operation:'export',args:{record_id:'original',formats:['poscar']}})
 assert.ok(generated.ok,JSON.stringify(generated))
 assert.equal((generated.value as {status:string}).status,'complete',JSON.stringify(generated))
 const read=(sessionId:string,operation:string,args:Record<string,never|string>)=>client.remote.aidb.read(sessionId,{operation,args})
 const page=await read('remote-session','result',{result_id:query.result_id})
 assert.ok(page.ok,JSON.stringify(page)); assert.equal((page.value as {records:unknown[]}).records.length,3)
 const detail=await read('remote-session','detail',{record_id:'original',result_id:query.result_id,binding_id:query.binding_id})
 assert.ok(detail.ok,JSON.stringify(detail)); const value=detail.value as {result_id:string;expanded_record_id:string}
 assert.equal(value.expanded_record_id,'original')
 const full=await read('remote-session','content',{result_id:value.result_id,record_id:'original'})
 assert.ok(full.ok,JSON.stringify(full)); assert.equal(JSON.parse((full.value as {text:string}).text).record_id,'original')
 assert.equal((await read('missing','result',{result_id:query.result_id})).ok,false)
 const foreign=await read('other-session','content',{result_id:value.result_id,record_id:'original'})
 assert.ok(foreign.ok); assert.equal((foreign.value as {status:string}).status,'not_found')
 await checkExports(generated.value,async(operation,args,signal)=>{
  const response=await client.remote.aidb.read('remote-session',{operation,args},signal)
  if(!response.ok)throw new Error(JSON.stringify(response.error))
  return response.value
 })
 await checkDetails({...query,status:'complete',session_id:'remote-session'},async(operation,args,signal)=>{
  const response=await client.remote.aidb.read('remote-session',{operation,args},signal)
  if(!response.ok)throw new Error(JSON.stringify(response.error))
  return response.value
 })
 await cp(join(process.env.AIDB_VASP_FIXTURES!,'nacl-static'),join(dir,'nacl-static'),{recursive:true})
 const archive=await operate('archive',{directory:'nacl-static'},trusted,runtime) as {receipt_id:string;status:string}
 assert.equal(archive.status,'saved',JSON.stringify(archive))
 const archiveReceipt=await read('remote-session','archive_receipt',{receipt_id:archive.receipt_id})
 assert.ok(archiveReceipt.ok,JSON.stringify(archiveReceipt))
 assert.equal((archiveReceipt.value as {status:string}).status,'saved')
 const foreignArchive=await read('other-session','archive_receipt',{receipt_id:archive.receipt_id})
 assert.ok(foreignArchive.ok);assert.equal((foreignArchive.value as {status:string}).status,'not_found')
 const {checkArchive}=await import('./client-archive.tsx')
 await checkArchive(archive,async(operation,args,signal)=>{
  const response=await client.remote.aidb.read('remote-session',{operation,args},signal)
  if(!response.ok)throw new Error(JSON.stringify(response.error))
  return response.value
 },'remote-session')
 const batch=await operate('archive_batch',{directories:['nacl-static','repair-me']},trusted,runtime) as {batch_id:string}
 const {checkBatch}=await import('./client-batch.tsx')
 await checkBatch(batch,async(operation,args,signal)=>{
  const response=await client.remote.aidb.read('remote-session',{operation,args},signal)
  if(!response.ok)throw new Error(JSON.stringify(response.error))
  return response.value
 },async()=>{
  await cp(join(process.env.AIDB_VASP_FIXTURES!,'si-md-1'),join(dir,'repair-me'),{recursive:true})
  const retry=await operate('archive_batch_retry',{batch_id:batch.batch_id},trusted,runtime) as {status:string}
  assert.equal(retry.status,'complete')
 },'remote-session')
 const foreignBatch=await read('other-session','archive_batch_receipt',{batch_id:batch.batch_id})
 assert.ok(foreignBatch.ok);assert.equal((foreignBatch.value as {status:string}).status,'not_found')
 await operate('bind',{config_path:join(dir,'db.yaml')},trusted,runtime)
 const staleBatch=await read('remote-session','archive_batch_receipt',{batch_id:batch.batch_id})
 assert.ok(staleBatch.ok);assert.equal((staleBatch.value as {status:string}).status,'stale_binding')
 const stale=await read('remote-session','detail',{record_id:'original',result_id:query.result_id})
 assert.ok(stale.ok); assert.equal((stale.value as {status:string}).status,'stale_binding')
 await dispose()
 console.log('PASS real Remote mount → authenticated HTTP → Session resource lookup → Python details/content, isolation and stale binding')
}finally{await client.fiber.dispose();await host.fiber.dispose();await rm(dir,{recursive:true,force:true})}
