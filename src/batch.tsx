/** Restore batch progress by authorized reference; metadata never supplies row facts. */
import { AidbCard, AidbId, aidbValue } from './ui.tsx'
import React,{useEffect,useState} from 'react'
import type {AidbSave} from './export.tsx'
import {AidbArchive} from './archive.tsx'
import {AidbResult,type AidbReader} from './client.tsx'
type Props={meta:unknown;sessionId:string;t:React.ComponentProps<typeof AidbResult>['t'];read:AidbReader;save?:AidbSave;locale?:string}
const object=(value:unknown):Record<string,unknown>|undefined=>value!==null&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:undefined
/** Display per-input status, counts and the actual archive receipt for fresh details. */
export function AidbBatch({meta,sessionId,t,read,save,locale}:Props){
 const reference=object(meta),batchId=reference?.batch_id,candidates=reference?.kind==='aidb_batch_candidates'
 const [page,setPage]=useState<Record<string,unknown>>(),[error,setError]=useState(''),[offset,setOffset]=useState(0)
 const [revision,setRevision]=useState(0),[selected,setSelected]=useState<string>(),[selectedBatch,setSelectedBatch]=useState<string>()
 const owned=reference?.session_id===sessionId
 useEffect(()=>{
  const controller=new AbortController();setPage(undefined);setError('');setSelected(undefined);setSelectedBatch(undefined)
  if(owned&&(typeof batchId==='string'||candidates)){
   void read('archive_batch_receipt',{...(typeof batchId==='string'?{batch_id:batchId}:{}),offset,limit:20},controller.signal).then(value=>{
    if(controller.signal.aborted)return
    const current=object(value)
    if((candidates?current?.kind!=='aidb_batch_candidates':current?.batch_id!==batchId)||current?.session_id!==sessionId||current?.binding_id!==reference?.binding_id||!Array.isArray(candidates?current?.batches:current?.items)){
     setError(typeof current?.message==='string'?current.message:t('foreign'));return
    }
    setPage(current)
   }).catch(error=>{if(!controller.signal.aborted)setError(String(error))})
  }
  return ()=>controller.abort()
 },[batchId,sessionId,reference?.binding_id,owned,offset,revision,candidates])
 if(!owned)return <p role="status">{typeof reference?.message==='string'?reference.message:t('foreign')}</p>
 if(error)return <p role="status">{error}</p>
 if(!page)return <p role="status">{typeof batchId==='string'||candidates?t('pending'):String(reference?.message??reference?.status??t('unavailable'))}</p>
 if(candidates)return <AidbCard data-aidb-batch-candidates>
  <h3>AIDB batch recovery candidates</h3>
  <p role="status">{String(page.message)}</p>
  <p>Host interruption does not establish whether a write occurred. Explicitly identify the original batch; viewing candidates never retries.</p>
  <button type="button" data-aidb-batch-refresh onClick={()=>setRevision(r=>r+1)}>{t('refresh')}</button>
  <div className="aidb-scroll"><table><thead><tr><th>Batch ID</th><th>Created</th><th>{t('directory')}</th><th>{t('status')}</th><th>{t('attempts')}</th><th>{t('details')}</th></tr></thead>
   <tbody>{(page.batches as unknown[]).map(object).filter((row):row is Record<string,unknown>=>!!row).map(row=><tr key={String(row.batch_id)}>
    <td>{String(row.batch_id)}</td><td>{String(row.created_at??t('unknown'))}</td>
    <td><pre>{JSON.stringify(row.directories,null,2)}</pre>{row.directories_truncated===true&&<p>Preview truncated; open receipt for all original directories.</p>}</td>
    <td>{String(row.status)}<pre>{JSON.stringify(row.summary,null,2)}</pre></td><td>{String(row.attempt_count)}</td>
    <td><button type="button" data-aidb-candidate={String(row.batch_id)} onClick={()=>setSelectedBatch(String(row.batch_id))}>Open batch {String(row.batch_id)}</button></td>
   </tr>)}</tbody></table></div>
  {typeof page.next_offset==='number'&&<button type="button" onClick={()=>setOffset(page.next_offset as number)}>{t('next')}</button>}
  {offset>0&&<button type="button" onClick={()=>setOffset(0)}>{t('first')}</button>}
  {selectedBatch&&<AidbBatch key={selectedBatch} meta={{operation:'archive_batch',batch_id:selectedBatch,session_id:sessionId,binding_id:page.binding_id}} sessionId={sessionId} t={t} read={read} save={save} locale={locale}/>}
 </AidbCard>
 const items=(page.items as unknown[]).map(object).filter((row):row is Record<string,unknown>=>!!row)
 const summary=object(page.summary)
 return <AidbCard data-aidb-batch-status={String(page.status)}>
  <h3>{t('batch')}</h3>
  <p role="status">{String(page.status)}</p>
  <dl>{(['total','saved','existing','failed','unverified','not_executed'] as const).map(key=><React.Fragment key={key}>
   <dt>{t(key)}</dt><dd>{String(summary?.[key]??t('unknown'))}</dd>
  </React.Fragment>)}</dl>
  <button type="button" data-aidb-batch-refresh onClick={()=>setRevision(r=>r+1)}>{t('refresh')}</button>
  <div className="aidb-scroll"><table><thead><tr>
   <th>#</th><th>{t('directory')}</th><th>{t('status')}</th><th>{t('id')}</th><th>{t('attempts')}</th><th>{t('details')}</th>
  </tr></thead><tbody>{items.map(item=><tr key={String(item.index)} data-aidb-batch-item={String(item.index)}>
   <td>{String(item.index)}</td><td>{String(item.directory)}</td>
   <td>{String(item.status)}<br/>readback_verified: {aidbValue(item.readback_verified,locale)}
    {typeof item.message==='string'&&<p>{item.message}</p>}</td>
   <td><AidbId value={String(item.record_id??'—')}/></td>
   <td><details><summary>{String(item.attempt_count??(Array.isArray(item.attempts)?item.attempts.length:0))}</summary><pre>{JSON.stringify(item.attempts,null,2)}</pre></details></td>
   <td>{item.readback_verified===true&&typeof item.receipt_id==='string'&&<button type="button" onClick={()=>setSelected(String(item.receipt_id))}>{t('details')}</button>}</td>
  </tr>)}</tbody></table></div>
  {typeof page.next_offset==='number'&&<button type="button" onClick={()=>setOffset(page.next_offset as number)}>{t('next')}</button>}
  {offset>0&&<button type="button" onClick={()=>setOffset(0)}>{t('first')}</button>}
  <p>{t('retryHint')}</p>
  {selected&&<AidbArchive key={selected} meta={{operation:'archive',receipt_id:selected,session_id:sessionId,binding_id:page.binding_id}} sessionId={sessionId} t={t} read={read} save={save} locale={locale}/>}
 </AidbCard>
}
