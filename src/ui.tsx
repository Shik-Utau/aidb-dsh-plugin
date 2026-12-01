/** Scoped, dependency-free card styling using the host's live theme aliases. */
import React from 'react'

const styles = `
.aidb-card{box-sizing:border-box;min-width:0;max-width:100%;margin:12px 0;padding:16px;border:.5px solid var(--dsw-alias-border-l2);border-radius:var(--dsw-radius-lg,16px);corner-shape:superellipse(1.5);background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font:400 var(--dsh-content-font-size-secondary,13px)/1.6 var(--dsw-font-family,system-ui);overflow-wrap:anywhere}
.aidb-card *{box-sizing:border-box}
.aidb-card h3{margin:0 0 12px;font-size:14px;line-height:1.5;font-weight:500;color:var(--dsw-alias-label-primary)}
.aidb-card p{margin:8px 0;color:var(--dsw-alias-label-secondary)}
.aidb-card [role=status]{white-space:pre-wrap}
.aidb-card button{appearance:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:28px;max-width:100%;margin:4px 4px 4px 0;padding:4px 10px;border:.5px solid var(--dsw-alias-border-l2);border-radius:var(--dsw-radius-sm,8px);corner-shape:superellipse(1.5);background:var(--dsw-alias-bg-layer-1);color:var(--dsw-alias-label-primary);font:inherit;line-height:1.4;text-align:start;cursor:pointer}
.aidb-card button:disabled{opacity:.5;cursor:default}
.aidb-card :is(button,input,summary,[tabindex]):focus-visible{outline:2px solid var(--dsw-alias-link);outline-offset:2px}
.aidb-card input{accent-color:var(--dsw-alias-link);vertical-align:middle;margin:0 6px 0 0;flex-shrink:0}
.aidb-card .aidb-scroll{max-width:100%;overflow-x:auto;padding:2px;border:.5px solid var(--dsw-alias-border-l2);border-radius:var(--dsw-radius-sm,8px);corner-shape:superellipse(1.5);margin:12px 0}
.aidb-card table{width:100%;border-collapse:collapse;text-align:start;font:inherit}
.aidb-card :is(th,td){padding:10px 12px;border-bottom:.5px solid var(--dsw-alias-border-l2);text-align:start;vertical-align:top}
.aidb-card th{white-space:nowrap;word-break:keep-all;font-weight:500;color:var(--dsw-alias-label-secondary);background:var(--dsw-alias-bg-layer-1)}
.aidb-card td{min-width:88px;max-width:280px;word-break:normal}
.aidb-card td:first-child{min-width:44px}
.aidb-card tr:last-child td{border-bottom:0}
.aidb-card tr[aria-selected=true]{background:var(--dsw-alias-bg-layer-1)}
.aidb-card code{font-family:var(--ds-font-family-code,monospace);font-size:12px;overflow-wrap:anywhere}
.aidb-card pre{max-width:100%;max-height:320px;margin:8px 0;padding:10px;background:var(--dsw-alias-bg-layer-1);border-radius:var(--dsw-radius-sm,8px);corner-shape:superellipse(1.5);font:12px/1.6 var(--ds-font-family-code,monospace);white-space:pre-wrap;overflow:auto;overflow-wrap:anywhere;color:var(--dsw-alias-label-secondary)}
.aidb-card details{margin:10px 0;border-top:.5px solid var(--dsw-alias-border-l2);padding-top:10px;min-width:0}
.aidb-card summary{cursor:pointer;color:var(--dsw-alias-label-secondary);font-weight:500;padding:2px;border-radius:var(--dsw-radius-sm,8px)}
.aidb-card dl{display:grid;grid-template-columns:minmax(100px,1fr) minmax(0,3fr);gap:8px 16px;margin:12px 0}
.aidb-card dt{color:var(--dsw-alias-label-secondary)}
.aidb-card dd{margin:0;min-width:0}
.aidb-card dd pre{margin:0}
.aidb-card fieldset{border:.5px solid var(--dsw-alias-border-l2);border-radius:var(--dsw-radius-sm,8px);corner-shape:superellipse(1.5);padding:10px}
.aidb-card label{display:inline-flex;align-items:center;padding:6px 8px 6px 0}
.aidb-card ul{padding-inline-start:20px}
.aidb-card li{margin:8px 0}
.aidb-card .aidb-pills{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0}
.aidb-card .aidb-pill{display:inline-block;padding:2px 8px;border:.5px solid var(--dsw-alias-border-l2);border-radius:999px;corner-shape:round;background:var(--dsw-alias-bg-layer-1);color:var(--dsw-alias-label-secondary);white-space:nowrap;font-size:12px}
.aidb-card .aidb-id{display:flex;flex-direction:column;align-items:flex-start;gap:4px;white-space:nowrap}
@media(hover:hover){.aidb-card button:enabled:hover,.aidb-card summary:hover{background:var(--dsw-alias-interactive-bg-hover)}}
.aidb-card button:enabled:active{background:var(--dsw-alias-interactive-bg-active)}
@media(pointer:coarse){.aidb-card button,.aidb-card summary,.aidb-card label{min-height:36px}}
@media(max-width:480px){.aidb-card{padding:12px}.aidb-card :is(th,td){padding:8px}.aidb-card dl{grid-template-columns:minmax(80px,1fr) minmax(0,2fr);gap:8px}}
`

/** Card styles remain inside client.js so installed bundles need no CSS asset. */
export function AidbCard({children,...props}:React.HTMLAttributes<HTMLElement>){
 return <section {...props} className={['aidb-card',props.className].filter(Boolean).join(' ')}><style>{styles}</style>{children}</section>
}

/** Shorten only long identifiers, preserving the full value for hover and assistive text. */
export function AidbId({value}:{value:string}){
 return <code title={value} aria-label={value}>{value.length>16?value.slice(0,8)+'…'+value.slice(-6):value}</code>
}

/** Format scalar facts without changing raw JSON in evidence disclosures. */
export function aidbValue(value:unknown,locale='en',missing='—'):string{
 const zh=locale.startsWith('zh')
 if(value===undefined||value===null||value==='')return missing
 if(typeof value==='boolean')return value?(zh?'是':'Yes'):(zh?'否':'No')
 const labels:Record<string,[string,string]>={not_applicable:['Not applicable','不适用'],not_assessed:['Not assessed','未评估'],molecular_dynamics:['Molecular dynamics','分子动力学'],static:['Static','静态计算'],relaxation:['Relaxation','结构优化'],prepared:['Prepared','已准备'],pending_confirmation:['Awaiting confirmation','待确认'],confirmed:['Confirmed','已确认'],skipped:['Skipped','已跳过'],pending:['Pending','等待中'],running:['Running','运行中'],succeeded:['Succeeded','已成功'],failed:['Failed','失败'],cancelled:['Cancelled','已取消'],saved:['Saved','已保存'],existing:['Existing','已存在'],complete:['Complete','已完成'],partial:['Partial','部分完成'],unverified:['Unverified','未核实'],not_executed:['Not executed','未执行']}
 if(typeof value==='string')return labels[value]?.[zh?1:0]??value
 if(typeof value==='object')return JSON.stringify(value,null,2)
 return String(value)
}
