'use client';
import { useState } from 'react';
import { api } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { Button, Field, Panel, ErrorNotice, Notice, StatusPill, Modal } from '@/components/ui';

const names = { horizon_days:'Booking horizon (days)',slot_minutes:'Slot interval (minutes)',lead_minutes:'Minimum lead time (minutes)',late_minutes:'Late arrival window (minutes)' };
export default function AppointmentLive({branch,canEdit,role}){
 const base=`/branches/${branch.id}`;
 const {data,error,loading,refresh}=useLive(async()=>({policy:await api(`${base}/appointment-policy/`),appointments:await api(`${base}/appointments/`)}),[branch.id],15000);
 const [draft,setDraft]=useState(null),[cancel,setCancel]=useState(null),[proposal,setProposal]=useState(null),[busy,setBusy]=useState(false),[actionError,setActionError]=useState(null);
 const allowed=canEdit&&['OWNER','MANAGER'].includes(role)&&!error;
 async function mutate(path,method,body){setBusy(true);setActionError(null);try{await api(path,{method,data:body});setDraft(null);setCancel(null);setProposal(null);await refresh();}catch(e){setActionError(e);}finally{setBusy(false);}}
 return <>
 <Panel title="Appointment policy" subtitle="Live branch settings. Reservations protect eligible staff, counters and resources.">
  <ErrorNotice error={error||actionError} onRetry={refresh}/>
  {data&&<><StatusPill status={data.policy.enabled?'ACTIVE':'INACTIVE'}/><div className="filter-row">
    {Object.entries(names).map(([k,label])=><p key={k}>{label}: <strong>{data.policy[k]}</strong></p>)}
  </div>{allowed&&<Button size="sm" variant="outline" onClick={()=>setDraft({...data.policy})}>Configure appointments</Button>}</>}
 </Panel>
 <Panel title="Reservations" subtitle="Latest 100 real reservations. Booking does not issue a ticket.">
  {loading&&<p>Loading reservations…</p>}
  {data?.appointments?.truncated&&<Notice>Showing the latest 100 reservations.</Notice>}
  {data?.appointments?.results?.length===0&&<p>No reservations found.</p>}
  <div className="table-wrap"><table><thead><tr><th>Time</th><th>Services</th><th>Status</th><th>Action</th></tr></thead><tbody>{data?.appointments?.results?.map(a=><tr key={a.id}><td>{new Date(a.starts_at).toLocaleString()}</td><td>{a.stages.map(s=>s.service).join(' · ')}</td><td><StatusPill status={a.state}/></td><td>{a.change_proposals?.some(p=>p.state==='PENDING')&&<span>Customer decision pending · </span>}{allowed&&a.state==='RESERVED'&&<><Button size="sm" variant="outline" disabled={busy||a.change_proposals?.some(p=>p.state==='PENDING')} onClick={()=>setProposal({id:a.id,revision:a.revision,starts_at:'',keep_staff:true,reason:''})}>Propose change</Button><Button size="sm" variant="outline" disabled={busy} onClick={()=>setCancel(a)}>Cancel</Button></>}</td></tr>)}</tbody></table></div>
 </Panel>
 <PaymentPanel branch={branch} allowed={allowed}/>
 <Modal open={!!draft} title="Appointment policy" onClose={()=>!busy&&setDraft(null)}>
  {draft&&<div className="stack-form"><label><input type="checkbox" checked={draft.enabled} disabled={busy} onChange={e=>setDraft(d=>({...d,enabled:e.target.checked}))}/> Enable appointments</label>
  {Object.entries(names).map(([k,label])=><Field key={k} label={label}>{k==='slot_minutes'?<select value={draft[k]} disabled={busy} onChange={e=>setDraft(d=>({...d,[k]:Number(e.target.value)}))}>{[5,10,15,20,30,60].map(n=><option key={n}>{n}</option>)}</select>:<input type="number" min={k==='horizon_days'?1:0} value={draft[k]} disabled={busy} onChange={e=>setDraft(d=>({...d,[k]:Number(e.target.value)}))}/>}</Field>)}
  <ErrorNotice error={actionError}/><Button loading={busy} onClick={()=>mutate(`${base}/appointment-policy/`,'PATCH',draft)}>Save policy</Button></div>}
 </Modal>
 <Modal open={!!proposal} title="Propose appointment change" onClose={()=>!busy&&setProposal(null)}>
 {proposal&&<div className="stack-form"><Notice>The current reservation stays confirmed until the customer accepts and the backend revalidates capacity.</Notice><Field label="New time (your local time)"><input type="datetime-local" value={proposal.starts_at} onChange={e=>setProposal(p=>({...p,starts_at:e.target.value}))}/></Field><label><input type="checkbox" checked={proposal.keep_staff} onChange={e=>setProposal(p=>({...p,keep_staff:e.target.checked}))}/> Keep the currently reserved staff</label><Field label="Reason visible to customer"><input value={proposal.reason} maxLength={160} onChange={e=>setProposal(p=>({...p,reason:e.target.value}))}/></Field><ErrorNotice error={actionError}/><Button loading={busy} disabled={!proposal.starts_at||!proposal.reason.trim()} onClick={()=>{const {id,starts_at,...body}=proposal;mutate(`${base}/appointments/${id}/propose-change/`,'POST',{...body,starts_at:new Date(starts_at).toISOString()});}}>Send proposal</Button></div>}
 </Modal>
 <Modal open={!!cancel} title="Cancel reserved appointment?" onClose={()=>!busy&&setCancel(null)}>
  <p>This releases the reserved capacity. Existing checked-in visits cannot be cancelled here.</p><ErrorNotice error={actionError}/>
  {cancel&&<Button variant="danger" loading={busy} onClick={()=>mutate(`${base}/appointments/${cancel.id}/cancel/`,'POST',{revision:cancel.revision})}>Confirm cancellation</Button>}
 </Modal>
 </>;
}
function PaymentPanel({branch,allowed}){
 const {data,error,refresh}=useLive(()=>allowed?api('/journey-payments/',{params:{branch:branch.id}}):Promise.resolve(null),[branch.id,allowed],15000);
 const [selected,setSelected]=useState(null),[ref,setRef]=useState(''),[busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
 if(!allowed)return null;
 async function save(){setBusy(true);setProblem(null);try{await api(`/journeys/${selected.journey_id}/payment/`,{method:'POST',params:{branch:branch.id},data:{request_id:selected.requestId,amount:selected.amount,reference:ref}});setSelected(null);setRef('');await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 async function refund(r){if(!window.confirm(`Request a full refund of ${r.currency} ${r.amount} for transaction ${r.transaction_id}?`))return;setBusy(true);setProblem(null);try{await api(`/payments/receipts/${r.id}/refund/`,{method:"POST",params:{branch:branch.id},data:{}});await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
 return <Panel title="Customer payments" subtitle="Record payments received independently or review confirmed provider receipts and refunds.">
 <ErrorNotice error={error||problem} onRetry={refresh}/>
 {data?.results?.length===0&&<p>No outstanding recorded payment requirements.</p>}
 {data?.results?.map(p=><div key={p.journey_id}><div className="filter-row"><span>Visit #{p.journey_id} · {p.timing} service · {p.currency} {p.amount}</span><Button size="sm" variant="outline" disabled={!p.recordable||busy} onClick={()=>{setSelected({...p,requestId:crypto.randomUUID()});setRef('');}}>Record receipt</Button></div>{p.gateway_receipts?.map(r=><div className="filter-row" key={r.id}><span>{r.transaction_id} · {r.currency} {r.amount} · {r.outcome}{r.refund_state? ` · Refund ${r.refund_state}`: ""}</span>{r.refund_available&&<Button size="sm" variant="outline" disabled={busy} onClick={()=>refund(r)}>{r.refund_state==="REQUESTED"?"Retry refund request":"Request refund"}</Button>}</div>)}</div>)}
 <Modal open={!!selected} title="Confirm actual receipt" onClose={()=>!busy&&setSelected(null)}>
 {selected&&<div className="stack-form"><Notice>Confirm only after receiving the full {selected.currency} {selected.amount} externally.</Notice><Field label="Receipt reference"><input value={ref} maxLength={100} onChange={e=>setRef(e.target.value)} disabled={busy}/></Field><ErrorNotice error={problem}/><Button disabled={!ref.trim()} loading={busy} onClick={save}>Confirm received payment</Button></div>}
 </Modal></Panel>;
}
