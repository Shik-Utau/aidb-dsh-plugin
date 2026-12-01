/** Durable batch UI: per-item facts, partial summary, fresh details and refresh. */
import assert from 'node:assert/strict'
import React,{act} from 'react'
import {createRoot} from 'react-dom/client'
import {JSDOM} from 'jsdom'
import {AidbBatch} from '../src/batch.tsx'
import {en,type AidbReader} from '../src/client.tsx'
export async function checkBatch(meta:unknown,read:AidbReader,repair:()=>Promise<void>,sessionId='real-host-session'){
 const dom=new JSDOM('<div id="root"></div>',{url:'http://host'})
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})
 const container=document.getElementById('root')!,root=createRoot(container)
 const wait=async(predicate:()=>boolean)=>{
  for(let i=0;i<400;i++){await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20))});if(predicate())return}
  throw new Error('Batch card did not finish: '+container.textContent)
 }
 const render=async()=>{await act(async()=>root.render(<AidbBatch meta={meta} sessionId={sessionId} t={key=>en[key]} read={read}/>))}
 try{
  await render();await wait(()=>!!container.querySelector('[data-aidb-batch-status="partial"]'))
  assert.equal(container.querySelectorAll('[data-aidb-batch-item]').length,2)
  assert.ok(container.textContent?.includes('invalid_output'))
  const details=container.querySelector('[data-aidb-batch-item] button') as HTMLButtonElement
  await act(async()=>details.click());await wait(()=>!!container.querySelector('[data-aidb-archive-status="existing"]'))
  await wait(()=>!!container.querySelector('[data-aidb-archive-status] tbody button'))
  await act(async()=>(container.querySelector('[data-aidb-archive-status] tbody button') as HTMLButtonElement).click())
  await wait(()=>!!container.querySelector('[data-aidb-detail]'))
  assert.ok(container.textContent?.includes('eV/cell'))
  await act(async()=>root.render(null));await render()
  await wait(()=>!!container.querySelector('[data-aidb-batch-status="partial"]'))
  await repair()
  await act(async()=>(container.querySelector('[data-aidb-batch-refresh]') as HTMLButtonElement).click())
  await wait(()=>!!container.querySelector('[data-aidb-batch-status="complete"]'))
  assert.ok(container.textContent?.includes('readback_verified'))
  await act(async()=>root.render(<AidbBatch meta={meta} sessionId="foreign" t={key=>en[key]} read={read}/>))
  assert.ok(container.textContent?.includes('another session'))
  console.log('PASS batch Client: partial items, durable remount, fresh detail, repair/retry refresh, foreign refusal')
 }finally{await act(async()=>root.unmount());dom.window.close()}
}
