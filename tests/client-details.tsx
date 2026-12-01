/** Interactive component test uses actual Remote reader supplied by the RPC smoke. */
import assert from 'node:assert/strict'
import React, {act} from 'react'
import {createRoot} from 'react-dom/client'
import {JSDOM} from 'jsdom'
import { AidbResult, en, type AidbReader } from '../src/client.tsx'
export async function checkDetails(meta:unknown,read:AidbReader){
 const dom=new JSDOM('<div id="root"></div>',{url:'http://host'})
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})
 Object.defineProperty(dom.window.HTMLCanvasElement.prototype,'getContext',{value:()=>null})
 const container=document.getElementById('root')!,root=createRoot(container)
 const wait=async(predicate:()=>boolean)=>{
  for(let i=0;i<250;i++){await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20))});if(predicate())return}
  throw new Error('Client did not finish: '+container.textContent)
 }
 const render=async()=>{await act(async()=>root.render(<AidbResult meta={meta} sessionId="remote-session" t={key=>en[key]} read={read}/>))}
 const click=async(label:string)=>{const button=Array.from(container.querySelectorAll('button')).find(b=>(b.getAttribute('aria-label')??b.textContent)===label);assert.ok(button,container.textContent??'');await act(async()=>button.click())}
 try{
  await render();await wait(()=>container.querySelectorAll('tbody tr').length===3)
  await click('Details original');await wait(()=>!!container.querySelector('[data-aidb-detail="original"]'))
  assert.ok(container.textContent?.includes('eV/cell'))
  assert.match(container.querySelector('[data-aidb-structure="final"] [role="status"]')?.textContent??'',/viewer is unavailable/)
  assert.ok(container.textContent?.includes('Final structure / ordered fractional sites'))
  assert.ok(container.textContent?.includes('tensile_positive'))
  await click('Close details');assert.equal(container.querySelector('[data-aidb-detail]'),null)
  await click('Details original');await wait(()=>!!container.querySelector('[data-aidb-detail="original"]'))
  await act(async()=>root.render(null))
  await render();await wait(()=>container.querySelectorAll('tbody tr').length===3)
  await click('Refresh list');await wait(()=>!container.textContent?.includes('Reading AIDB…'))
  await click('Details independent');await wait(()=>!!container.querySelector('[data-aidb-detail="independent"]'))
  assert.ok(container.textContent?.includes('Complete returned record'))
  console.log('PASS interactive Client: persisted reference reconstruction, refresh, fresh details, close/reopen, viewer fallback/full fields')
 }finally{await act(async()=>root.unmount());dom.window.close()}
}
