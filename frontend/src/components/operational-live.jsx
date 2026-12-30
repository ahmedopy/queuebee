'use client';
import {useState} from 'react';
import {api,apiAll} from '@/lib/api';
import {useWorkspace} from '@/components/auth-context';
import {useLive} from '@/hooks/use-live';
import {Button,Field,Panel,ErrorNotice,Notice,StatusPill} from '@/components/ui';
import styles from './service-workspace.module.css';

const path=b=>`/branches/${b}/operations/`;
const name=r=>r.name||r.label||r.email||r.user_email||r.user?.email||`#${r.id}`;
function BranchPicker({branches,value,onChange}){
 return <Field label="Branch"><select value={value} onChange={e=>onChange(e.target.value)}><option value="">Choose branch</option>{branches.map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>;
}
function Choices({rows,ids,onChange,disabled}){
 return <fieldset className={styles.picker}>{rows.map(r=><label className={styles.choice} key={r.id}><input type="checkbox" checked={ids.includes(Number(r.id))} disabled={disabled} onChange={e=>onChange(e.target.checked?[...ids,Number(r.id)]:ids.filter(id=>id!==Number(r.id)))}/>{name(r)}{r.is_active===false?' · inactive':''}</label>)}</fieldset>;
}
export function CounterProfileLive({counter}){
 const {role}=useWorkspace();const p=path(counter.branch);
 const {data,error,refresh}=useLive(async()=>({profile:await api(p+`counters/${counter.id}/profile/`),resources:await apiAll(p+'resources/'),readiness:await api(p+`counters/${counter.id}/readiness/`)}),[counter.id,counter.branch]);
 const [draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
 async function save(){setBusy(true);setProblem(null);try{await api(p+`counters/${counter.id}/profile/`,{method:'PATCH',data:draft});setDraft(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 return <div className={styles.stack}><ErrorNotice error={error||problem} onRetry={refresh}/>{data&&<><strong>Operational profile</strong><p>{data.profile.configured?`${data.profile.kind} · ${data.profile.queue_mode}`:'Not configured'} · {data.profile.resource_ids.length} required resources{data.profile.dedicated?' · Special assistance only':''}</p>
 {role!=='STAFF'&&!draft&&<Button size="sm" onClick={()=>setDraft({revision:data.profile.revision,kind:data.profile.kind||'PHYSICAL',queue_mode:data.profile.queue_mode||'SHARED',dedicated:data.profile.dedicated||false,resource_ids:data.profile.resource_ids})}>Configure counter</Button>}
 {draft&&<><Field label="Type"><select value={draft.kind} onChange={e=>setDraft(d=>({...d,kind:e.target.value}))}><option>PHYSICAL</option><option>VIRTUAL</option></select></Field><Field label="Queue"><select value={draft.queue_mode} onChange={e=>setDraft(d=>({...d,queue_mode:e.target.value}))}><option>SHARED</option><option>INDEPENDENT</option></select></Field>
 <label className={styles.choice}><input type="checkbox" checked={draft.dedicated} disabled={busy} onChange={e=>setDraft(d=>({...d,dedicated:e.target.checked}))}/> Dedicated counter for customers requiring special assistance</label><Choices rows={data.resources.filter(r=>r.is_active)} ids={draft.resource_ids} onChange={resource_ids=>setDraft(d=>({...d,resource_ids}))} disabled={busy}/><div className={styles.actions}><Button size="sm" loading={busy} onClick={save}>Save profile</Button><Button size="sm" variant="outline" disabled={busy} onClick={()=>setDraft(null)}>Cancel</Button></div></>}
 </>}</div>;
}
export function ResourcesLive({branches}){
 const [branch,setBranch]=useState(String(branches[0]?.id||''));
 return <Panel title="Rooms & equipment"><BranchPicker branches={branches} value={branch} onChange={setBranch}/>{branch&&<ResourceList key={branch} branch={branch}/>}</Panel>;
}
function ResourceList({branch}){
 const {role}=useWorkspace(),p=path(branch);
 const {data,error,refresh}=useLive(async()=>({rows:await apiAll(p+'resources/'),revision:(await api(p)).revision}),[branch]);
 const [draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
 async function save(){setBusy(true);setProblem(null);try{const {id,...body}=draft;await api(p+(id?`resources/${id}/`:'resources/'),{method:id?'PATCH':'POST',data:body});setDraft(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 return <div className={styles.stack}><ErrorNotice error={error||problem} onRetry={refresh}/>{data&&<>{data.rows.map(r=><div className={styles.pickerHeader} key={r.id}><span>{r.name} · {r.kind} · {r.exclusive?'Exclusive':'Shared'}</span><StatusPill status={r.is_active?'ACTIVE':'INACTIVE'}/>{role!=='STAFF'&&<Button size="sm" variant="outline" onClick={()=>setDraft({...r,revision:data.revision})}>Edit</Button>}</div>)}
 {role!=='STAFF'&&!draft&&<Button size="sm" onClick={()=>setDraft({revision:data.revision,name:'',kind:'ROOM',exclusive:true,is_active:true})}>Add resource</Button>}
 {draft&&<><Field label="Name"><input value={draft.name} onChange={e=>setDraft(d=>({...d,name:e.target.value}))}/></Field><Field label="Type"><select value={draft.kind} onChange={e=>setDraft(d=>({...d,kind:e.target.value}))}><option>ROOM</option><option>EQUIPMENT</option></select></Field>{['exclusive','is_active'].map(k=><label className={styles.choice} key={k}><input type="checkbox" checked={draft[k]} onChange={e=>setDraft(d=>({...d,[k]:e.target.checked}))}/>{k==='exclusive'?'Exclusive':'Active'}</label>)}<div className={styles.actions}><Button size="sm" loading={busy} disabled={!draft.name.trim()} onClick={save}>Save resource</Button><Button size="sm" variant="outline" disabled={busy} onClick={()=>setDraft(null)}>Cancel</Button></div></>}
 </>}</div>;
}
export function SkillsLive({branches,member,canEdit}){
 const [branch,setBranch]=useState(String(branches[0]?.id||''));
 return <Panel title="Staff qualifications"><BranchPicker branches={branches} value={branch} onChange={setBranch}/>{branch&&<SkillsEditor key={`${branch}:${member.id}`} branch={branch} member={member} canEdit={canEdit}/>}</Panel>;
}
function SkillsEditor({branch,member,canEdit}){
 const {business}=useWorkspace(),p=path(branch);
 const {data,error,refresh}=useLive(async()=>{const [skills,offerings,services]=await Promise.all([api(p+`staff/${member.id}/skills/`),apiAll('/branch-services/',{business:business.id,branch}),apiAll('/services/',{business:business.id})]);return {skills,rows:offerings.filter(r=>String(r.branch)===String(branch)&&r.is_active&&services.some(s=>String(s.id)===String(r.service)&&s.is_active)).map(r=>({...r,name:services.find(s=>String(s.id)===String(r.service))?.name||`Offering ${r.id}`}))};},[branch,member.id,business.id]);
 const [draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
 async function save(){setBusy(true);setProblem(null);try{await api(p+`staff/${member.id}/skills/`,{method:'PATCH',data:draft});setDraft(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 return <div className={styles.stack}><ErrorNotice error={error||problem} onRetry={refresh}/>{data&&<><Choices rows={data.rows} ids={draft?.offering_ids||data.skills.offering_ids} disabled={!draft||busy} onChange={offering_ids=>setDraft(d=>({...d,offering_ids}))}/>{canEdit&&(!draft?<Button size="sm" onClick={()=>setDraft({revision:data.skills.revision,offering_ids:data.skills.offering_ids.filter(id=>data.rows.some(r=>r.id===id))})}>Edit qualifications</Button>:<div className={styles.actions}><Button size="sm" loading={busy} onClick={save}>Save skills</Button><Button size="sm" variant="outline" onClick={()=>setDraft(null)}>Cancel</Button></div>)}</>}</div>;
}
export function ShiftsLive({branches,member=null}){
 const [branch,setBranch]=useState(String(branches[0]?.id||''));
 return <Panel title="Shift schedule"><BranchPicker branches={branches} value={branch} onChange={setBranch}/>{branch&&<ShiftList key={`${branch}:${member?.id||''}`} branch={branch} member={member}/>}</Panel>;
}
function localDateTime(value){const d=new Date(value);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);}
function ShiftList({branch,member}){
 const {business,role,can}=useWorkspace(),p=path(branch),canSchedule=role!=='STAFF'&&can('counters','edit');
 const {data,error,refresh}=useLive(async()=>({rows:await apiAll(p+'shifts/'),revision:(await api(p)).revision,counters:canSchedule?await apiAll('/counters/',{business:business.id,branch}):[],members:canSchedule&&can('team','view')?await apiAll('/memberships/',{business:business.id}):member?[member]:[]}),[branch,business.id,canSchedule]);
 const [draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
 async function mutate(route,body){setBusy(true);setProblem(null);try{await api(p+route,{method:'POST',data:body});setDraft(null);await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 function create(){const {membership_id,counter_id,starts_at,ends_at}=draft;const start=new Date(starts_at),end=new Date(ends_at);if(!Number.isFinite(+start)||!Number.isFinite(+end)||end<=start)return;const item={membership_id:Number(membership_id),counter_id:Number(counter_id),starts_at:start.toISOString(),ends_at:end.toISOString()};if(draft.id)mutate(`shifts/${draft.id}/reschedule/`,{revision:draft.revision,...item});else mutate('shifts/',{revision:draft.revision,shifts:[item]});}
 return <div className={styles.stack}><ErrorNotice error={error||problem} onRetry={refresh}/>{data&&<>{data.rows.filter(r=>!member||Number(member.id)===r.membership_id).map(r=><div className={styles.stack} key={r.id}><div className={styles.pickerHeader}><span>{name(data.members.find(m=>m.id===r.membership_id)||{id:r.membership_id})} · Counter {r.counter_id}</span><StatusPill status={r.state}/></div><span>{new Date(r.starts_at).toLocaleString()} – {new Date(r.ends_at).toLocaleString()}</span><div className={styles.actions}>{({SCHEDULED:['CHECK_IN',...(canSchedule?['CANCEL']:[])],WORKING:['BREAK','CHECK_OUT'],BREAK:['RESUME','CHECK_OUT']}[r.state]||[]).map(action=><Button key={action} size="sm" variant="outline" disabled={busy} onClick={()=>mutate(`shifts/${r.id}/transition/`,{revision:data.revision,action})}>{action.replaceAll('_',' ')}</Button>)}{canSchedule&&r.state==='SCHEDULED'&&new Date(r.starts_at)>new Date()&&<Button size="sm" variant="outline" disabled={busy||!!draft} onClick={()=>setDraft({id:r.id,revision:data.revision,membership_id:r.membership_id,counter_id:r.counter_id,starts_at:localDateTime(r.starts_at),ends_at:localDateTime(r.ends_at)})}>Reschedule</Button>}</div></div>)}
 {canSchedule&&!draft&&<Button size="sm" onClick={()=>setDraft({revision:data.revision,membership_id:member?.id||'',counter_id:'',starts_at:'',ends_at:''})}>Schedule shift</Button>}{draft&&<><Field label="Staff"><select value={draft.membership_id} onChange={e=>setDraft(d=>({...d,membership_id:e.target.value}))}><option value="">Choose member</option>{data.members.filter(r=>r.is_active).map(r=><option key={r.id} value={r.id}>{name(r)}</option>)}</select></Field><Field label="Counter"><select value={draft.counter_id} onChange={e=>setDraft(d=>({...d,counter_id:e.target.value}))}><option value="">Choose counter</option>{data.counters.filter(r=>r.is_active&&String(r.branch)===String(branch)).map(r=><option key={r.id} value={r.id}>{name(r)}</option>)}</select></Field>{['starts_at','ends_at'].map(k=><Field key={k} label={k==='starts_at'?'Starts':'Ends'}><input type="datetime-local" value={draft[k]} onChange={e=>setDraft(d=>({...d,[k]:e.target.value}))}/></Field>)}<div className={styles.actions}><Button size="sm" loading={busy} disabled={!draft.membership_id||!draft.counter_id||!draft.starts_at||!draft.ends_at} onClick={create}>Save shift</Button><Button size="sm" variant="outline" onClick={()=>setDraft(null)}>Cancel</Button></div></>}
 </>}</div>;
}
