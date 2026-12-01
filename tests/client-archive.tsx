/** Archive card rehydrates receipt and opens independently read details. */
import assert from 'node:assert/strict'
import React,{act} from 'react'
import {createRoot} from 'react-dom/client'
import {JSDOM} from 'jsdom'
import {AidbArchive} from '../src/archive.tsx'
import {en,type AidbReader} from '../src/client.tsx'
export async function checkArchive(meta:unknown,read:AidbReader,sessionId='real-host-session'){
 const dom=new JSDOM('<div id="root"></div>',{url:'http://host'})
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})
 const container=document.getElementById('root')!,root=createRoot(container)
 const wait=async(predicate:()=>boolean)=>{
  for(let i=0;i<300;i++){await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20))});if(predicate())return}
  throw new Error('Archive card did not finish: '+container.textContent)
 }
 const render=async()=>{await act(async()=>root.render(<AidbArchive meta={meta} sessionId={sessionId} t={key=>en[key]} read={read}/>))}
 try{
  await render();await wait(()=>!!container.querySelector('[data-aidb-archive-status="saved"]'))
  assert.ok(container.textContent?.includes('readback_verified'))
  await wait(()=>container.querySelectorAll('tbody tr').length===1)
  const detail=container.querySelector('tbody button') as HTMLButtonElement
  await act(async()=>detail.click());await wait(()=>!!container.querySelector('[data-aidb-detail]'))
  assert.ok(container.textContent?.includes('eV/cell'))
  await act(async()=>root.render(null));await render()
  await wait(()=>!!container.querySelector('[data-aidb-archive-status="saved"]'))
  await act(async()=>root.render(<AidbArchive meta={meta} sessionId="foreign" t={key=>en[key]} read={read}/>))
  assert.ok(container.textContent?.includes('another session'))
  console.log('PASS archive Client: durable receipt, verified saved, fresh detail, remount, foreign refusal')
 }finally{await act(async()=>root.unmount());dom.window.close()}
}
