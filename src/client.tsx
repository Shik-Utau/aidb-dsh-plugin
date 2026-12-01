/** Browser AIDB table from durable tool metadata; never parses model prose. */
import React, { useState, useEffect, useRef } from 'react'
import type { Context } from '@deepseek-ai/cordis'
import type { ToolCallViewProps } from '@deepseek-ai/dsh-client-ui-tool/client'
import type { PropsLocale } from '@deepseek-ai/dsh-client-ui-slots'
import type {} from '@deepseek-ai/dsh-client-ui-renderer/client'
import type {} from '@deepseek-ai/dsh-client-locale/client'

import type { JsonValue } from '@deepseek-ai/dsh-util-values'
import type {} from '@deepseek-ai/dsh-api-gateway/client'
import remote from './remote.ts'
import {AidbBatch} from './batch.tsx'
import type {} from '@deepseek-ai/dsh-client-ui-file-actions/client'
import { AidbExport, AidbExportSelection, type AidbSave } from './export.tsx'
import {AidbArchive} from './archive.tsx'
import { AidbDetail } from './detail.tsx'
import { AidbCard, AidbId, aidbValue } from './ui.tsx'

export const en={yes:'Yes',no:'No',notApplicable:'Not applicable',task:'VASP task receipt',prepare:'Finetuning preparation',confirm:'Finetuning confirmation',readOnly:'Recorded result only; this card does not run calculations or training.',raw:'Returned metadata',plan:'Plan',confirmation:'Confirmation',archived:'Archived',reason:'Reason',command:'Training command',workingDirectory:'Working directory',frames:'Exported frames',artifacts:'Artifacts',batch:'AIDB batch archive',total:'Input directories',saved:'Verified new',existing:'Verified existing',failed:'Failed',unverified:'Unverified',not_executed:'Not executed',directory:'Directory',status:'Status',attempts:'Attempts',first:'First page',retryHint:'Explicitly retry unresolved items by their original batch reference and directory positions.',archive:'AIDB archive receipt',title:'AIDB records',pending:'Reading AIDB…',unavailable:'No verified list is available.',
  foreign:'This result belongs to another session.',select:'Select record',id:'Record ID',formula:'Material',
  source:'Source',sampling:'Sampling',symmetry:'Final space group',hubbard:'Hubbard U',
  type:'Calculation',method:'Functional',labels:'Present labels',unknown:'Unknown / not saved',
  dedup:'Deduplicated',matched:'Matched',excluded:'Post-filter exclusions',conditions:'Conditions',
  zero:'No matching records.',selected:'Selected record',preview:'Visible records',reference:'Result reference',
  identity:'Unverified frame identities',details:'Details',close:'Close details',refresh:'Refresh list',next:'Next page',history:'Historical query snapshot; opening details reads the current database.',fresh:'Fresh unique ID read',presence:'Label presence does not establish training suitability.'} as const
const zh:Record<keyof typeof en,string>={yes:'是',no:'否',notApplicable:'不适用',task:'VASP 任务回执',prepare:'微调数据准备',confirm:'微调确认',readOnly:'仅展示已返回的结果；此卡片不会运行计算或训练。',raw:'返回元数据',plan:'计划',confirmation:'确认状态',archived:'已归档',reason:'原因',command:'训练命令',workingDirectory:'工作目录',frames:'导出帧数',artifacts:'产物数量',batch:'AIDB 批量归档',total:'输入目录',saved:'新增且已核实',existing:'已有且已核实',failed:'失败',unverified:'未核实',not_executed:'未执行',directory:'目录',status:'状态',attempts:'尝试记录',first:'第一页',retryHint:'明确重试时沿用原批次引用和目录序号，仅处理尚未核实成功的项目。',archive:'AIDB 归档回执',title:'AIDB 记录',pending:'正在读取 AIDB…',unavailable:'没有可核实的结果列表。',
  foreign:'此结果属于其他会话。',select:'选择记录',id:'记录 ID',formula:'材料',type:'计算类型',method:'泛函',
  source:'来源',sampling:'采样条件',symmetry:'末帧空间群',hubbard:'Hubbard U',labels:'已保存标签',unknown:'未知／未保存',dedup:'同帧去重',matched:'命中',excluded:'后过滤排除',
  conditions:'查询条件',zero:'没有匹配记录。',selected:'已选记录',preview:'当前显示',reference:'结果引用',
  identity:'帧身份未核实',details:'详情',close:'关闭详情',refresh:'刷新列表',next:'下一页',history:'历史查询快照；打开详情时重新读取当前数据库。',fresh:'按 ID 新鲜唯一读回',presence:'标签存在不表示已核实训练适用性。'}
type Key=keyof typeof en
type Translate=(key:Key)=>string
declare module '@deepseek-ai/dsh-client-ui-slots' {interface LocaleNamespaceMap {aidb:Key}}

function object(value:unknown):Record<string,unknown>|undefined{
  return value!==null && typeof value==='object' && !Array.isArray(value)?value as Record<string,unknown>:undefined
}
function text(value:unknown,unknown:string):string{return typeof value==='string'||typeof value==='number'?String(value):unknown}

/** Public presentation seam accepting only persisted metadata and framework session identity. */
export function AidbList({meta,sessionId,t,onDetail,onSelect}:{meta:unknown;sessionId:string;t:Translate;onDetail?:(id:string)=>void;onSelect?:(id:string)=>void}){
  const data=object(meta)
  if(data && typeof data.status==='string' && data.status!=='complete') return <p role="status">{typeof data.message==='string'?data.message:data.status}</p>
  if(!data) return <p role="status">{t('unavailable')}</p>
  if(data.session_id!==sessionId) return <p role="status">{t('foreign')}</p>
  if(!Array.isArray(data.records) || !data.records.every(row=>typeof object(row)?.record_id==='string')){
    return <p role="status">{text(data.message,t('unavailable'))}</p>
  }
  return <RecordTable key={String(data.result_id)} data={data} rows={data.records as Record<string,unknown>[]} t={t} onDetail={onDetail} onSelect={onSelect}/>
}

function RecordTable({data,rows,t,onDetail,onSelect}:{data:Record<string,unknown>;rows:Record<string,unknown>[];t:Translate;onDetail?:(id:string)=>void;onSelect?:(id:string)=>void}){
  const [selected,setSelected]=useState('')
  const coverage=object(data.coverage)
  const locale=t('title')===zh.title?'zh':'en'
  const fact=(value:unknown)=>aidbValue(value,locale,t('unknown'))
  return <AidbCard aria-label={t('title')} data-aidb-result={String(data.result_id)}>
    <h3>{t('title')}</h3>
    <div className="aidb-pills">{([['matched',data.matched_count??data.total],['dedup',data.duplicates],['excluded',data.excluded_count]] as const).map(([key,value])=><span className="aidb-pill" key={key}>{t(key)}: {fact(value)}</span>)}</div>
    <p>{t('identity')}: {text(coverage?.unverified_records,t('unknown'))}</p>
    <details><summary>{t('conditions')}</summary><pre>{JSON.stringify(data.conditions,null,2)}</pre></details>
    <p>{t('preview')}: {rows.length} · {t('reference')}: <AidbId value={String(data.result_id)}/></p>
    {rows.length===0?<p>{t('zero')}</p>:<div className="aidb-scroll" tabIndex={0} role="region" aria-label={t('title')}><table>
      <thead><tr>{(['select','id','formula','type','sampling','symmetry','method','hubbard','labels','source'] as const).map(key=><th scope="col" key={key}>{t(key)}</th>)}</tr></thead>
      <tbody>{rows.map(row=>{
        const id=String(row.record_id)
        const facts=object(row.facts)
        const saved=object(object(row.source_metadata)?.vasp_facts)
        const sampling=object(facts?.sampling)??object(saved?.sampling)
        const structure=object(facts?.structure)??saved
        const method=object(facts?.method)??object(row.calculation_parameters)
        const source=object(facts?.source)??row
        const target=row.calculation_type && row.calculation_type!=='molecular_dynamics'?'—':
          text(sampling?.target_start_kelvin,t('unknown'))+' → '+text(sampling?.target_end_kelvin,t('unknown'))+' K'
        const u=method?.LDAU

        const labels=Array.isArray(row.labels)?row.labels.filter(v=>typeof v==='string'):
          ['energy','forces','stress','virial'].filter(key=>row[key]!=null)
        return <tr key={id} aria-selected={selected===id}>
          <td><input type="radio" name={String(data.result_id)} value={id} checked={selected===id}
            aria-label={t('select')+' '+id} onChange={()=>{setSelected(id);onSelect?.(id)}}/></td>
          <td><div className="aidb-id"><AidbId value={id}/>{onDetail&&<button type="button" title={id} aria-label={t('details')+' '+id} onClick={()=>onDetail(id)}>{t('details')}</button>}</div></td><td>{text(row.formula??row.formula_reduced,t('unknown'))}</td>
          <td>{fact(row.calculation_type)}</td><td>{aidbValue(sampling?.ensemble,locale,row.calculation_type==='molecular_dynamics'?t('unknown'):'—')}<br/>{target}</td>
          <td>{text(structure?.spacegroup,t('unknown'))}</td><td>{text(row.functional,t('unknown'))}</td><td>{typeof u==='boolean'?(u?t('yes'):t('no')):t('unknown')}</td>
          <td>{labels.length?labels.map(label=><span className="aidb-pill" key={label}>{label}</span>):t('unknown')}</td><td>{text(source.source_dataset,t('unknown'))}<br/>{text(source.source_id,t('unknown'))}</td>
        </tr>
      })}</tbody>
    </table></div>}
    <p>{t('presence')}</p>
    {selected&&<p role="status">{t('selected')}: <AidbId value={selected}/></p>}
  </AidbCard>
}


/** Authorized callback backed by a mounted dsh Remote, never by raw workspace file reads. */
export type AidbReader=(operation:string,args:Record<string,JsonValue>,signal?:AbortSignal)=>Promise<unknown>

/** Reconstruct a durable result on mount/refresh and fresh-read every opened detail. */
export function AidbResult({meta,sessionId,t,read,save,locale="en"}:{meta:unknown;sessionId:string;t:Translate;read:AidbReader;save?:AidbSave;locale?:string}){
 const reference=object(meta),resultId=reference?.result_id
 const [page,setPage]=useState<unknown>(),[record,setRecord]=useState<Record<string,unknown>>()
 const [selected,setSelected]=useState('')
 const [status,setStatus]=useState(''),[busy,setBusy]=useState(false)
 const active=useRef<AbortController>(),revision=useRef(0)
 const valid=reference?.session_id===sessionId&&typeof resultId==='string'
 const request=async(operation:string,args:Record<string,JsonValue>,signal?:AbortSignal)=>{
  const value=object(await read(operation,args,signal))
  if(value?.status!=='complete')throw new Error(text(value?.message,text(value?.status,t('unavailable'))))
  if(value.session_id!==sessionId||value.binding_id!==reference?.binding_id)throw new Error(t('foreign'))
  return value
 }
 const cancel=()=>{active.current?.abort();revision.current++;setBusy(false)}
 const open=async(id:string)=>{
  cancel();const token=revision.current,controller=new AbortController();active.current=controller
  setRecord(undefined);setStatus(t('pending'));setBusy(true)
  try{
   const detail=await request('detail',{result_id:String(resultId),record_id:id,binding_id:String(reference?.binding_id)},controller.signal)
   if(detail.expanded_record_id!==id||typeof detail.result_id!=='string')throw new Error('Invalid detail reference')
   let content='',offset=0
   while(true){
    const chunk=await request('content',{result_id:detail.result_id,record_id:id,offset},controller.signal)
    if(chunk.result_id!==detail.result_id||chunk.record_id!==id||chunk.offset!==offset||typeof chunk.text!=='string')throw new Error('Invalid record content')
    content+=chunk.text
    if(chunk.next_offset===null)break
    if(typeof chunk.next_offset!=='number'||chunk.next_offset<=offset)throw new Error('Invalid continuation')
    offset=chunk.next_offset
   }
   const full=object(JSON.parse(content))
   if(full?.record_id!==id)throw new Error('Record identity mismatch')
   if(token===revision.current){setRecord(full);setStatus(t('fresh'))}
  }catch(error){if(token===revision.current&&!controller.signal.aborted)setStatus(String(error))}
  finally{if(token===revision.current)setBusy(false)}
 }
 const load=async(offset=0)=>{
  cancel();const token=revision.current,controller=new AbortController();active.current=controller
  setSelected('');setRecord(undefined);setPage(undefined);setStatus(t('pending'));setBusy(true)
  try{
   const value=await request('result',{result_id:String(resultId),offset,summary:true},controller.signal)
   if(value.result_id!==resultId)throw new Error('Result identity mismatch')
   if(token===revision.current){setPage(value);setStatus(t('history'));if(reference?.operation==='detail'&&typeof reference.expanded_record_id==='string')void open(reference.expanded_record_id)}
  }catch(error){if(token===revision.current&&!controller.signal.aborted)setStatus(String(error))}
  finally{if(token===revision.current)setBusy(false)}
 }
 useEffect(()=>{
  if(valid)void load()
  return ()=>{active.current?.abort();revision.current++}
 },[resultId,sessionId,reference?.binding_id])
 if(!valid)return <AidbList meta={meta} sessionId={sessionId} t={t}/>
 const data=object(page)
 return <AidbCard aria-busy={busy}>
  <p role="status">{status}</p>
  <button type="button" disabled={busy} onClick={()=>void load()}>{t('refresh')}</button>
  {page!==undefined&&<AidbList meta={page} sessionId={sessionId} t={t} onDetail={id=>void open(id)} onSelect={setSelected}/>}
  {selected&&save&&<AidbExportSelection key={selected} recordId={selected} resultId={String(resultId)} bindingId={String(reference?.binding_id)} sessionId={sessionId} read={read} save={save} locale={locale}/>}
  {typeof data?.next_offset==='number'&&<button type="button" disabled={busy} onClick={()=>void load(data.next_offset as number)}>{t('next')}</button>}
  {record&&<><button type="button" onClick={()=>{cancel();setRecord(undefined);setStatus(t('history'))}}>{t('close')}</button><AidbDetail key={String(record.record_id)} record={record} locale={locale}/></>}
 </AidbCard>
}

/** Read-only summaries use returned facts and never invoke a remote operation. */
function AidbSummary({toolName,meta,sessionId,t,locale}:{toolName:string;meta:unknown;sessionId:string;t:Translate;locale:string}){
 const data=object(meta)
 if(!data)return <AidbCard><p role="status">{t('unavailable')}</p></AidbCard>
 if(data.session_id!==undefined&&data.session_id!==sessionId)return <AidbCard><p role="status">{t('foreign')}</p></AidbCard>
 const task=toolName==='aidb_record_vasp_task'
 const fields:[Key,unknown][]=task?[['archived',data.archived],['reason',data.reason],['id',data.record_id]]:
  [['plan',data.plan_id],['confirmation',data.confirmation_state],['frames',Array.isArray(data.frames)?data.frames.length:undefined],['artifacts',Array.isArray(data.artifacts)?data.artifacts.length:undefined],['workingDirectory',data.working_directory]]
 return <AidbCard data-aidb-summary={toolName}>
  <h3>{t(task?'task':toolName==='aidb_prepare_finetune'?'prepare':'confirm')}</h3>
  <p role="status">{aidbValue(data.status??data.reason,locale,t('unknown'))}</p>
  {typeof data.message==='string'&&<p>{data.message}</p>}
  <dl>{fields.filter(([,value])=>value!==undefined).map(([key,value])=><React.Fragment key={key}><dt>{t(key)}</dt><dd>{(key==='id'||key==='plan')&&typeof value==='string'?<AidbId value={value}/>:aidbValue(value,locale)}</dd></React.Fragment>)}</dl>
  {typeof data.command==='string'&&<><p>{t('command')}</p><pre>{data.command}</pre></>}
  <p>{t('readOnly')}</p>
  <details><summary>{t('raw')}</summary><pre>{JSON.stringify(data,null,2)}</pre></details>
 </AidbCard>
}

export const inject=['slots','locale','remote']
/** Mount the actual Remote namespace and register dsh toolviews under plugin lifetime. */
export async function apply(ctx:Context):Promise<void>{
 ctx.effect(()=>ctx.remote.$mount(remote))
 ctx.effect(()=>ctx.locale.register('aidb',{en,zh}))
 ctx.inject(['remote.aidb','fileActions'],scope=>{
 function View(props:ToolCallViewProps & PropsLocale<'aidb'>){
  if(props.phase!=='result')return <p role="status">{props.t('pending')}</p>
  const read:AidbReader=async(operation,args,signal)=>{
   const result=await scope.remote.aidb.read(props.sessionId,{operation,args},signal)
   if(!result.ok)throw new Error(JSON.stringify(result.error))
   return result.value
  }
  const save:AidbSave=source=>scope.fileActions.save(source,'download')
  if(props.block.isError&&['aidb_archive_vasp','aidb_archive_batch','aidb_archive_batch_retry'].includes(props.toolName))return <p role="status" data-aidb-write-unverified>Host reported an interrupted or failed archive tool. The write result is unverified; do not assume nothing was written. For a batch use aidb_archive_batch_receipt({'{}'}) to find current-binding candidates, explicitly identify the original batch, then inspect or retry it. For a single directory explicitly retry the same original directory to verify existing records.</p>
  if(['aidb_record_vasp_task','aidb_prepare_finetune','aidb_confirm_finetune'].includes(props.toolName))return <AidbSummary toolName={props.toolName} meta={props.block.meta} sessionId={props.sessionId} t={props.t} locale={scope.locale.getSnapshot().active}/>
  if(object(props.block.meta)?.operation==='archive_batch'||object(props.block.meta)?.kind==='aidb_batch_candidates')return <AidbBatch meta={props.block.meta} sessionId={props.sessionId} t={props.t} read={read} save={save} locale={scope.locale.getSnapshot().active}/>
  if(object(props.block.meta)?.operation==='archive')return <AidbArchive meta={props.block.meta} sessionId={props.sessionId} t={props.t} read={read} save={save} locale={scope.locale.getSnapshot().active}/>
  if(props.toolName==='aidb_export')return <AidbExport meta={props.block.meta} sessionId={props.sessionId} read={read} save={save} locale={scope.locale.getSnapshot().active}/>
  return <AidbResult save={save} locale={scope.locale.getSnapshot().active} meta={props.block.meta} sessionId={props.sessionId} t={props.t} read={read}/>
 }
 for(const key of ['aidb_bind','aidb_query','aidb_result','aidb_detail','aidb_archive_vasp','aidb_export','aidb_archive_batch','aidb_archive_batch_retry','aidb_archive_batch_receipt','aidb_record_vasp_task','aidb_prepare_finetune','aidb_confirm_finetune']){
  ctx.slots.inject('tool.call.toolview',()=>ctx.slots.register({name:'tool.call.toolview',key,locale:'aidb'},View))
 }
 })
}
