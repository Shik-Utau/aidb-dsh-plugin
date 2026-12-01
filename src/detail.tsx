/** Complete scientific detail presentation; full JSON retains every returned field. */
import React from 'react'
import { AidbCard, AidbId, aidbValue } from './ui.tsx'
import { StructureViewer } from './structure-viewer.tsx'
type Obj=Record<string,unknown>
const obj=(v:unknown):Obj=>v!==null&&typeof v==='object'&&!Array.isArray(v)?v as Obj:{}
const show=(v:unknown)=>v===undefined?'Not provided / 未保存':v===null?'Unknown / 未知':typeof v==='object'?JSON.stringify(v,null,2):aidbValue(v,'en')===aidbValue(v,'zh')?aidbValue(v,'en'):aidbValue(v,'en')+' / '+aidbValue(v,'zh')
function Section({title,rows}:{title:string;rows:[string,unknown][]}){
 return <details open><summary>{title}</summary><dl>{rows.map(([key,value])=><React.Fragment key={key}><dt>{key}</dt><dd><pre style={{whiteSpace:'pre-wrap',maxHeight:280,overflow:'auto'}}>{show(value)}</pre></dd></React.Fragment>)}</dl></details>
}
/** Render every existing detail group without treating omitted facts as absent data. */
export function AidbDetail({record:r,locale}:{record:Obj;locale:string}){
 const meta=obj(r.source_metadata),f=obj(meta.vasp_facts),method=obj(f.method),sampling=obj(f.sampling),labels=obj(f.labels),source=obj(f.source),initial=obj(f.initial_structure),params=obj(r.calculation_parameters)
 const nonMD=r.calculation_type&&r.calculation_type!=='molecular_dynamics'
 const temperature=(key:string)=>nonMD?'not_applicable':sampling[key]
 return <AidbCard data-aidb-detail={String(r.record_id)}>
  <h3>{show(r.formula_reduced)} · <AidbId value={String(r.record_id)}/></h3>
  <p>Fresh unique ID read / 按 ID 新鲜读回。Label presence: training suitability not assessed / 标签存在性不代表训练适用性。</p>
  <div style={{display:'flex',flexWrap:'wrap',gap:'1rem'}}>
   <StructureViewer structure={r.structure} frame="final" locale={locale}/>
   <StructureViewer structure={initial.structure} frame="initial" locale={locale}/>
  </div>
  <Section title="Structure and sampling / 结构与采样" rows={[
   ['Final phase / 末帧晶相',f.phase],['Final space group / 末帧空间群',f.spacegroup??obj(f.symmetry).symbol],['Final symmetry evidence',f.symmetry],
   ['Atoms',r.nsites],['Final structure / ordered fractional sites',r.structure],['Initial space group',initial.spacegroup],['Initial symmetry evidence',initial.symmetry],['Initial source / status',initial.source??initial.unknown_reason],['Initial structure',initial.structure],
   ['Calculation type',r.calculation_type],['Ensemble',temperature('ensemble')],['Target start (K)',temperature('target_start_kelvin')],['Target end (K)',temperature('target_end_kelvin')],['Observed temperature (K)',temperature('observed_temperature_kelvin')],['Time step (fs)',temperature('step_fs')],
   ['Cell mode',sampling.cell_mode],['Source ionic steps',sampling.source_ionic_steps],['Planned steps',sampling.planned_ionic_steps],['Stored scope',sampling.stored_scope],['Frame index (0-based)',r.frame_index],['Unknown reasons',sampling.unknown_reasons]]}/>
  <Section title="Method and magnetism / 方法与磁性" rows={[
   ['Program version',method.version??meta.version],['Functional',r.functional],['Functional evidence',method.functional_evidence],['Functional input',method.functional_input],['Functional runtime',method.functional_runtime],['Hubbard U enabled',params.LDAU],['Hubbard U values',r.hubbard_u],['POTCAR',method.potcar_symbols??meta.potcar_symbols],['K points',method.kpoints??meta.kpoints],['Input ENCUT (eV)',method.input_encut_ev??params.ENCUT],['Spin settings',method.spin],['Magnetism',method.magnetism??'not_assessed'],['Projected magnetic moment',r.magmom],['Complete calculation parameters',params]]}/>
  <Section title="Energy, forces and tensors / 能量、力与张量" rows={[
   ['Energy (eV/cell)',r.energy],['Energy definition',labels.energy_definition],['Forces (eV/Å)',r.forces],['Stress',r.stress],['Stress unit',r.stress_unit],['Stress convention',r.stress_convention],['Virial',r.virial],['Virial unit',r.virial_unit],['Electronic convergence',labels.electronic_converged],['Ionic convergence',r.calculation_type==='relaxation'?labels.ionic_converged:r.calculation_type?'not_applicable':null]]}/>
  <Section title="Optional results / 附加结果" rows={[
   ['Charge (oxidation state not established)',r.charge],['Magnetic moment',r.magmom],['Bandgap',r.bandgap],['DOS',r.dos],['Band structure',r.band_structure],['Density (g/cm³)',f.density_g_cm3],['Fermi energy (eV)',f.fermi_energy_ev],['PAW electron population (e/atom; oxidation state not established)',f.paw_population_e_per_atom]]}/>
  <Section title="Source, completion and evidence / 来源及完成证据" rows={[
   ['Source dataset',r.source_dataset],['Source ID',r.source_id],['File SHA-256',source.file_sha256??source.sha256??meta.sha256],['XML/OUTCAR pairing',source.xml_outcar_checks],['Sampling input evidence',sampling.input_evidence],['Ensemble evidence',sampling.ensemble_evidence],['Temperature evidence',sampling.temperature_evidence],['Field evidence',source.field_evidence],['Public output',source.public_source],['Labeling input',source.labeling_input],['EOS member',source.eos_member],['Full VASP facts',f]]}/>
  <details><summary>Complete returned record / 完整字段</summary><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(r,null,2)}</pre></details>
 </AidbCard>
}
