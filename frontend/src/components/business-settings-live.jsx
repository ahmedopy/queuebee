'use client';
import { useEffect, useState } from 'react';
import { api, apiAll } from '@/lib/api';
import { useWorkspace } from '@/components/auth-context';
import { Button, Field, Notice, Panel, ErrorNotice } from '@/components/ui';
import styles from './analytics-workspace.module.css';

const TABS = ['General & branding', 'Operating defaults', 'Customer payment', 'Feature availability', 'Audit history'];
const FEATURES = ['Appointments', 'Packages & offers', 'Preferred staff', 'Remote joining', 'Customer feedback'];
const DAYS = ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
const KEYS = ['schedule','timezone','visibility','capacity','timeout','closing','remote','distance','arrival','remoteLimit'];
const LABEL = {capacity:'Queue capacity',timeout:'No-show (minutes)',distance:'Remote distance (km)',arrival:'Arrival allowance (minutes)',remoteLimit:'Remote limit'};

export default function BusinessSettingsLive({ branches, onBack }) {
  const { business, role, access, can } = useWorkspace();
  const allowed = role === 'OWNER' && can('overview','view') && access?.source === 'backend' && String(access.businessId) === String(business?.id);
  const [tab,setTab] = useState(TABS[0]);
  const [saved,setSaved] = useState(null);
  const [draft,setDraft] = useState({});
  const [audit,setAudit] = useState([]);
  const [selected,setSelected] = useState([]);
  const [review,setReview] = useState(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState(null);
  const [message,setMessage] = useState('');
  const [reload,setReload] = useState(0);
  const params = {business:business?.id};
  useEffect(() => {
    if (!allowed) return;
    let active=true;
    Promise.all([api('/business-settings/',{params}),apiAll('/business-settings/audit/',params)])
      .then(([row,history]) => {if(active){setSaved(row);setDraft(row.values);setAudit(history);setError(null);}})
      .catch(err=>{if(active)setError(err);});
    return ()=>{active=false;};
  },[business?.id,allowed,reload]);
  const set=(key,value)=>{setDraft(old=>({...old,[key]:value}));setReview(null);};
  const sectionKeys=tab===TABS[0]?['brand','description','instructions']:tab===TABS[1]?KEYS:tab===TABS[2]?['payment']:['features'];
  const values=()=>Object.fromEntries(sectionKeys.filter(key=>draft[key]!==undefined && (draft[key]!=='' || ['brand','description','instructions'].includes(key)) && JSON.stringify(draft[key])!==JSON.stringify(saved?.values[key])).map(key=>[key,draft[key]]));
  async function save(){
    if(!saved||busy)return;
    setBusy(true);setError(null);setReview(null);
    try{
      const result=await api('/business-settings/',{method:'PATCH',params,data:{revision:saved.revision,values:values()}});
      setSaved(result);setDraft(result.values);setMessage('Settings saved to the backend.');
      setAudit(await apiAll('/business-settings/audit/',params));
    }catch(err){setError(err);}finally{setBusy(false);}
  }
  async function sync(apply){
    if(!saved||busy||!selected.length)return;
    setBusy(true);setError(null);
    try{
      const data=apply?{...review.payload,apply:true}:{revision:saved.revision,branch_ids:selected.map(Number),values:values(),apply:false};
      const result=await api('/business-settings/sync/',{method:'POST',params,data});
      if(apply){setReview(null);setSaved(old=>({...old,revision:result.revision}));setMessage('Selected branch overrides saved. Business defaults unchanged.');setAudit(await apiAll('/business-settings/audit/',params));}
      else setReview({payload:data,rows:result.rows});
    }catch(err){setError(err);setReview(null);}finally{setBusy(false);}
  }
  if(!allowed)return <Notice tone="error">Only the authorized owner can manage business settings.</Notice>;
  return <section aria-label="Business settings">
    <div className={styles.toolbar}><h2>Business settings</h2><Button size="sm" variant="outline" onClick={onBack}>Back to overview</Button></div>
    <ErrorNotice error={error}/><Button size="sm" variant="outline" disabled={busy} onClick={()=>{setReview(null);setReload(v=>v+1);}}>Reload saved settings</Button>
    {!saved?<p>Loading saved settings…</p>:<>
    <div className={styles.tabs}>{TABS.map(x=><button type="button" key={x} className={`${styles.tab} ${tab===x?styles.activeTab:''}`} onClick={()=>{setTab(x);setDraft(saved.values);setReview(null);setMessage('');}}>{x}</button>)}</div>
    <Notice>Schedules, holidays, capacity, no-show timeouts and closing review follow the saved operating policy. Provider-dependent features require an available payment, verification or notification service.</Notice>
    <Panel title={tab}>
      {tab===TABS[0] && ['brand','description','instructions'].map((key)=><Field key={key} label={key==='brand'?'Display name':key}><input value={draft[key]??''} maxLength={key==='brand'?100:300} onChange={e=>set(key,e.target.value)}/></Field>)}
      {tab===TABS[1] && <>
        <Field label="Timezone"><input value={draft.timezone??''} placeholder="Asia/Dhaka" onChange={e=>set('timezone',e.target.value)}/></Field>
        {Object.entries(LABEL).map(([key,label])=><Field key={key} label={label}><input type="number" min="1" step={key==='distance'?'any':'1'} value={draft[key]??''} onChange={e=>set(key,e.target.value===''?'':Number(e.target.value))}/></Field>)}
        <Field label="Visibility"><select value={draft.visibility??''} onChange={e=>set('visibility',e.target.value)}><option value="">Not configured</option>{['public','link','hidden'].map(x=><option key={x}>{x}</option>)}</select></Field>
        <Field label="Closing policy"><select value={draft.closing??''} onChange={e=>set('closing',e.target.value)}><option value="">Not configured</option><option value="finish">Finish existing visits</option><option value="review">Review remaining visits</option></select></Field>
        <Field label="Remote joining"><select value={draft.remote===undefined?'':String(draft.remote)} onChange={e=>set('remote',e.target.value===''?undefined:e.target.value==='true')}><option value="">Not configured</option><option value="true">Enabled</option><option value="false">Disabled</option></select></Field>
        <Button variant="outline" size="sm" onClick={()=>set('schedule',DAYS.map(day=>({day,open:false,from:'09:00',to:'17:00',last:'17:00'})))} disabled={Boolean(draft.schedule)}>Configure weekly schedule</Button>
        {draft.schedule?.map((row,i)=><div className={styles.filterLine} key={row.day}><label><input type="checkbox" checked={row.open} onChange={e=>set('schedule',draft.schedule.map((r,j)=>j===i?{...r,open:e.target.checked}:r))}/>{row.day}</label>{['from','to','last'].map(key=><Field key={key} label={key}><input type="time" value={row[key]} onChange={e=>set('schedule',draft.schedule.map((r,j)=>j===i?{...r,[key]:e.target.value}:r))}/></Field>)}</div>)}
        <details><summary>Apply changed defaults to selected branches</summary><p>Explicit overrides are skipped. Business defaults remain unchanged.</p>
          {branches.map(b=><label key={b.id} className={styles.row}><input type="checkbox" checked={selected.includes(String(b.id))} onChange={e=>{setSelected(old=>e.target.checked?[...old,String(b.id)]:old.filter(x=>x!==String(b.id)));setReview(null);}}/>{b.name}</label>)}
          <Button size="sm" disabled={busy||!selected.length||!Object.keys(values()).length} onClick={()=>sync(false)}>Review sync impact</Button>
          {review&&<><div className={styles.tableRegion}>{review.rows.map((r,i)=><div key={i} className={styles.row}><span>{branches.find(b=>b.id===r.branch_id)?.name||r.branch_id} · {r.key}</span><span>{r.status} · {JSON.stringify(r.before)} → {JSON.stringify(r.after)}</span></div>)}</div><Button size="sm" disabled={busy} onClick={()=>sync(true)}>Apply reviewed changes</Button></>}
        </details>
      </>}
      {tab===TABS[2] && <><Field label="Payment timing"><select value={draft.payment??''} onChange={e=>set('payment',e.target.value)}><option value="">Not configured</option><option value="before">Before service</option><option value="after">After service</option></select></Field><Notice>Business-wide payment timing. Manual recording: {saved.enforcement_capabilities?.manual_payment?"Enabled":"Unavailable"}. Online checkout: {saved.enforcement_capabilities?.online_checkout?"Configured":"Unavailable"}.</Notice></>}
      {tab===TABS[3]&&saved.enforcement_capabilities&&<Notice>Server capabilities: {Object.entries(saved.enforcement_capabilities).map(([key,value])=>`${key.replaceAll("_"," ")}: ${value?"available":"unavailable"}`).join(" · ")}. Branch and plan rules still apply.</Notice>}
      {tab===TABS[3] && FEATURES.map(feature=><label className={styles.row} key={feature}><input type="checkbox" checked={(draft.features||[]).includes(feature)} onChange={e=>set('features',e.target.checked?[...(draft.features||[]),feature]:(draft.features||[]).filter(x=>x!==feature))}/>{feature}</label>)}
      {tab===TABS[4] && (audit.length?audit.map(row=><div className={styles.row} key={row.revision}><strong>{row.operation} · #{row.revision}</strong><span>{row.created_at} · Actor {row.actor_id}</span><div>{row.changes.map((c,i)=><p key={i}>{c.branch_id?`Branch ${c.branch_id} · `:''}{c.key}: {JSON.stringify(c.before)} → {JSON.stringify(c.after)}</p>)}</div></div>):<p>No saved changes.</p>)}
      {tab!==TABS[4]&&<div className="form-actions"><Button variant="outline" size="sm" disabled={busy} onClick={()=>{setDraft(saved.values);setReview(null);}}>Cancel</Button><Button size="sm" loading={busy} disabled={busy||!Object.keys(values()).length} onClick={save}>Save settings</Button></div>}
      {message&&<p role="status">{message}</p>}
    </Panel></>}
  </section>;
}
