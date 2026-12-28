'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {Button,Field,ErrorNotice,Modal,Notice} from '@/components/ui';
export default function LiveBulkMapping({ids,counters,offerings,services,businessId,onClose,onApplied}){
 const [offering,setOffering]=useState(''),[review,setReview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
 const selected=counters.filter(c=>ids.map(String).includes(String(c.id)));
 const branchIds=new Set(selected.map(c=>String(c.branch)));
 const choices=branchIds.size===1?offerings.filter(o=>String(o.branch)===String(selected[0].branch)&&o.is_active&&services.some(s=>String(s.id)===String(o.service)&&s.is_active)):[];
 const valid=selected.length===ids.length&&ids.length<=100&&selected.every(c=>c.is_active)&&choices.some(o=>String(o.id)===offering);
 async function submit(apply){
   if(busy||!valid)return;
   setBusy(true);setError(null);
   try{
     const changes=selected.map(c=>({counter_id:Number(c.id),offering_id:Number(offering),is_active:true}));
     const r=await api('/configuration/bulk-mappings/',{method:'POST',params:{business:businessId},data:{changes,apply,...(apply?{expected:review.expected}:{})}});
     if(apply){if(!r.applied)throw new Error("Server did not confirm changes.");await onApplied();}
     else setReview(r);
   }catch(e){setError(e);setReview(null);}finally{setBusy(false);}
 }
 return <Modal open title="Assign service to selected counters" onClose={()=>!busy&&onClose()}>
  <Notice>Select active counters in one branch. Existing assignments remain intact. The server reviews all assignments atomically.</Notice>
  <ErrorNotice error={error}/>
  <Field label="Branch service"><select disabled={busy} value={offering} onChange={e=>{setOffering(e.target.value);setReview(null);}}><option value="">Select service</option>{choices.map(o=><option key={o.id} value={String(o.id)}>{services.find(s=>String(s.id)===String(o.service))?.name||o.id}</option>)}</select></Field>
  {review&&<p>{review.count} validated mapping(s). No changes saved.</p>}
  <div className="form-actions"><Button size="sm" disabled={!valid||busy} onClick={()=>submit(false)}>Review on server</Button>{review&&<Button size="sm" disabled={!valid||busy} onClick={()=>submit(true)}>Apply reviewed assignments</Button>}<Button size="sm" variant="outline" disabled={busy} onClick={onClose}>Close</Button></div>
 </Modal>;
}
