/** Independent AIDB dsh tools. Session identity comes exclusively from ToolExecution.agent. */
import type { Context } from '@deepseek-ai/cordis'
import { defineTool } from '@deepseek-ai/dsh-tools'
import type { ToolRunContext, ParameterSchemaSpec } from '@deepseek-ai/dsh-tools'
import type { JsonValue } from '@deepseek-ai/dsh-util-values'
import type {} from '@deepseek-ai/dsh-working-directory'
import type {} from '@deepseek-ai/dsh-skill'
import z from '@deepseek-ai/schemastery'
import { AidbGateway, type RuntimeConfig, type TrustedContext } from './gateway.ts'
import { bundledSkill } from './bundled-skill.ts'

import { AidbRemote } from './remote-host.ts'

export const name='aidb'
export const inject=['tools']
export interface Config extends Partial<RuntimeConfig> {}
export const Config=z.object({python:z.string().min(1),default_config_path:z.string().min(1),query_timeout:z.number().min(0.001).default(60),finetune_checkpoint:z.string().min(1),finetune_branch:z.string().min(1),finetune_output_root:z.string().min(1),batch_timeout:z.number().min(0.001).default(600)})

/** Derive ownership from the dispatching agent, retaining child-session isolation. */
export function trustedContext(exec: ToolRunContext): TrustedContext | undefined {
  const header=exec.agent?.session.header
  if(!header?.id || !header.cwd) return undefined
  return {session_id:header.id,workspace:header.cwd,...header.parentSession?{parent_session_id:header.parentSession}:{}}
}

/** Register binding, query and persistent-result tools in the real dsh registry. */
export function apply(ctx:Context,config:Config):void {
  const gateway=new AidbGateway(config)
  ctx.effect(()=>()=>gateway.dispose())
  ctx.inject(['skills'], scope => {
    const skill = bundledSkill()
    scope.effect(() => scope.skills.register(skill))
  })
  ctx.inject(['sessions','typert'],scope=>{new AidbRemote(scope,gateway)})
  const tools:[string,string,ParameterSchemaSpec][]=[
    ['prepare_finetune','Prepare DPA finetuning data for a domain. Defaults to PBE without U, formula groups and final 20% validation. Returns a locked plan, e_fr_energy labels and a command; does not train.',
      {domain:{type:'string',required:true},filter:{type:'json',description:'Optional elements, formulas, functional, allow_dft_u and tags filters.'},model:{type:'string',description:'Checkpoint path; omitted uses configured checkpoint.'},branch:{type:'string',description:'Checkpoint branch; omitted uses configured branch.'},steps:{type:'integer'},confirm:{type:'string',description:'Only skip is supported; omitted requires confirmation.'}}],
    ['confirm_finetune','Confirm the latest owned preparation after checking binding and all locked files. Returns the same command on repeated valid confirmation; does not train.',
      {plan_id:{type:'string',required:true}}],
    ['record_vasp_task','Record an upstream VASP task snapshot. Locks the current binding on first notification; archives only succeeded paired outputs. Identity comes from the host.',
      {task_snapshot:{type:'json',required:true,description:'Object: source {provider, task_id}, domain?, status (pending/running/succeeded/failed/cancelled/unknown), result_dir?. The first nonempty domain is locked; succeeded requires a previously locked domain or a nonempty domain in this snapshot.'}}],
    ['bind','Select the current session database. Uses explicitly configured scientific Python and AIDB source.',
      {config_path:{type:'string',required:true,description:'Explicit external AIDB YAML configuration path.'}}],
    ['query','Query the bound AIDB database. Returns a persistent result reference, bounded preview, filtering and deduplication counts.',
      {conditions:{type:'json',required:true,description:'Object filters: record_id, formula, elements, functional, calculation_type, source_dataset, source_id, has_hubbard_u, has_forces, has_stress; domain (exact), formulas (reduced), tags/prototypes (combined tag intersection), allow_dft_u, limit (positive integer, applied after filtering). Also structure_role/spacegroup and target_kelvin postfilters. logical_namespace is forbidden.'},deduplicate:{type:'boolean'}}],
    ['archive_batch','Archive only the explicitly supplied existing VASP directories. Returns per-item verified receipts and accurate partial-success counts; no calculations.',
      {directories:{type:'json',required:true,description:'Explicit JSON array of 1–100 workspace directory strings; never expand or search.'}}],
    ['archive_batch_retry','Explicitly retry unresolved items from an existing batch using its original directories, source validation and binding. Preserves verified successful items.',
      {batch_id:{type:'string',required:true},indices:{type:'json',description:'Optional JSON array of unresolved 1-based item positions; omitted means all unresolved items.'}}],
    ['archive_batch_receipt','Read a bounded owned batch receipt; omit batch_id to list current-binding recovery candidates after host cancellation. Explicitly select an original batch before retrying.',
      {batch_id:{type:'string'},offset:{type:'integer'},limit:{type:'integer'},item_index:{type:'integer'},attempt_offset:{type:'integer'}}],
    ['archive_vasp','Archive one explicitly requested existing VASP result directory in the current workspace. Verifies XML/OUTCAR pairing and convergence, writes under a lock, then independently reads back by ID. Does not run calculations.',
      {directory:{type:'string',required:true,description:'One user-specified existing VASP output directory inside the current workspace.'}}],
    ['detail','Fresh unique read by explicit record ID, or 1-based index in the supplied current result. Summary is bounded; complete fields use its durable result reference.',
      {record_id:{type:'string'},result_id:{type:'string'},index:{type:'integer'},binding_id:{type:'string'}}],
    ['export','Fresh-read the selected record and export requested formats. EXTXYZ also attempts POSCAR and HTML. Returns authorized persistent file references and per-format issues.',
      {record_id:{type:'string'},result_id:{type:'string'},index:{type:'integer'},binding_id:{type:'string'},formats:{type:'json',required:true,description:'Array of extxyz, poscar, html, temperature; duplicates are removed.'}}],
    ['result','Read one page of a persistent result owned by this session and current binding.',
      {result_id:{type:'string',required:true},offset:{type:'integer'},limit:{type:'integer'}}],
  ]
  for(const [operation,description,parameters] of tools){
    ctx.effect(()=>ctx.tools.register(defineTool({
      name:'aidb_'+operation,description,parameters,
      output:{schema:{type:'json'},
        render:(_args,value)=>[{type:'text',text:JSON.stringify(value)}],
        presentationMeta:(_args,value)=>value,
      },
      async execute(args,exec){
        const trusted=trustedContext(exec)
        const workingDirectory=ctx.get('workingDirectory')
        if(trusted && exec.agent && workingDirectory) trusted.workspace=await workingDirectory.ensure(exec.agent,exec.signal)
        return gateway.operate(operation==='archive_vasp'?'archive':operation,(operation==='result'?{...args,summary:true}:args) as JsonValue,trusted,exec.signal)
      },
    })))
  }
}
