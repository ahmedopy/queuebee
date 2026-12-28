'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {Button, ErrorNotice, Modal, Notice} from '@/components/ui';
import styles from './service-workspace.module.css';

export default function LiveActivation({kind,ids,isActive,openState,deleteServices=false,archiveState,businessId,onClose,onApplied}){
 const [review,setReview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
 const opening=typeof openState==='boolean';
 const archiving=typeof archiveState==='boolean';
 const action=archiving?(archiveState?'Archive':'Restore'):deleteServices?'Delete':opening?(openState?'Open':'Close'):(isActive?'Activate':'Deactivate');
 async function submit(apply){
   if(busy)return;
   setBusy(true);setError(null);
   try{
     const data=archiving?{ids:ids.map(Number),archived:archiveState,apply,...(apply?{expected:review.expected}:{})}:deleteServices?{ids:ids.map(Number),apply,...(apply?{expected:review.expected}:{})}:opening?{changes:ids.map(id=>({counter_id:Number(id),is_open:openState})),apply,...(apply?{expected:review.expected}:{})}:{kind,ids:ids.map(Number),is_active:isActive,apply,...(apply?{expected:review.expected}:{})};
     const result=await api(archiving?'/configuration/counter-archive/':deleteServices?'/configuration/bulk-service-delete/':opening?'/configuration/bulk-counters/':'/configuration/bulk-activation/',{method:'POST',params:{business:businessId},data});
     if(apply){if(!result.applied)throw new Error('Server did not confirm changes.');await onApplied();}
     else setReview(result);
   }catch(e){setError(e);setReview(null);}finally{setBusy(false);}
 }
 return <Modal open title={`${action} selected ${kind}`} onClose={()=>!busy&&onClose()}>
  <Notice>{ids.length} selected. The server validates permissions, plan capacity, active tickets and combined impact before saving.</Notice>
  <ErrorNotice error={error}/>
  {review&&<div className={styles.bulkPreview}>
    <p role="status">{review.rows.filter(r=>r.changed).length} changes · {review.rows.filter(r=>!r.changed).length} unchanged. No records changed yet.</p>
    {review.rows.map(r=><div key={r.id}><span>Record #{r.id}</span><strong>{archiving?`${r.before?"Archived":"Available"} → ${r.archived?"Archived":"Inactive (restored)"}`:deleteServices?`Delete ${r.name} permanently`:opening?`${r.before?"Open":"Closed"} → ${r.is_open?"Open":"Closed"}`:`${r.before?"Active":"Inactive"} → ${r.is_active?"Active":"Inactive"}`}</strong></div>)}
  </div>}
  <div className={styles.actions}><Button size="sm" disabled={busy||ids.length>100} onClick={()=>submit(false)}>Review on server</Button>
   {review&&<Button size="sm" disabled={busy} onClick={()=>submit(true)}>Apply validated changes</Button>}
   <Button size="sm" variant="outline" disabled={busy} onClick={onClose}>Close</Button></div>
  {ids.length>100&&<Notice>Select no more than 100 records at a time.</Notice>}
 </Modal>;
}
