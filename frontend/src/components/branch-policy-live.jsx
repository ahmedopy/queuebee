'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import { useWorkspace } from '@/components/auth-context';
import { Button, Field, ErrorNotice, Notice, Panel } from '@/components/ui';
import styles from './branch-policy.module.css';
import BranchEmergencyLive from './branch-emergency-live';

const STATES=['DRAFT','READY','OPEN','CLOSED','PAUSED','EMERGENCY','ARCHIVED'];
const DAYS=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
const KEYS=['schedule','timezone','visibility','capacity','timeout','closing','remote','distance','arrival','remoteLimit'];
export default function BranchPolicyLive({branch,onEdit}){
 const {business,role,can}=useWorkspace();
 const canEdit=can('branches','edit'), owner=role==='OWNER'&&canEdit;
 const emergencyManager=(role==='OWNER'||role==='MANAGER')&&can('queue','edit')&&can('branches','view');
 const base=`/branches/${branch.id}/`, params={business:business?.id};
 const [data,setData]=useState(null), [life,setLife]=useState(null), [draft,setDraft]=useState({}), [reset,setReset]=useState([]), [identity,setIdentity]=useState(null);
 const [busy,setBusy]=useState(false), [error,setError]=useState(null),[message,setMessage]=useState(''),[reload,setReload]=useState(0);
 useEffect(()=>{
   let active=true;
   Promise.all([api(base+'configuration/',{params}),api(base+'lifecycle/',{params})]).then(([c,l])=>{
     if(active){setData(c);setLife(l);setDraft({});setReset([]);setIdentity({...l,holidays:l.holidays.join('\n')});setError(null);}
   }).catch(e=>{if(active)setError(e);});
   return ()=>{active=false;};
 },[business?.id,branch.id,reload]);
 const set=(key,value)=>{setDraft(old=>({...old,[key]:value}));setReset(old=>old.filter(x=>x!==key));};
 const effective=key=>Object.hasOwn(draft,key)?draft[key]:reset.includes(key)?data?.defaults[key]:data?.effective[key];
 async function mutate(path,payload){
   if(busy)return;
   setBusy(true);setError(null);setMessage('');
   try{await api(base+path,{method:'PATCH',params,data:payload});setMessage('Saved to the backend.');setReload(v=>v+1);}
   catch(e){setError(e);}finally{setBusy(false);}
 }
 return <div className="stack">
  <ErrorNotice error={error}/><Button size="sm" variant="outline" disabled={busy} onClick={()=>setReload(v=>v+1)}>Reload configuration</Button>
  {message&&<p role="status">{message}</p>}
  {!data||!life?<Notice>Loading branch configuration…</Notice>:<>
   <Panel title="Branch identity" action={canEdit&&<Button size="sm" variant="outline" onClick={onEdit}>Edit name and address</Button>}>
    <div className={styles.fields}>{['region','department','latitude','longitude'].map(key=><Field label={key} key={key}><input disabled={!owner||busy} value={identity[key]??''} onChange={e=>setIdentity(old=>({...old,[key]:e.target.value}))}/></Field>)}
    <Field label="Holidays (one YYYY-MM-DD per line)"><textarea disabled={!owner||busy} value={identity.holidays} onChange={e=>setIdentity(old=>({...old,holidays:e.target.value}))}/></Field></div>
    {owner&&<Button size="sm" disabled={busy} onClick={()=>mutate('lifecycle/',{revision:life.revision,region:identity.region,department:identity.department,latitude:identity.latitude===''?null:identity.latitude,longitude:identity.longitude===''?null:identity.longitude,holidays:identity.holidays.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)})}>Save identity</Button>}
   </Panel>
   <Panel title="Operating settings" subtitle="Inherited business defaults with explicit branch overrides">
    <Notice>Schedules, holidays and configured admission capacity are enforced. Remote access still requires a configured trusted location verifier.</Notice>
    {KEYS.filter(x=>x!=='schedule').map(key=><div key={key} className={styles.fields}>
      <Field label={`${key} · ${reset.includes(key)?'reset pending':Object.hasOwn(draft,key)||Object.hasOwn(data.overrides,key)?'Override':'Inherited'}`}>
       {['remote','visibility','closing'].includes(key)?<select disabled={!canEdit||busy} value={effective(key)===undefined?'':String(effective(key))} onChange={e=>set(key,key==='remote'?e.target.value==='true':e.target.value)}><option value="" disabled>Not configured</option>{(key==='remote'?['true','false']:key==='visibility'?['public','link','hidden']:['finish','review']).map(x=><option key={x}>{x}</option>)}</select>:<input disabled={!canEdit||busy} type={key==='timezone'?'text':'number'} min="1" step={key==='distance'?'any':'1'} value={effective(key)??''} onChange={e=>set(key,key==='timezone'?e.target.value:e.target.value===''?'':Number(e.target.value))}/>}
      </Field>
      {canEdit&&<Button size="sm" variant="outline" disabled={busy} onClick={()=>{setDraft(old=>Object.fromEntries(Object.entries(old).filter(([k])=>k!==key)));setReset(old=>[...new Set([...old,key])]);}}>Reset to business default</Button>}
    </div>)}
    <div className={styles.actions}>{canEdit&&<><Button size="sm" variant="outline" disabled={busy||Boolean(effective('schedule'))} onClick={()=>set('schedule',DAYS.map(day=>({day,open:false,from:'09:00',to:'17:00',last:'17:00'})))}>Configure hours</Button><Button size="sm" variant="outline" disabled={busy} onClick={()=>{setDraft(old=>Object.fromEntries(Object.entries(old).filter(([k])=>k!=='schedule')));setReset(old=>[...new Set([...old,'schedule'])]);}}>Reset hours</Button></>}</div>
    {effective('schedule')?.map((row,i)=><div className={styles.fields} key={row.day}><label><input type="checkbox" disabled={!canEdit||busy} checked={row.open} onChange={e=>set('schedule',effective('schedule').map((r,j)=>i===j?{...r,open:e.target.checked}:r))}/>{row.day}</label>{['from','to','last'].map(k=><Field key={k} label={k}><input disabled={!canEdit||busy} type="time" value={row[k]} onChange={e=>set('schedule',effective('schedule').map((r,j)=>i===j?{...r,[k]:e.target.value}:r))}/></Field>)}</div>)}
    {canEdit&&<Button size="sm" disabled={busy||(!Object.keys(draft).length&&!reset.length)} onClick={()=>mutate('configuration/',{revision:data.revision,values:draft,reset})}>Save overrides</Button>}
   </Panel>
   <Panel title="Lifecycle and readiness" subtitle={`Manual state: ${life.state} · ${life.admission?.accepting?'Accepting admissions':life.admission?.reason?.replaceAll('_',' ')||'Not accepting'}`}>
    {Object.entries(life.readiness.checks).map(([key,ok])=><p key={key}>{ok?'Ready':'Required'} · {key.replaceAll('_',' ')}</p>)}
    <Notice>Pausing or emergency closure stops new tickets. Existing tickets remain intact. Compatible managed journeys may transfer only after customer consent. External notification delivery: {data.enforcement_capabilities?.external_notifications?"provider configured":"provider not configured"}.</Notice>
    {emergencyManager&&<BranchEmergencyLive branch={branch} businessId={business.id}/>}
    {emergencyManager&&canEdit&&!owner&&life.state!=='EMERGENCY'&&life.state!=='ARCHIVED'&&<Button size="sm" variant="danger-outline" disabled={busy} onClick={()=>{if(window.confirm(`Stop new admissions at ${branch.name}?`))mutate('lifecycle/',{revision:life.revision,state:'EMERGENCY'});}}>Emergency closure</Button>}
    {owner&&<div className={styles.actions}>{STATES.filter(x=>x!==life.state&&life.state!=='ARCHIVED').map(state=><Button size="sm" variant="outline" key={state} disabled={busy} onClick={()=>{if(window.confirm(`Change ${branch.name} to ${state}?`))mutate('lifecycle/',{revision:life.revision,state});}}>{state}</Button>)}</div>}
   </Panel>
  </>}
 </div>;
}
