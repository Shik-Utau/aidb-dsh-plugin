/** Archive receipt presentation restores authorized facts before offering fresh details. */
import { AidbCard, AidbId, aidbValue } from './ui.tsx'
import React,{useEffect,useState} from 'react'
import type {AidbSave} from './export.tsx'
import {AidbResult,type AidbReader} from './client.tsx'

type Props={meta:unknown;sessionId:string;t:React.ComponentProps<typeof AidbResult>['t'];read:AidbReader;save?:AidbSave;locale?:string}
const object=(value:unknown):Record<string,unknown>|undefined=>value!==null&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:undefined
/** Restore a durable session/binding receipt; model metadata is only its selector. */
export function AidbArchive({meta,sessionId,t,read,save,locale}:Props){
 const reference=object(meta),receiptId=reference?.receipt_id
 const [receipt,setReceipt]=useState<Record<string,unknown>>(),[error,setError]=useState('')
 const owned=reference?.session_id===sessionId
 useEffect(()=>{
  const controller=new AbortController();setReceipt(undefined);setError('')
  if(owned&&typeof receiptId==='string'){
   void read('archive_receipt',{receipt_id:receiptId},controller.signal).then(value=>{
    if(controller.signal.aborted)return
    const current=object(value)
    if(current?.session_id!==sessionId||current.binding_id!==reference?.binding_id||current.receipt_id!==receiptId){
     setError(typeof current?.message==='string'?current.message:t('foreign'));return
    }
    setReceipt(current)
   }).catch(error=>{if(!controller.signal.aborted)setError(String(error))})
  }
  return ()=>controller.abort()
 },[receiptId,sessionId,reference?.binding_id])
 if(!owned)return <p role="status">{typeof reference?.message==='string'?reference.message:t('foreign')}</p>
 if(error)return <p role="status">{error}</p>
 if(!receipt)return <p role="status">{typeof receiptId==='string'?t('pending'):String(reference?.message??reference?.status??t('unavailable'))}</p>
 const result=object(receipt.result)
 const verified=receipt.readback_verified===true&&(receipt.status==='saved'||receipt.status==='existing')
 return <AidbCard data-aidb-archive-status={String(receipt.status)}>
  <h3>{t('archive')}</h3>
  <p role="status"><span className="aidb-pill">{aidbValue(receipt.status,locale)}</span> · readback_verified: {aidbValue(receipt.readback_verified,locale)}</p>
  {typeof receipt.message==='string'&&<p>{receipt.message}</p>}
  <pre>{JSON.stringify({source_directory:receipt.source_directory,record_id:receipt.record_id,source_id:receipt.source_id,
   frame_index:receipt.frame_index,calculation_type:receipt.calculation_type,database_status:receipt.database_status,
   mismatches:receipt.mismatches,candidate_ids:receipt.candidate_ids},null,2)}</pre>
  {verified&&result&&<AidbResult save={save} locale={locale} meta={result} sessionId={sessionId} t={t} read={read}/>}
 </AidbCard>
}
