/** Durable export card and original-byte downloads through the AIDB owner. */
import { AidbCard, AidbId } from './ui.tsx'
import React,{useEffect,useRef,useState} from 'react'
import type {FileActionSource,FileSaveResult} from '@deepseek-ai/dsh-client-ui-file-actions/client'
import type {AidbReader} from './client.tsx'
import type {JsonValue} from '@deepseek-ai/dsh-util-values'

const copy={en:{title:'AIDB export',download:'Download',generated:'Files generated',requested:'Download requested',saved:'Saved',cancelled:'Cancelled',refresh:'Refresh export',pending:'Reading export…',foreign:'Export identity mismatch',formats:'Formats',export:'Export selected record',training:'EXTXYZ label admission does not establish training suitability.',unavailable:'Export unavailable'},
 zh:{title:'AIDB 导出',download:'下载',generated:'文件已生成',requested:'已请求下载',saved:'原生保存完成',cancelled:'已取消',refresh:'刷新导出',pending:'正在读取导出…',foreign:'导出身份不匹配',formats:'格式',export:'导出所选记录',training:'EXTXYZ 标签门槛不表示已核实训练适用性。',unavailable:'导出不可用'}}
function object(value:unknown):Record<string,unknown>|undefined{return value!==null&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:undefined}
/** File save is supplied by the host's actual fileActions service. */
export type AidbSave=(source:FileActionSource)=>Promise<FileSaveResult>
interface ExportFile {file_id:string;filename:string;media_type:string;bytes:number;sha256:string;format:string;record_id:string}
function filesOf(value:Record<string,unknown>):ExportFile[]{
 if(!Array.isArray(value.files))throw new Error('Invalid export files')
 return value.files.map(item=>{const f=object(item);if(!f||typeof f.file_id!=='string'||typeof f.filename!=='string'||typeof f.media_type!=='string'||typeof f.bytes!=='number'||typeof f.sha256!=='string'||typeof f.format!=='string'||typeof f.record_id!=='string')throw new Error('Invalid file receipt');return {file_id:f.file_id,filename:f.filename,media_type:f.media_type,bytes:f.bytes,sha256:f.sha256,format:f.format,record_id:f.record_id}})
}
/** Restore and revalidate the same receipt on mount, refresh and each byte read. */
export function AidbExport({meta,sessionId,read,save,locale}:{meta:unknown;sessionId:string;read:AidbReader;save:AidbSave;locale:string}){
 const t=copy[locale.startsWith('zh')?'zh':'en'],reference=object(meta)
 const [receipt,setReceipt]=useState<Record<string,unknown>>(),[status,setStatus]=useState(''),[busy,setBusy]=useState(false)
 const active=useRef<AbortController>(),revision=useRef(0)
 const valid=reference?.session_id===sessionId&&typeof reference.export_id==='string'&&typeof reference.record_id==='string'
 const validate=(value:unknown)=>{
  const data=object(value)
  if(!data||!['complete','partial','unavailable'].includes(String(data.status)))throw new Error(String(data?.message??data?.status??t.unavailable))
  if(data.session_id!==sessionId||data.binding_id!==reference?.binding_id||data.export_id!==reference?.export_id||data.record_id!==reference?.record_id)throw new Error(t.foreign)
  return data
 }
 const args=()=>({export_id:String(reference?.export_id),record_id:String(reference?.record_id)})
 const load=async()=>{
  active.current?.abort();const controller=new AbortController();active.current=controller;const token=++revision.current
  setReceipt(undefined);setBusy(true);setStatus(t.pending)
  try{const value=validate(await read('export_receipt',args(),controller.signal));filesOf(value);if(token===revision.current){setReceipt(value);setStatus(t.generated)}}
  catch(error){if(token===revision.current&&!controller.signal.aborted)setStatus(String(error))}
  finally{if(token===revision.current)setBusy(false)}
 }
 useEffect(()=>{if(valid)void load();return()=>{active.current?.abort();revision.current++}},[reference?.export_id,reference?.binding_id,sessionId])
 const download=async(file:ExportFile)=>{
  const controller=new AbortController();active.current?.abort();active.current=controller;const token=++revision.current
  setBusy(true);setStatus(t.pending)
  try{
   const result=await save({url:'',name:file.filename,mediaType:file.media_type,read:async signal=>{
    const combined=AbortSignal.any([signal,controller.signal]);const chunks:Uint8Array<ArrayBuffer>[]=[];let offset=0
    while(true){
     const chunk=validate(await read('export_file',{...args(),file_id:file.file_id,offset},combined))
     if(chunk.file_id!==file.file_id||chunk.filename!==file.filename||chunk.media_type!==file.media_type||chunk.bytes!==file.bytes||chunk.sha256!==file.sha256||chunk.offset!==offset||typeof chunk.base64!=='string')throw new Error(t.foreign)
     const binary=atob(chunk.base64),bytes=new Uint8Array(binary.length)
     for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i)
     chunks.push(bytes);offset+=bytes.length
     if(offset>file.bytes)throw new Error('Invalid byte count')
     if(chunk.next_offset===null)break
     if(chunk.next_offset!==offset||!bytes.length)throw new Error('Invalid byte continuation')
    }
    if(offset!==file.bytes)throw new Error('Incomplete file')
    return new Blob(chunks,{type:file.media_type})
   }})
   if(token===revision.current)setStatus(result.status==='saved'?t.saved+': '+result.path:result.status==='requested'?t.requested:t.cancelled)
  }catch(error){if(token===revision.current&&!controller.signal.aborted)setStatus(String(error))}
  finally{if(token===revision.current)setBusy(false)}
 }
 if(!valid)return <p role="status">{String(reference?.message??t.unavailable)}</p>
 return <AidbCard aria-label={t.title}><h3>{t.title}</h3><p><AidbId value={String(reference.record_id)}/></p>
  <p role="status">{status}</p><button type="button" disabled={busy} onClick={()=>void load()}>{t.refresh}</button>
  {receipt&&<><p>{String(receipt.status)} · {String(receipt.export_id)}</p><ul>{filesOf(receipt).map(file=><li key={file.file_id}><button type="button" data-file-id={file.file_id} disabled={busy} onClick={()=>void download(file)}>{t.download} {file.filename}</button> · {file.media_type} · {file.bytes} B · <code>{file.sha256}</code></li>)}</ul>
   <pre>{JSON.stringify(receipt.issues,null,2)}</pre><p>{t.training}</p></>}
 </AidbCard>
}
/** User-selected formats are explicit; the public export operation owns EXTXYZ companions. */
export function AidbExportSelection({recordId,resultId,bindingId,sessionId,read,save,locale}:{recordId:string;resultId:string;bindingId:string;sessionId:string;read:AidbReader;save:AidbSave;locale:string}){
 const t=copy[locale.startsWith('zh')?'zh':'en'],[formats,setFormats]=useState<string[]>(['extxyz']),[meta,setMeta]=useState<unknown>(),[status,setStatus]=useState(''),[busy,setBusy]=useState(false)
 const active=useRef<AbortController>(),revision=useRef(0)
 useEffect(()=>{active.current?.abort();revision.current++;setMeta(undefined);setStatus('');setBusy(false);return()=>{active.current?.abort();revision.current++}},[recordId,resultId,bindingId,sessionId])
 const run=async()=>{active.current?.abort();const controller=new AbortController();active.current=controller;const token=++revision.current;setBusy(true);setMeta(undefined);setStatus(t.pending);try{
  const value=object(await read('export',{record_id:recordId,result_id:resultId,binding_id:bindingId,formats:formats as JsonValue},controller.signal))
  if(token!==revision.current)return
  if(!value||!['complete','partial','unavailable'].includes(String(value.status)))throw new Error(String(value?.message??value?.status))
  if(value.session_id!==sessionId||value.binding_id!==bindingId||value.record_id!==recordId)throw new Error(t.foreign)
  setMeta(value);setStatus('')
 }catch(error){if(token===revision.current&&!controller.signal.aborted)setStatus(String(error))}finally{if(token===revision.current)setBusy(false)}}
 return <AidbCard><fieldset disabled={busy}><legend>{t.formats}</legend>{['extxyz','poscar','html','temperature'].map(format=><label key={format}><input type="checkbox" checked={formats.includes(format)} onChange={()=>setFormats(values=>values.includes(format)?values.filter(f=>f!==format):[...values,format])}/>{format} </label>)}</fieldset>
 <button type="button" disabled={busy||!formats.length} onClick={()=>void run()}>{t.export} <AidbId value={recordId}/></button><p role="status">{status}</p>
 {meta!==undefined&&<AidbExport meta={meta} sessionId={sessionId} read={read} save={save} locale={locale}/>}</AidbCard>
}
