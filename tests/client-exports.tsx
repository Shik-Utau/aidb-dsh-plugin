/** Export UI test uses real authorized RPC bytes and the actual dsh browser file actions. */
import assert from 'node:assert/strict'
import React,{act} from 'react'
import {createRoot} from 'react-dom/client'
import {JSDOM} from 'jsdom'
import {BrowserFileActions} from '@deepseek-ai/dsh-client-ui-file-actions/src/client/files.ts'
import {AidbExport} from '../src/export.tsx'
import type {AidbReader} from '../src/client.tsx'
export async function checkExports(meta:unknown,read:AidbReader){
 const dom=new JSDOM('<div id="root"></div>',{url:'http://host'})
 Object.assign(globalThis,{window:dom.window,document:dom.window.document,HTMLElement:dom.window.HTMLElement,IS_REACT_ACT_ENVIRONMENT:true})
 const container=document.getElementById('root')!,root=createRoot(container)
 const actions=new BrowserFileActions(undefined)
 let download='',blob:Blob|undefined
 const previous=URL.createObjectURL,oldRevoke=URL.revokeObjectURL
 URL.createObjectURL=(value:Blob)=>{blob=value;return 'blob:export-test'}
 URL.revokeObjectURL=()=>{}
 dom.window.HTMLAnchorElement.prototype.click=function(){download=this.download}
 const wait=async(predicate:()=>boolean)=>{for(let i=0;i<250;i++){await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20))});if(predicate())return}throw new Error('Export UI: '+container.textContent)}
 const render=async()=>{await act(async()=>root.render(<AidbExport meta={meta} sessionId="remote-session" read={read} save={source=>actions.save(source,'download')} locale="en"/>))}
 try{
  await render();await wait(()=>container.querySelectorAll('button[data-file-id]').length===1)
  for(let i=0;i<2;i++){
   await act(async()=>container.querySelector<HTMLButtonElement>('button[data-file-id]')!.click())
   await wait(()=>!!container.textContent?.includes('Download requested'))
   assert.equal(download,'POSCAR-original')
   assert.ok(blob)
   assert.ok((await blob.text()).includes('Si'))
   assert.ok(!container.textContent?.includes('/tmp/'))
  }
  await act(async()=>root.render(null));await render();await wait(()=>container.querySelectorAll('button[data-file-id]').length===1)
  const native=new BrowserFileActions({save:async()=>({status:'saved',path:'/fixture/native/POSCAR-original'}),readClipboardImage:async()=>{throw new Error('unused')}})
  await act(async()=>root.render(<AidbExport meta={meta} sessionId="remote-session" read={read} save={source=>native.save(source,'download')} locale="en"/>))
  await act(async()=>container.querySelector<HTMLButtonElement>('button[data-file-id]')!.click())
  await wait(()=>!!container.textContent?.includes('Saved: /fixture/native/POSCAR-original'))
  native.dispose()
  console.log('PASS export card: RPC restore, original bytes, actual BrowserFileActions requested, repeat download, remount')
 }finally{await act(async()=>root.unmount());actions.dispose();URL.createObjectURL=previous;URL.revokeObjectURL=oldRevoke;dom.window.close()}
}
