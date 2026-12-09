'use client';
import { useEffect, useState } from 'react';
import { api, toUrl } from '@/lib/api';
import { useWorkspace } from '@/components/auth-context';
import { Button, Field, Modal, ErrorNotice, Notice } from '@/components/ui';
import { IMPORT_ENTITIES } from '@/lib/branch-policy.mjs';
import styles from './branch-policy.module.css';

export default function BranchCreateLive({mode,branches,onClose,onApplied}){
 const {business}=useWorkspace();
 const [entity,setEntity]=useState('Branches'),[sheets,setSheets]=useState({}),[text,setText]=useState(IMPORT_ENTITIES.Branches.join(',')+'\n');
 const [format,setFormat]=useState('csv'),[workbook,setWorkbook]=useState(null);
 const [source,setSource]=useState(''),[name,setName]=useState(''),[slug,setSlug]=useState(''),[address,setAddress]=useState('');
 const [options,setOptions]=useState({copy_offerings:true,copy_counters:true,copy_policies:true});
 const [review,setReview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
 const [templates,setTemplates]=useState([]),[template,setTemplate]=useState(''),[templateName,setTemplateName]=useState('');
 useEffect(()=>{if(mode!=='template')return;let active=true;api('/configuration/branch-templates/',{params:{business:business.id}}).then(r=>{if(active)setTemplates(r.templates);}).catch(e=>{if(active)setError(e);});return()=>{active=false;};},[mode,business.id]);
 const invalidate=()=>setReview(null);
 async function saveTemplate(){setBusy(true);setError(null);try{const saved=await api('/configuration/branch-templates/',{method:'POST',params:{business:business.id},data:{branch_id:Number(source),name:templateName}});const r=await api('/configuration/branch-templates/',{params:{business:business.id}});setTemplates(r.templates);setTemplate(saved.id);setTemplateName('');invalidate();}catch(e){setError(e);}finally{setBusy(false);}}
 const path=mode==='import'?(format==='xlsx'?'/configuration/import-xlsx/':'/configuration/import/'):mode==='template'?'/configuration/branch-templates/apply/':`/branches/${source}/clone/`;
 const payload=mode==='import'?(format==='xlsx'?{workbook:workbook?.encoded}:{sheets:{...sheets,[entity]:text}}):mode==='template'?{name,slug,address,template_id:template}:{name,slug,address,...options};
 async function run(apply){
   if(busy)return;
   setBusy(true);setError(null);
   try{
     const p=apply?review.payload:payload;
     const result=await api(apply?review.path:path,{method:'POST',params:{business:business.id},data:{...p,apply}});
     if(apply){if(!result.applied)throw new Error('Backend did not confirm the operation.');await onApplied();}
     else setReview({path,payload:p,result});
   }catch(e){setError(e);setReview(null);}finally{setBusy(false);}
 }
 return <Modal open wide onClose={busy?()=>{}:onClose} title={mode==='import'?'Import configuration':mode==='template'?'Create from template':'Clone branch'}>
  <Notice>Review runs server validation without saving records. Apply revalidates everything atomically. New branches remain drafts until explicitly launched.</Notice>
  <ErrorNotice error={error}/>
  {mode==='import'?<div className="stack-form">
   <Field label="File format"><select disabled={busy} value={format} onChange={e=>{setFormat(e.target.value);invalidate();}}><option value="csv">CSV</option><option value="xlsx">Excel workbook (.xlsx)</option></select></Field>
   {format==='xlsx'?<>
    <Field label="Excel workbook" helper="Up to 1.8 MB and 500 combined records. Only supported sheets and text/numeric cells."><input type="file" accept=".xlsx" disabled={busy} onChange={async e=>{const file=e.target.files?.[0];setWorkbook(null);invalidate();if(!file)return;if(file.size>1800000||!file.name.toLowerCase().endsWith('.xlsx')){setError(new Error('Choose an XLSX file up to 1.8 MB.'));return;}setBusy(true);try{const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=16384)binary+=String.fromCharCode(...bytes.subarray(i,i+16384));setWorkbook({name:file.name,encoded:btoa(binary)});}catch(err){setError(err);}finally{setBusy(false);}}}/></Field>
    {workbook&&<p>{workbook.name}</p>}
    <a className="btn btn-outline btn-sm" href={toUrl('/configuration/import-template/',{business:business.id})}>Download Excel template</a>
   </>:<>
   <Field label="Entity"><select disabled={busy} value={entity} onChange={e=>{setSheets(old=>({...old,[entity]:text}));setEntity(e.target.value);setText(sheets[e.target.value]??IMPORT_ENTITIES[e.target.value].join(',')+'\n');invalidate();}}>{Object.keys(IMPORT_ENTITIES).map(x=><option key={x}>{x}</option>)}</select></Field>
   <Field label="CSV file" helper="Up to 256 KB and 500 rows combined. Staff CSV assigns existing scoped members with unchanged roles."><input disabled={busy} type="file" accept=".csv,text/csv" onChange={async e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>256000||!file.name.toLowerCase().endsWith('.csv')){setError(new Error('Choose a CSV file under 256 KB.'));return;}setBusy(true);try{setText(await file.text());invalidate();}catch(err){setError(err);}finally{setBusy(false);}}}/></Field>
   <Field label="CSV contents" helper={IMPORT_ENTITIES[entity].join(', ')}><textarea disabled={busy} rows={6} maxLength={256000} value={text} onChange={e=>{setText(e.target.value);invalidate();}}/></Field>
   <Button size="sm" variant="outline" disabled={busy} onClick={()=>{const a=document.createElement('a');const url=URL.createObjectURL(new Blob([IMPORT_ENTITIES[entity].join(',')+'\r\n'],{type:'text/csv'}));a.href=url;a.download=`queuebee-${entity}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}}>Download CSV template</Button>
   <div>{Object.keys(sheets).filter(x=>x!==entity).map(x=><p key={x}>{x} staged <Button size="sm" variant="outline" disabled={busy} onClick={()=>{setSheets(old=>Object.fromEntries(Object.entries(old).filter(([k])=>k!==x)));invalidate();}}>Remove</Button></p>)}</div>
   </>}
  </div>:<div className="stack-form">
   {mode==='template'&&<>
    <Field label="Branch template"><select disabled={busy} value={template} onChange={e=>{setTemplate(e.target.value);invalidate();}}><option value="">Choose template</option>{templates.map(t=><option key={t.id} value={t.id}>{t.name} ({t.kind})</option>)}</select></Field>
    <Notice>Templates create draft configuration, not live tickets or staffing. Prices and shifts must be checked before launch.</Notice>
    <details><summary>Save an existing branch as a reusable template</summary>
     <Field label="Template name"><input disabled={busy} value={templateName} onChange={e=>setTemplateName(e.target.value)}/></Field>
     <Field label="Source branch for template"><select disabled={busy} value={source} onChange={e=>setSource(e.target.value)}><option value="">Choose branch</option>{branches.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>
     <Button size="sm" variant="outline" disabled={busy||!source||!templateName.trim()} onClick={saveTemplate}>Save reusable template</Button>
    </details>
   </>}
   {mode==='clone'&&<Field label="Source branch"><select disabled={busy} value={source} onChange={e=>{setSource(e.target.value);invalidate();}}><option value="">Choose branch</option>{branches.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select></Field>}
   {[['Name',name,setName],['Slug',slug,setSlug],['Address',address,setAddress]].map(([label,value,set])=><Field label={label} key={label}><input disabled={busy} value={value} onChange={e=>{set(e.target.value);invalidate();}}/></Field>)}
   {mode==='clone'&&Object.keys(options).map(k=><label key={k}><input type="checkbox" disabled={busy} checked={options[k]} onChange={e=>{setOptions(old=>({...old,[k]:e.target.checked}));invalidate();}}/>{k.replaceAll('_',' ')}</label>)}
   <p>Tickets, numbering history, staff assignments and live counter states are never copied.</p>
  </div>}
  <div className={styles.actions}><Button size="sm" disabled={busy||(mode==='clone'&&(!source||!name||!slug))||(mode==='template'&&(!template||!name||!slug))||(mode==='import'&&format==='xlsx'&&!workbook)} onClick={()=>run(false)}>Review on server</Button><Button size="sm" variant="outline" disabled={busy} onClick={onClose}>Close</Button></div>
  {review&&<><p role="status">{review.result.count} validated record(s). No changes saved.</p><div className={styles.import}>{review.result.rows.map((row,i)=><div key={i}>{Object.entries(row).map(([k,v])=>`${k}: ${v}`).join(' · ')}</div>)}</div><Button size="sm" disabled={busy} onClick={()=>run(true)}>Apply validated changes</Button></>}
 </Modal>;
}
