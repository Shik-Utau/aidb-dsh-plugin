/** Keyless client regression runner with deterministic read fixtures; no Python or HTTP. */
import assert from 'node:assert/strict'
import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {JSDOM} from 'jsdom'
import {AidbList,en,type AidbReader} from '../src/client.tsx'
import {aidbValue} from '../src/ui.tsx'
import {checkClient} from './client-smoke.tsx'
import {checkDetails} from './client-details.tsx'
import {checkArchive} from './client-archive.tsx'
import {checkBatch} from './client-batch.tsx'
import {checkExports} from './client-exports.tsx'

const session_id='remote-session',binding_id='binding',result_id='result'
const structure={lattice:{matrix:[[4,0,0],[0,4,0],[0,0,4]]},sites:[{species:[{element:'Si',occu:1}],abc:[0,0,0],label:'Si'}]}
const records=['original','independent','unknown'].map(record_id=>({record_id,formula_reduced:'Si',functional:'PBE',calculation_type:'static',structure,stress_convention:'tensile_positive',calculation_parameters:{LDAU:false},source_metadata:{vasp_facts:{sampling:{ensemble:'not_applicable'}}}}))
const page={status:'complete',session_id,binding_id,result_id,records,matched_count:3,duplicates:1,conditions:{functional:'PBE'}}
await checkClient({...page,session_id:'real-host-session'})
const id='0123456789abcdef0123456789abcdef'
const html=renderToStaticMarkup(<AidbList meta={{...page,records:[{...records[0],record_id:id}]}} sessionId={session_id} t={key=>en[key]} onDetail={()=>{}}/>)
const dom=new JSDOM(html)
assert.equal(dom.window.document.querySelector('button')?.textContent,'Details')
assert.equal(dom.window.document.querySelector('button')?.getAttribute('aria-label'),'Details '+id)
assert.equal(dom.window.document.querySelector('code')?.title,result_id)
assert.ok(dom.window.document.querySelector(`code[title="${id}"]`)?.textContent?.includes('…'))
assert.ok(dom.window.document.querySelector('tbody')?.textContent?.includes('Not applicable'))
assert.ok(dom.window.document.querySelector('tbody')?.textContent?.includes('No'))
assert.equal(dom.window.document.querySelectorAll('th[scope="col"]').length,10)
assert.equal(aidbValue('not_applicable','zh'),'不适用')
assert.equal(aidbValue(false,'zh'),'否')
dom.window.close()

let repaired=false
const archive={operation:'archive',session_id,binding_id,receipt_id:'receipt',status:'saved',readback_verified:true,result:{...page,records:[records[0]]}}
const batch={operation:'archive_batch',session_id,binding_id,batch_id:'batch'}
const file={file_id:'file',filename:'POSCAR-original',media_type:'text/plain',bytes:2,sha256:'fixture-hash',format:'poscar',record_id:'original'}
const exported={status:'complete',session_id,binding_id,export_id:'export',record_id:'original',files:[file]}
const read:AidbReader=async(operation,args)=>{
 switch(operation){
  case 'result':return {...page,result_id:args.result_id,records:args.result_id==='archive-result'?[records[0]]:records}
  case 'detail':return {...page,result_id:'detail-result',expanded_record_id:args.record_id}
  case 'content':return {...page,result_id:args.result_id,record_id:args.record_id,offset:0,next_offset:null,text:JSON.stringify(records.find(r=>r.record_id===args.record_id))}
  case 'archive_receipt':return {...archive,status:args.receipt_id==='existing'?'existing':'saved',receipt_id:args.receipt_id,result:{...page,result_id:'archive-result'}}
  case 'archive_batch_receipt':return {...batch,status:repaired?'complete':'partial',summary:{total:2,saved:1,failed:repaired?0:1},items:[{index:1,record_id:'original',readback_verified:true,receipt_id:'existing'},{index:2,status:repaired?'saved':'invalid_output'}]}
  case 'export_receipt':return exported
  case 'export_file':return {...exported,...file,offset:0,next_offset:null,base64:btoa('Si')}
  default:throw new Error('Unexpected UI read: '+operation)
 }
}
console.log('Running existing interactive UI checks with fixture reads (no real RPC).')
await checkDetails(page,read)
await checkArchive(archive,async(operation,args,signal)=>operation==='result'?{...page,result_id:args.result_id,records:[records[0]]}:read(operation,args,signal),session_id)
await checkBatch(batch,read,async()=>{repaired=true},session_id)
await checkExports(exported,read)
console.log('PASS client UI fixtures: compact accessible IDs, friendly values, all 12 registrations, read-only summaries and original interaction checks')
