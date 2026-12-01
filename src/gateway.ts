/** Instance-owned Python operations and process-group shutdown. */
import { randomUUID } from 'node:crypto'
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { isAbsolute, resolve } from 'node:path'
import { accessSync, constants, readdirSync, readFileSync } from 'node:fs'
import { homedir } from 'node:os'
import type { JsonValue } from '@deepseek-ai/dsh-util-values'

/** Explicit scientific interpreter and optional capability configuration. */
export interface RuntimeConfig {
  python: string
  default_config_path?: string
  finetune_checkpoint?: string
  finetune_branch?: string
  finetune_output_root?: string
  query_timeout?: number
  batch_timeout?: number
}
/** Identity supplied exclusively by the host. */
export interface TrustedContext {
  session_id: string
  workspace: string
  parent_session_id?: string
}
const pause=(ms:number)=>new Promise<void>(done=>setTimeout(done,ms))
const expand=(path:string)=>path.startsWith('~/')?resolve(homedir(),path.slice(2)):path
const failure=(message:string):JsonValue=>({status:'needs_configuration',message})
/** Check Linux group members; zombies have exited and cannot execute or retain files. */
function groupAlive(pid:number):boolean {
  for(const entry of readdirSync('/proc')) {
    if(!/^\d+$/.test(entry))continue
    try {
      const raw=readFileSync(`/proc/${entry}/stat`,'utf8')
      const stat=raw.slice(raw.lastIndexOf(') ')+2).split(' ')
      if(Number(stat[2])===pid && stat[0]!=='Z')return true
    } catch(error) {if((error as NodeJS.ErrnoException).code!=='ENOENT'&&(error as NodeJS.ErrnoException).code!=='ESRCH')throw error}
  }
  return false
}
/** Tools and Remote share admission, accepted calls and descendant ownership. */
export class AidbGateway {
  private stopping=false
  private closing?:Promise<void>
  private readonly cleanupErrors:unknown[]=[]
  private readonly calls=new Set<Promise<JsonValue>>()
  private readonly stops=new Set<()=>void>()
  constructor(private readonly config:Partial<RuntimeConfig>) {}

  /** Invoke an operation, returning configuration diagnostics before any spawn.
   * @param operation Python operation name.
   * @param args Untrusted operation arguments.
   * @param trusted Host session identity.
   * @param signal Host cancellation.
   * @returns Settled receipt after process-group exit.
   */
  operate(operation:string,args:JsonValue,trusted:TrustedContext|undefined,signal?:AbortSignal):Promise<JsonValue> {
    if(this.stopping)return Promise.resolve({status:'unavailable',message:'AIDB 插件正在停止；重新启用后读取持久回执'})
    if(!trusted?.session_id||!trusted.workspace)return Promise.resolve(failure('宿主必须提供可信会话身份与工作区'))
    if(!this.config.python)return Promise.resolve(failure('请在 profile/home cordis.patch.yml 的 id: aidb 完整 config 中设置 python 为 Python 3.12 科学环境解释器的绝对路径'))
    if(process.platform!=='linux'||process.arch!=='x64')return Promise.resolve(failure('仅支持 Linux / WSL x86-64'))
    const runtime={...this.config,python:expand(this.config.python),aidb_root:fileURLToPath(new URL('../runtime/aidb',import.meta.url)),default_config_path:this.config.default_config_path??(process.env.AI_READY_DB_CONFIG||undefined)}
    try {
      if(!isAbsolute(runtime.python))throw new Error('python 必须为绝对路径')
      accessSync(runtime.python,constants.X_OK)
      accessSync(trusted.workspace,constants.R_OK)
      if(runtime.default_config_path){runtime.default_config_path=expand(runtime.default_config_path);if(!isAbsolute(runtime.default_config_path))throw new Error('default_config_path / AI_READY_DB_CONFIG 必须为绝对路径');accessSync(runtime.default_config_path,constants.R_OK)}
      if(operation==='bind'&&args&&typeof args==='object'&&!Array.isArray(args)&&typeof args.config_path==='string') {
        const path=expand(args.config_path)
        if(!isAbsolute(path))throw new Error('config_path 必须为绝对路径')
        accessSync(path,constants.R_OK)
        args={...args,config_path:path}
      }
    }catch(error){return Promise.resolve(failure(String(error)))}
    const batch=operation==='archive_batch'||operation==='archive_batch_retry'
    const params=args&&typeof args==='object'&&!Array.isArray(args)?args:undefined
    const batchId=operation==='archive_batch'?randomUUID().replaceAll('-',''):typeof params?.batch_id==='string'?params.batch_id:undefined
    const writing=batch||['archive','record_vasp_task','prepare_finetune','confirm_finetune','export'].includes(operation)
    if(signal?.aborted)return Promise.resolve({status:'cancelled',readback_verified:false,message:'操作尚未启动'})
    const pending=new Promise<JsonValue>((resolveCall,rejectCall)=>{
      const child=spawn(runtime.python,['-B',fileURLToPath(new URL('../scripts/operate.py',import.meta.url))],{cwd:trusted.workspace,stdio:['pipe','pipe','pipe'],detached:true,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'}})
      let stdout='',stderr='',interrupted='',spawnError:Error|undefined,shutdown:Promise<void>|undefined
      const kill=(signal:NodeJS.Signals)=>{if(child.pid)try{process.kill(-child.pid,signal)}catch(error){if((error as NodeJS.ErrnoException).code!=='ESRCH')throw error}}
      const waitGroup=async(ms:number)=>{const end=Date.now()+ms;while(child.pid&&groupAlive(child.pid)){if(Date.now()>=end)return false;await pause(20)}return true}
      const stop=()=>{
        interrupted||='操作已中断；写入必须通过持久回执或明确重试核验'
        shutdown??=(async()=>{kill('SIGTERM');if(!await waitGroup(1000)){kill('SIGKILL');if(!await waitGroup(2000))throw new Error('无法确认 AIDB 进程组退出')}})()
        // close consumes this failure after pipe/process termination.
        void shutdown.catch(error=>{this.cleanupErrors.push(error);clearTimeout(timer);signal?.removeEventListener('abort',abort);rejectCall(error)})
      }
      this.stops.add(stop)
      const abort=()=>stop()
      const timer=setTimeout(stop,(batch?(runtime.batch_timeout??600):Math.max(30,(runtime.query_timeout??60)+30))*1000)
      signal?.addEventListener('abort',abort,{once:true})
      child.on('error',error=>{spawnError=error})
      child.stdin.on('error',()=>{/* close owns the final diagnostic. */})
      child.stdout.setEncoding('utf8');child.stderr.setEncoding('utf8')
      child.stdout.on('data',(chunk:string)=>{if(Buffer.byteLength(stdout)+Buffer.byteLength(chunk)>3*1024*1024)stop();else stdout+=chunk})
      child.stderr.on('data',(chunk:string)=>{stderr=(stderr+chunk).slice(-4000)})
      child.on('close',code=>{void (async()=>{
        clearTimeout(timer);signal?.removeEventListener('abort',abort)
        // Also terminate descendants that closed inherited pipes before their parent exited.
        try {
          if(child.pid&&groupAlive(child.pid))stop()
          await shutdown
        }catch(error){
          if(!this.cleanupErrors.includes(error))this.cleanupErrors.push(error)
          throw error
        }
        this.stops.delete(stop)
        if(spawnError)return failure(String(spawnError))
        if(!interrupted&&code===0)try{
          const value:JsonValue=JSON.parse(stdout,(_key:string,value:unknown)=>typeof value==='number'&&Object.is(value,-0)?0:value)
          if(value&&typeof value==='object'&&!Array.isArray(value))return value
        }catch{/* Invalid output cannot establish a write result. */}
        if(batch&&!this.stopping){
          const current=await this.operate('archive_batch_receipt',{batch_id:batchId??''},trusted)
          if(current&&typeof current==='object'&&!Array.isArray(current)&&current.batch_id===batchId)return {...current,interrupted:true,message:interrupted||'已读取持久批次回执'}
        }
        return {status:writing?'write_unverified':interrupted?'cancelled':'incomplete',operation,session_id:trusted.session_id,...batchId?{batch_id:batchId}:{},readback_verified:false,message:interrupted||stderr||'未取得有效 Python 回执；重新启动后读取持久回执或明确重试'}
      })().then(resolveCall,rejectCall).finally(()=>{this.stops.delete(stop)})})
      child.stdin.end(JSON.stringify({operation,args,trusted_context:operation==='archive_batch'?{...trusted,archive_batch_id:batchId}:trusted,runtime}))
      if(signal?.aborted)stop()
    })
    this.calls.add(pending)
    void pending.then(()=>this.calls.delete(pending),()=>this.calls.delete(pending))
    return pending
  }
  /** Stop admission immediately and await every accepted call and process group.
   * @returns Completion only when cleanup is confirmed; failures reject.
   */
  dispose():Promise<void> {
    if(this.closing)return this.closing
    this.stopping=true
    for(const stop of this.stops)stop()
    return this.closing=(async()=>{
      const results=await Promise.allSettled([...this.calls])
      if(this.cleanupErrors.length)throw new AggregateError(this.cleanupErrors,'AIDB 进程组清理未确认')
      const failed=results.find(result=>result.status==='rejected')
      if(failed?.status==='rejected')throw failed.reason
    })()
  }
}
