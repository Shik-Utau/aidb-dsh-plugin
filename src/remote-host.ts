/** Authorized AIDB Remote adapter; no client input chooses a workspace. */
import { Service, type Context } from '@deepseek-ai/cordis'
import { bindTypertRemote, Remote } from '@deepseek-ai/dsh-typert-protocol'
import type {} from '@deepseek-ai/dsh-typert-registry'
import { SessionLogOffset, type default as SessionStore } from '@deepseek-ai/dsh-session'
import type {} from '@deepseek-ai/dsh-session-persistence'
import type {} from '@deepseek-ai/dsh-session-projection'
import type {} from '@deepseek-ai/dsh-working-directory'
import type { SessionId } from '@deepseek-ai/dsh-session/types'
import { AidbGateway, type TrustedContext } from './gateway.ts'
import remote, { type AidbReadRequest } from './remote.ts'

/** Resolve live or persisted Session headers, without activating an Agent or trusting wire cwd. */
async function scopeOf(ctx:Context,id:string):Promise<TrustedContext|undefined>{
 const session=(ctx.get('sessions') as SessionStore|undefined)?.get(id as SessionId)
 if(session){
  const header=session.header
  const workspace=ctx.get('workingDirectory')?.get(session)??header.cwd
  return workspace?{session_id:header.id,workspace,...header.parentSession?{parent_session_id:header.parentSession}:{}}:undefined
 }
 const persistence=ctx.get('sessionPersistence'), projections=ctx.get('sessionProjections')
 if(!persistence||!projections||!await persistence.stat(id as SessionId))return undefined
 const handle=await persistence.open(id as SessionId,'read')
 try {
  const {events}=await handle.read()
  const {snapshot}=projections.restore({},events,SessionLogOffset(0),handle.header,handle.inheritedEventCount)
  const workspace=snapshot.values.workingDirectory
  if(typeof workspace!=='string')return undefined
  return {session_id:handle.header.id,workspace,...handle.header.parentSession?{parent_session_id:handle.header.parentSession}:{}}
 }finally{await handle.close()}
}
/** Host service registered with actual Typert Session-resource authorization. */
export class AidbRemote extends Service {
 readonly typertRemote=bindTypertRemote(this,'aidbRemote',{namespace:'aidb'})
 constructor(ctx:Context,private readonly gateway:AidbGateway){
  super(ctx,'aidbRemote')
  ctx.effect(()=>ctx.typert.register({package:remote.package,face:'host',schemas:[],model:{services:[],events:[],objects:[]},invocations:remote.descriptors}))
  ctx.typert.lookups.register('aidbSession',{parameter:'scope',wire:'sessionId',resource:'session',
   hostTypeSymbol:'@aidb/dsh-plugin#TrustedContext',wireTypeSymbol:'@deepseek-ai/dsh-session/types#SessionId',
   resolve:id=>scopeOf(ctx,id)})
 }
 /** Revalidate ownership for Client reads, file pages and user-selected export generation. */
 @Remote
 read(scope:TrustedContext,request:AidbReadRequest,signal:AbortSignal){
  return this.gateway.operate(request.operation,request.args,scope,signal)
 }
}
