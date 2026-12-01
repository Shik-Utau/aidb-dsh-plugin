/** Explicit portable AIDB Remote descriptor, mounted by this plugin's client entry. */
import { z } from 'zod'
import { createTypertRemoteInfo, type RemoteResult, type TypertLookup, type TypertRemoteNamespace } from '@deepseek-ai/dsh-typert-protocol'
import type { JsonValue } from '@deepseek-ai/dsh-util-values'
import type { SessionId } from '@deepseek-ai/dsh-session/types'
import type { TrustedContext } from './gateway.ts'

/** AIDB UI request; identity/workspace are supplied by Host Session lookup. */
export interface AidbReadRequest { operation:string; args:Record<string,JsonValue> }
declare module '@deepseek-ai/dsh-typert-protocol' {
 interface TypertLookupMap { aidbSession:TypertLookup<TrustedContext,SessionId> }
 interface TypertRemoteMap {
  'aidb/read':(sessionId:string,request:AidbReadRequest,signal?:AbortSignal)=>Promise<RemoteResult<JsonValue>>
 }
 interface TypertRemoteNamespaceMap { aidb:TypertRemoteNamespace<'aidb'> }
}
const id={mode:'strict' as const,typeSymbol:'@deepseek-ai/dsh-session/types#SessionId',create:()=>z.string()}
const request={mode:'strict' as const,typeSymbol:'@aidb/dsh-plugin#AidbReadRequest',
 create:()=>z.strictObject({operation:z.enum(['result','detail','content','export','export_receipt','export_file','archive_receipt','archive_batch_receipt']),args:z.record(z.string(),z.json())})}
/** Shared descriptors keep Host validation and Client invocation identical. */
export default createTypertRemoteInfo({package:'@aidb/dsh-plugin',methods:{
 'aidb/read':{service:'aidbRemote',invocation:{kind:'direct'},parameters:[
  {name:'scope',wire:'sessionId',source:'lookup',lookup:'aidbSession',codec:id,strictCodec:id},
  {name:'request',source:'json',codec:request,strictCodec:request},
 ],cancellation:{parameter:'signal'},result:{mode:'strict',typeSymbol:'@aidb/dsh-plugin#JsonValue',create:()=>z.json()}},
}},z)
