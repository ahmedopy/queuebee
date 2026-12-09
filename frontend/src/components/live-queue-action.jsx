'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {Button,ErrorNotice,Field,Modal,Notice,TableWrap} from '@/components/ui';

export const LIVE_LABELS={hold:'Hold ticket',resume:'Resume held ticket',recall:'Recall ticket',return:'Return to queue',cancel:'Cancel ticket',terminate:'Terminate service',transfer:'Move called ticket', 'specific-call':'Call specific ticket','propose-staff':'Request replacement staff','branch-transfer':'Request branch transfer'};
export function liveActions(ticket,manager){
  if(!ticket?.advanced_operations)return [];
  const state=ticket.status;
  const base=state==='WAITING'?['hold']:state==='HOLD'?['resume']:state==='CALLED'?['recall','return','hold']:[];
  if(manager){
    if(['WAITING','CALLED','HOLD'].includes(state))base.push('cancel');
    if(state==='SERVING')base.push('terminate');
    if(state==='CALLED')base.push('transfer');
    if(state==='WAITING')base.push('specific-call');
    if(ticket.journey_id&&['WAITING','HOLD'].includes(state)){
      if(ticket.assigned_staff_id)base.push('propose-staff');
      base.push('branch-transfer');
    }
  }
  return base;
}
export default function LiveQueueAction({action,rows,manager,counters,businessId,branchId,onClose,onRefresh}){
  const [reason,setReason]=useState(''),[target,setTarget]=useState(''),[review,setReview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
  const params={business:businessId,branch:branchId};
  const single=rows.length===1, ticket=rows[0];
  const special=['propose-staff','branch-transfer','specific-call'].includes(action);
  const needsTarget=['transfer','specific-call','propose-staff','branch-transfer'].includes(action);
  const needsReason=['hold','return','cancel','terminate','transfer','specific-call','propose-staff','branch-transfer'].includes(action);
  const needsOptions=['propose-staff','branch-transfer'].includes(action);
  const {data:options,error:optionsError}=useLive(()=>needsOptions&&single?api(`/tickets/${ticket.id}/exception-options/`,{params}):Promise.resolve(null),[ticket?.id,action,businessId,branchId],30000);
  const choices=action==='propose-staff'?options?.staff||[]:action==='branch-transfer'?options?.branches||[]:counters.filter(c=>c.is_active&&c.is_open&&String(c.id)!==String(ticket?.counter)).map(c=>({id:c.id,name:c.label||`Counter ${c.number}`}));
  const valid=rows.length>0&&rows.every(row=>liveActions(row,manager).includes(action))&&(!needsTarget||target)&&(!needsReason||reason.trim())&&!busy&&(!special||single);
  const body={...(needsReason?{reason:reason.trim()}:{}),...(needsTarget&&action!=='branch-transfer'?{[action==='propose-staff'?'preferred_staff_id':'counter_id']:Number(target)}:{})};
  const items=rows.map(row=>({ticket_id:row.id,action,expected_status:row.status,data:body}));
  const canPreview=manager&&!special;
  async function run(apply){
    setBusy(true);setError(null);
    try{
      if(canPreview){
        const result=await api('/tickets/bulk-exceptions/',{method:'POST',params,data:{items,apply}});
        if(!apply){setReview(result);return;}
      }else if(action==='branch-transfer'){
        await api(`/journeys/${ticket.journey_id}/branch-transfers/`,{method:'POST',params,data:{destination_branch_id:Number(target),reason:reason.trim()}});
      }else{
        await api(`/tickets/${ticket.id}/exceptions/${action}/`,{method:'POST',params,data:{...body,expected_status:ticket.status}});
      }
      await onRefresh();onClose();
    }catch(e){setError(e);setReview(null);await onRefresh();}finally{setBusy(false);}
  }
  return <Modal open onClose={busy?()=>{}:onClose} title={LIVE_LABELS[action]} wide>
    <ErrorNotice error={error||optionsError}/>
    <Notice>{action==='propose-staff'||action==='branch-transfer'?'A request will be sent to the original customer browser. The existing assignment remains until acceptance.':'Real queue operation. The server validates permissions, state, eligibility and conflicts before applying.'}</Notice>
    <p>{rows.length} selected ticket(s). No partial bulk execution.</p>
    <TableWrap><thead><tr><th>Ticket</th><th>Status</th><th>Proposed result</th></tr></thead><tbody>{rows.map(row=><tr key={row.id}><td>{row.display_token}</td><td>{row.status}</td><td>{review?.results?.find(r=>r.ticket_id===row.id)?.after||'Not reviewed'}</td></tr>)}</tbody></TableWrap>
    {needsTarget&&<Field label={action==='propose-staff'?'Replacement staff':action==='branch-transfer'?'Destination branch':'Destination counter'}><select value={target} onChange={e=>{setTarget(e.target.value);setReview(null);}}><option value="">Choose</option>{choices.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>}
    {needsReason&&<Field label="Reason" required><textarea maxLength={160} value={reason} onChange={e=>{setReason(e.target.value);setReview(null);}}/></Field>}
    {review&&<Notice>Server review passed. No records changed yet. Applying will validate the entire batch again.</Notice>}
    <div className="form-actions"><Button variant="outline" disabled={busy} onClick={onClose}>Close</Button>
      {canPreview&&!review?<Button disabled={!valid} loading={busy} onClick={()=>run(false)}>Review on server</Button>:<Button disabled={!valid} loading={busy} onClick={()=>run(true)}>{special&&action!=='specific-call'?'Send consent request':'Apply operation'}</Button>}
    </div>
  </Modal>;
}
