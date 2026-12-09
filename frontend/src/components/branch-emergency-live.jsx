'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {Button,Field,ErrorNotice,Notice,TableWrap} from '@/components/ui';

export default function BranchEmergencyLive({branch,businessId}){
  const [data,setData]=useState(null),[page,setPage]=useState(1),[target,setTarget]=useState({}),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(null);
  const params={business:businessId,branch:branch.id};
  async function load(n=page){
    setBusy(true);setError(null);
    try{const r=await api(`/branches/${branch.id}/emergency-impact/`,{params:{...params,page:n}});setData(r);setPage(n);}
    catch(e){setError(e);}finally{setBusy(false);}
  }
  async function propose(row){
    setBusy(true);setError(null);
    try{
      await api(`/journeys/${row.id}/branch-transfers/`,{method:'POST',params,data:{destination_branch_id:Number(target[row.id]),reason:reason.trim()}});
      await load(page);
    }catch(e){setError(e);}finally{setBusy(false);}
  }
  return <>
    <Button size="sm" variant="outline" disabled={busy} onClick={()=>load(1)}>Review affected customers</Button>
    <ErrorNotice error={error}/>
    {data&&<>
      <Notice>Open managed journeys: {data.count}. Legacy active tickets: {Object.values(data.legacy_active_by_status||{}).reduce((a,b)=>a+b,0)}. Legacy tickets require their existing queue workflow. Customer consent is required for transfers; no SMS delivery is implied.</Notice>
      <Field label="Transfer reason"><textarea maxLength={160} value={reason} onChange={e=>setReason(e.target.value)}/></Field>
      <TableWrap><thead><tr><th>Ticket / journey</th><th>Remaining services</th><th>Compatible branch</th><th>Action</th></tr></thead><tbody>
        {data.results.map(row=><tr key={row.id}><td>{row.ticket||`Journey ${row.id}`} · {row.ticket_status||row.state}</td><td>{row.remaining_services.join(' · ')}</td>
          <td>{row.destinations.length?<select value={target[row.id]||''} disabled={busy||row.pending_transfer} onChange={e=>setTarget(old=>({...old,[row.id]:e.target.value}))}><option value="">Choose</option>{row.destinations.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}</select>:'No compatible destination'}</td>
          <td>{row.pending_transfer?'Awaiting customer':<Button size="sm" disabled={busy||!reason.trim()||!target[row.id]} onClick={()=>propose(row)}>Request transfer</Button>}</td></tr>)}
      </tbody></TableWrap>
      <div className="form-actions"><Button size="sm" variant="outline" disabled={busy||!data.previous} onClick={()=>load(page-1)}>Previous</Button><span>Page {page}</span><Button size="sm" variant="outline" disabled={busy||!data.next} onClick={()=>load(page+1)}>Next</Button></div>
    </>}
  </>;
}
