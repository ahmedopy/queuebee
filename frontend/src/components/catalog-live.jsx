'use client';
import {useState} from 'react';
import {api,apiAll} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {Button,Field,Panel,Modal,ErrorNotice,Notice,StatusPill} from '@/components/ui';
import styles from './service-workspace.module.css';

function ChoiceList({label,items,ids,onChange,disabled}){
 return <fieldset className={styles.picker}><legend>{label}</legend>{items.map(r=><label className={styles.choice} key={r.id}><input type="checkbox" checked={ids.includes(Number(r.id))} disabled={disabled} onChange={e=>onChange(e.target.checked?[...ids,Number(r.id)]:ids.filter(x=>x!==Number(r.id)))}/>{r.name}</label>)}</fieldset>;
}
function Categories({rows,refresh,canEdit}){
 const [draft,setDraft]=useState(null),[error,setError]=useState(null),[busy,setBusy]=useState(false);
 async function save(){setBusy(true);setError(null);try{const {id,...body}=draft;await api(id?`/service-categories/${id}/`:'/service-categories/',{method:id?'PATCH':'POST',data:body});setDraft(null);await refresh();}catch(e){setError(e);}finally{setBusy(false);}}
 return <Panel title="Service categories" action={canEdit&&<Button size="sm" variant="outline" onClick={()=>setDraft({name:'',parent_id:null,is_active:true})}>Add category</Button>}>
 {rows.map(r=><div className={styles.pickerHeader} key={r.id}><span>{r.parent_id?`${rows.find(p=>p.id===r.parent_id)?.name||'Category'} / `:''}{r.name}</span><StatusPill status={r.is_active?'ACTIVE':'INACTIVE'}/>{canEdit&&<Button size="sm" variant="outline" onClick={()=>setDraft({...r})}>Edit</Button>}</div>)}
 <Modal open={!!draft} title={draft?.id?'Edit category':'New category'} onClose={()=>!busy&&setDraft(null)}>
 {draft&&<div className={styles.stack}><Field label="Name"><input value={draft.name} onChange={e=>setDraft(d=>({...d,name:e.target.value}))}/></Field><Field label="Parent category"><select disabled={!!draft.id} value={draft.parent_id||''} onChange={e=>setDraft(d=>({...d,parent_id:e.target.value?Number(e.target.value):null}))}><option value="">Root category</option>{rows.filter(r=>!r.parent_id&&r.is_active).map(r=><option value={r.id} key={r.id}>{r.name}</option>)}</select></Field><label><input type="checkbox" checked={draft.is_active} onChange={e=>setDraft(d=>({...d,is_active:e.target.checked}))}/> Active</label><ErrorNotice error={error}/><Button loading={busy} disabled={!draft.name.trim()} onClick={save}>Save category</Button></div>}
 </Modal></Panel>;
}
export function CatalogProfilesLive({serviceId,offerings,branches,canEdit,globalAccess}){
 const {data,error,refresh}=useLive(async()=>({master:await api(`/services/${serviceId}/profile/`),
  categories:globalAccess?await apiAll('/service-categories/'):[],
  offerings:await Promise.all(offerings.map(async o=>({offering:o,profile:await api(`/branch-services/${o.id}/profile/`)})))}),[serviceId,offerings.map(x=>x.id).join(','),globalAccess]);
 const [editing,setEditing]=useState(null),[busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
 const [policy,setPolicy]=useState(null);
 const [requirements,setRequirements]=useState(null);
 async function openRequirements(o){setBusy(true);setProblem(null);try{const path=`/branches/${o.branch}/operations/offerings/${o.id}/resources/`;setRequirements({...await api(path),path});}catch(e){setProblem(e);}finally{setBusy(false);}}
 async function saveRequirements(){setBusy(true);setProblem(null);try{await api(requirements.path,{method:"PATCH",data:{revision:requirements.revision,resource_ids:requirements.resource_ids}});setRequirements(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 async function save(){setBusy(true);setProblem(null);try{const {path,revision,price,duration_minutes,category_id,master}=editing;await api(path,{method:'PATCH',data:{revision,price:price===''?null:price,duration_minutes:duration_minutes===''?null:Number(duration_minutes),...(master?{category_id:category_id||null}:{})}});setEditing(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 async function openPolicy(path){setProblem(null);setBusy(true);try{const p=await api(path);const current=path.includes('branch-services')?p.overrides:p.defaults;setPolicy({path,revision:p.revision,capacity:current.capacity??'',timeout:current.timeout??'',schedule:current.schedule?JSON.stringify(current.schedule,null,2):'',effective:p.effective});}catch(e){setProblem(e);}finally{setBusy(false);}}
 async function savePolicy(){setBusy(true);setProblem(null);try{const values={},reset=[];for(const k of ['capacity','timeout','schedule']){if(policy[k]==='')reset.push(k);else values[k]=k==='schedule'?JSON.parse(policy[k]):Number(policy[k]);}await api(policy.path,{method:'PATCH',data:{revision:policy.revision,values,reset}});setPolicy(null);}catch(e){setProblem(e);}finally{setBusy(false);}}
 return <div className={styles.stack}><ErrorNotice error={error||problem} onRetry={refresh}/>
 {data&&<><Panel title="Master price, duration and category"><p>BDT {data.master.price??'Not configured'} · {data.master.duration_minutes??'—'} minutes · {data.categories.find(c=>c.id===data.master.category_id)?.name??(data.master.category_id?`Category #${data.master.category_id}`:'No category')}</p>
 {canEdit&&globalAccess&&<div className={styles.actions}><Button size="sm" onClick={()=>setEditing({...data.master,path:`/services/${serviceId}/profile/`,price:data.master.price??'',duration_minutes:data.master.duration_minutes??'',master:true})}>Edit master</Button><Button size="sm" variant="outline" onClick={()=>openPolicy(`/services/${serviceId}/policy/`)}>Operating policy</Button></div>}</Panel>
 {globalAccess&&<Categories rows={data.categories} refresh={refresh} canEdit={canEdit}/>}
 <Panel title="Branch price and duration overrides" subtitle="Blank overrides inherit the master value. Zero price is an explicit override.">
 {data.offerings.map(({offering:o,profile:p})=><div className={styles.pickerHeader} key={o.id}><span>{branches.find(b=>Number(b.id)===Number(o.branch))?.name||`Branch ${o.branch}`}</span><strong>BDT {p.effective.price??'—'} · {p.effective.duration_minutes??'—'} min</strong>{canEdit&&<div className={styles.actions}><Button size="sm" variant="outline" onClick={()=>setEditing({path:`/branch-services/${o.id}/profile/`,revision:p.revision,price:p.overrides.price??'',duration_minutes:p.overrides.duration_minutes??'',master:false})}>Edit override</Button><Button size="sm" variant="outline" onClick={()=>openPolicy(`/branch-services/${o.id}/policy/`)}>Policy</Button><Button size="sm" variant="outline" disabled={busy} onClick={()=>openRequirements(o)}>Required resources</Button></div>}</div>)}
 </Panel></>}
 <Modal open={!!editing} title="Service pricing and duration" onClose={()=>!busy&&setEditing(null)}>{editing&&<div className={styles.stack}>
 <Field label="Price (BDT)"><input type="number" min="0" step="0.01" value={editing.price} onChange={e=>setEditing(d=>({...d,price:e.target.value}))}/></Field>
 <Field label="Duration (minutes)"><input type="number" min="1" value={editing.duration_minutes} onChange={e=>setEditing(d=>({...d,duration_minutes:e.target.value}))}/></Field>
 {editing.master&&<Field label="Category"><select value={editing.category_id||''} onChange={e=>setEditing(d=>({...d,category_id:e.target.value?Number(e.target.value):null}))}><option value="">No category</option>{data.categories.filter(c=>c.is_active||c.id===editing.category_id).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>}
 <ErrorNotice error={problem}/><Button loading={busy} onClick={save}>Save configuration</Button></div>}</Modal>
 <Modal open={!!requirements} title="Service resource requirements" onClose={()=>!busy&&setRequirements(null)}>{requirements&&<div className={styles.stack}><Notice>These resources are reserved with qualified staff shifts. Existing commitments must remain valid.</Notice><ChoiceList label="Resources in this branch" items={requirements.resources.filter(r=>r.is_active||requirements.resource_ids.includes(r.id))} ids={requirements.resource_ids} disabled={busy} onChange={ids=>setRequirements(r=>({...r,resource_ids:ids}))}/><ErrorNotice error={problem}/><Button loading={busy} onClick={saveRequirements}>Save requirements</Button></div>}</Modal>
 <Modal open={!!policy} title="Service operating policy" onClose={()=>!busy&&setPolicy(null)}>{policy&&<div className={styles.stack}>
 <Notice>Blank values reset this override. The managed queue checks effective operating rules.</Notice>
 <Field label="Capacity"><input type="number" min="1" value={policy.capacity} onChange={e=>setPolicy(p=>({...p,capacity:e.target.value}))}/></Field>
 <Field label="Timeout (minutes)"><input type="number" min="1" value={policy.timeout} onChange={e=>setPolicy(p=>({...p,timeout:e.target.value}))}/></Field>
 <Field label="Weekly schedule (JSON)" helper="Seven day records: day, open, from, to, last. Empty inherits the parent."><textarea rows={8} value={policy.schedule} onChange={e=>setPolicy(p=>({...p,schedule:e.target.value}))}/></Field><ErrorNotice error={problem}/><Button loading={busy} onClick={savePolicy}>Save policy</Button></div>}</Modal>
 </div>;
}
const EMPTY_PACKAGE={name:'',service_ids:[],branch_ids:[],discount_type:'fixed',discount_value:'0',valid_from:null,valid_until:null,display_order:1,highlighted:false,is_active:true};
export function PackagesLive({branches,services,branchId,canEdit}){
 const {data,error,refresh}=useLive(()=>apiAll('/service-packages/',{branch:branchId}),[branchId]);
 const [draft,setDraft]=useState(null),[problem,setProblem]=useState(null),[busy,setBusy]=useState(false),[quote,setQuote]=useState(null);
 async function save(){setBusy(true);setProblem(null);try{const {id,...body}=draft;await api(id?`/service-packages/${id}/`:'/service-packages/',{method:id?'PATCH':'POST',data:body});setDraft(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 async function price(r,id){setBusy(true);setProblem(null);try{setQuote(await api(`/service-packages/${r.id}/branches/${id}/quote/`));}catch(e){setProblem(e);}finally{setBusy(false);}}
 return <Panel title="Packages & offers" action={canEdit&&<Button size="sm" onClick={()=>setDraft({...EMPTY_PACKAGE,branch_ids:branchId?[Number(branchId)]:[]})}>Add package</Button>}>
 <ErrorNotice error={error||problem} onRetry={refresh}/>
 {data?.map(r=><div className={styles.pickerHeader} key={r.id}><strong>{r.name}</strong><span>{r.service_ids.length} services · {r.discount_value} {r.discount_type}</span><StatusPill status={r.is_active?'ACTIVE':'INACTIVE'}/>
 <select aria-label={`Quote ${r.name}`} value="" disabled={busy} onChange={e=>price(r,e.target.value)}><option value="">Branch quote</option>{branches.filter(b=>r.branch_ids.includes(Number(b.id))).map(b=><option value={b.id} key={b.id}>{b.name}</option>)}</select>
 {canEdit&&<Button size="sm" variant="outline" onClick={()=>setDraft({...r})}>Edit</Button>}</div>)}
 {quote&&<Notice>Branch #{quote.branch_id}: BDT {quote.total??'—'} · {quote.duration_minutes??'—'} min. {quote.reasons.join(', ')}</Notice>}
 <Modal open={!!draft} wide title={draft?.id?'Edit package':'Create package'} onClose={()=>!busy&&setDraft(null)}>
 {draft&&<div className={styles.stack}><Field label="Name"><input value={draft.name} onChange={e=>setDraft(d=>({...d,name:e.target.value}))}/></Field>
 <div className={styles.split}><ChoiceList label="Services" items={services} ids={draft.service_ids} onChange={v=>setDraft(d=>({...d,service_ids:v}))} disabled={busy}/><ChoiceList label="Branches" items={branches} ids={draft.branch_ids} onChange={v=>setDraft(d=>({...d,branch_ids:v}))} disabled={busy}/></div>
 <Field label="Discount type"><select value={draft.discount_type} onChange={e=>setDraft(d=>({...d,discount_type:e.target.value}))}><option value="fixed">Fixed</option><option value="percentage">Percentage</option></select></Field>
 <Field label="Discount value"><input type="number" min="0" step=".01" value={draft.discount_value} onChange={e=>setDraft(d=>({...d,discount_value:e.target.value}))}/></Field>
 {['valid_from','valid_until'].map(k=><Field key={k} label={k.replaceAll('_',' ')}><input type="date" value={draft[k]||''} onChange={e=>setDraft(d=>({...d,[k]:e.target.value||null}))}/></Field>)}
 <Field label="Display order"><input type="number" min="1" value={draft.display_order} onChange={e=>setDraft(d=>({...d,display_order:Number(e.target.value)}))}/></Field>
 {['highlighted','is_active'].map(k=><label key={k}><input type="checkbox" checked={draft[k]} onChange={e=>setDraft(d=>({...d,[k]:e.target.checked}))}/>{k.replaceAll('_',' ')}</label>)}
 <ErrorNotice error={problem}/><Button loading={busy} disabled={!draft.name||draft.service_ids.length<2||!draft.branch_ids.length} onClick={save}>Save package</Button></div>}
 </Modal>
 </Panel>;
}
