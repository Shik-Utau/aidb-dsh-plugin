/** Component evidence and real dsh slot registration; this is not a browser E2E test. */
import React from 'react'
import assert from 'node:assert/strict'
import { renderToStaticMarkup } from 'react-dom/server'
import { Context } from '@deepseek-ai/cordis'
import { SlotRegistry } from '@deepseek-ai/dsh-client-ui-renderer/src/client/registry.ts'
import type { PropsRenderSlots } from '@deepseek-ai/dsh-client-ui-slots'
import { BrowserFileActions } from '@deepseek-ai/dsh-client-ui-file-actions/src/client/files.ts'
import { AidbList, apply, en } from '../src/client.tsx'

export async function checkClient(meta:unknown):Promise<void>{
  const html=renderToStaticMarkup(<AidbList meta={meta} sessionId="real-host-session" t={key=>en[key as keyof typeof en]??key}/>)
  for(const id of ['original','independent','unknown']) assert.ok(html.includes(id),html)
  assert.ok(html.includes('type="radio"'),html)
  assert.ok(html.includes('Deduplicated'),html)
  const foreign=renderToStaticMarkup(<AidbList meta={meta} sessionId="foreign-session" t={key=>en[key as keyof typeof en]??key}/>)
  assert.ok(!foreign.includes('type="radio"'))
  const ctx=new Context()
  try{
    new SlotRegistry(ctx)
    ctx.provide('fileActions',new BrowserFileActions(undefined))
    ctx.provide('locale',{register:()=>()=>{},getSnapshot:()=>({active:'en'})} as unknown as Context['locale'])
    ctx.slots.register({name:'root',children:{'tool.call.toolview':{kind:'keyed',scope:'session'}}},(_props:PropsRenderSlots<'tool.call.toolview'>)=>null)
    ctx.provide('remote',{$mount:async()=>async()=>{}} as unknown as Context['remote'])
    ctx.provide('remote.aidb',{read:async()=>({ok:false})} as never)
    await ctx.plugin({apply,inject:['slots','locale','remote']})
    const entries=ctx.slots.entries('tool.call.toolview')
    assert.equal(entries.length,12)
    for(const toolName of ['aidb_record_vasp_task','aidb_prepare_finetune','aidb_confirm_finetune']){
      const entry=entries.find(entry=>entry.options.key===toolName)
      assert.ok(entry)
      const View=entry.component as React.ComponentType<Record<string,unknown>>
      const meta={session_id:'real-host-session',archived:false,reason:'running',status:'prepared',confirmation_state:'pending_confirmation',plan_id:'0123456789abcdef0123456789abcdef',command:'dp --pt train input.json',frames:[{}],artifacts:[{}]}
      const props={toolName,phase:'result',sessionId:'real-host-session',block:{meta},t:(key:keyof typeof en)=>en[key]}
      const card=renderToStaticMarkup(<View {...props}/>)
      assert.ok(card.includes('data-aidb-summary="'+toolName+'"'))
      assert.ok(!card.includes('<button'))
      assert.ok(card.includes(toolName==='aidb_record_vasp_task'?'No':'Awaiting confirmation'))
      const foreign=renderToStaticMarkup(<View {...props} sessionId="foreign"/>)
      assert.ok(foreign.includes(en.foreign))
      assert.ok(!foreign.includes('dp --pt train'))
    }
  }finally{await ctx.fiber.dispose()}
  console.log('Client: real slot registration, persisted-meta table and foreign-session rejection passed (component render).')
}
