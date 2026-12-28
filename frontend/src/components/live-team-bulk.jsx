'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {Button, Field, ErrorNotice, Modal} from '@/components/ui';

export default function LiveTeamBulk({ids, action, businessId, branches=[], roles=[], onClose, onApplied, kind='team'}){
 const [roleId,setRoleId]=useState(''),[branchIds,setBranchIds]=useState([]),[allBranches,setAllBranches]=useState(false);
 const [review,setReview]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
 const needsRole=action==='Assign role', needsBranches=action==='Assign branches', deleting=kind==='roles';
 const valid=ids.length>0&&ids.length<=100&&(!needsRole||roleId)&&(!needsBranches||allBranches||branchIds.length);
 const changes=needsRole?{role_id:Number(roleId)}:needsBranches?{all_branches:allBranches,branch_ids:allBranches?[]:branchIds.map(Number)}:{is_active:action==='Activate selected'};
 function reset(fn){fn();setReview(null);setError(null);}
 async function submit(apply){
  if(!valid||busy)return;
  setBusy(true);setError(null);
  try{
   const result=await api(deleting?'/roles/bulk-delete/':'/memberships/bulk/',{method:'POST',params:{business:businessId},data:{ids:ids.map(Number),...(deleting?{}:{changes}),apply,...(apply?{expected:review.expected}:{})}});
   if(apply){if(!result.applied)throw new Error('The server did not confirm changes.');await onApplied();}
   else setReview(result);
  }catch(e){setError(e);setReview(null);}finally{setBusy(false);}
 }
 return <Modal open title={action} onClose={()=>!busy&&onClose()}>
  <p>{ids.length} selected {deleting?'custom roles':'team members'}. All changes are checked and applied together.</p>
  {ids.length>100&&<p>Select at most 100 records per operation.</p>}
  <ErrorNotice error={error}/>
  {needsRole&&<Field label="New role"><select value={roleId} disabled={busy} onChange={e=>reset(()=>setRoleId(e.target.value))}><option value="">Choose a role</option>{roles.filter(r=>r.id&&r.code!=='OWNER').map(r=><option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>}
  {needsBranches&&<><p>This replaces the selected members' branch access.</p><label><input type="checkbox" checked={allBranches} disabled={busy} onChange={e=>reset(()=>setAllBranches(e.target.checked))}/> All branches</label>{!allBranches&&branches.map(b=><label key={b.id} style={{display:'block'}}><input type="checkbox" checked={branchIds.includes(String(b.id))} disabled={busy} onChange={e=>reset(()=>setBranchIds(old=>e.target.checked?[...old,String(b.id)]:old.filter(x=>x!==String(b.id))))}/> {b.name}</label>)}</>}
  {deleting&&<p>Roles assigned to existing members cannot be deleted.</p>}
  {review&&<p role="status">{review.count} records validated. Confirm to save changes.</p>}
  <div className="form-actions"><Button size="sm" disabled={!valid||busy} onClick={()=>submit(false)}>Review changes</Button>{review&&<Button size="sm" disabled={!valid||busy} onClick={()=>submit(true)}>{deleting?'Delete roles':'Apply changes'}</Button>}<Button size="sm" variant="outline" disabled={busy} onClick={onClose}>Cancel</Button></div>
 </Modal>;
}
