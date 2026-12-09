'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {Button,ErrorNotice,Field,Notice,Panel,TableWrap} from '@/components/ui';

export default function BonusReviewsLive({businessId,canEdit}){
  const params={business:businessId};
  const {data,error,refresh}=useLive(()=>canEdit?api('/first-visit-bonus/',{params}):Promise.resolve(null),[businessId,canEdit],30000);
  const {data:reviews,error:reviewError}=useLive(()=>api('/verified-reviews/summary/',{params}),[businessId],30000);
  const [draft,setDraft]=useState(null),[draftRevision,setDraftRevision]=useState(null),[busy,setBusy]=useState(false),[saveError,setSaveError]=useState(null),[message,setMessage]=useState('');
  const current=draft||data?.bonus;
  const update=(key,value)=>{if(!draft)setDraftRevision(data.revision);setDraft({...current,[key]:value});setMessage('');};
  function toggle(key,id){update(key,current[key].includes(id)?current[key].filter(x=>x!==id):[...current[key],id]);}
  async function save(){
    setBusy(true);setSaveError(null);setMessage('');
    try{
      await api('/first-visit-bonus/',{method:'PATCH',params,data:{...draft,revision:draftRevision}});
      setDraft(null);setDraftRevision(null);await refresh();setMessage('Bonus settings saved.');
    }catch(e){setSaveError(e);}finally{setBusy(false);}
  }
  return <>
    {canEdit&&<Panel title="First-time customer bonus">
      <ErrorNotice error={error||saveError}/>
      {!current?<p>Loading saved settings…</p>:<>
        {!data?.verification_available&&<Notice tone="warning">Phone verification is not configured. Customers cannot claim a verified first-time bonus yet.</Notice>}
        {draft&&data?.revision!==draftRevision&&<Notice tone="warning">Settings changed elsewhere. Reset the draft and reload before saving.</Notice>}
        <label><input type="checkbox" checked={current.enabled} onChange={e=>update('enabled',e.target.checked)}/> Enable first-time bonus</label>
        <div className="form-grid">
          <Field label="Bonus type"><select value={current.type} onChange={e=>update('type',e.target.value)}><option value="percentage">Percentage</option><option value="fixed">Fixed amount (BDT)</option></select></Field>
          <Field label="Bonus value"><input type="number" min="0" step=".01" max={current.type==='percentage'?100:undefined} value={current.value} onChange={e=>update('value',e.target.value)}/></Field>
          <Field label="Minimum visit value (BDT)"><input type="number" min="0" step=".01" value={current.minimum} onChange={e=>update('minimum',e.target.value)}/></Field>
          <Field label="Valid from"><input type="date" value={current.valid_from||''} onChange={e=>update('valid_from',e.target.value||null)}/></Field>
          <Field label="Valid until"><input type="date" value={current.valid_until||''} onChange={e=>update('valid_until',e.target.value||null)}/></Field>
          <Field label="Stacking policy"><select value={String(current.stacking)} onChange={e=>update('stacking',e.target.value==='true')}><option value="false">Do not combine offers</option><option value="true">Combine with package discount</option></select></Field>
        </div>
        <div className="form-grid">{[['services','service_ids'],['branches','branch_ids']].map(([key,field])=><fieldset key={key}><legend>Applicable {key}</legend>
          <Button size="sm" variant="outline" onClick={()=>update(field,(data?.[key]||[]).filter(x=>x.is_active).map(x=>x.id))}>Select all active</Button>
          <Button size="sm" variant="outline" onClick={()=>update(field,[])}>Deselect all</Button>
          {(data?.[key]||[]).map(row=><label key={row.id} style={{display:'block'}}><input type="checkbox" checked={current[field].includes(row.id)} onChange={()=>toggle(field,row.id)}/>{row.name}{row.is_active?'':' · inactive'}</label>)}
        </fieldset>)}</div>
        <div className="form-actions"><Button size="sm" variant="outline" disabled={busy} onClick={()=>{setDraft(null);setDraftRevision(null);refresh();}}>Reset / reload</Button><Button size="sm" loading={busy} disabled={!draft||data?.revision!==draftRevision||!draft.value||!draft.minimum} onClick={save}>Save bonus settings</Button></div>
        {message&&<p role="status">{message}</p>}
      </>}
    </Panel>}
    <Panel title="Verified completed-service reviews"><ErrorNotice error={reviewError}/>
      {reviews?<><p>{reviews.count} verified reviews · {reviews.average==null?'No rating':`${reviews.average.toFixed(1)} / 5`}</p>
        {[5,4,3,2,1].map(n=><div key={n}>{n} stars · {reviews.distribution.find(x=>x.rating===n)?.count||0}</div>)}
        <TableWrap><thead><tr><th>Service</th><th>Reviews</th><th>Rating</th></tr></thead><tbody>{reviews.services.map(row=><tr key={row.stage__offering__service_id}><td>{row.stage__offering__service__name}</td><td>{row.count}</td><td>{Number(row.average).toFixed(1)}</td></tr>)}</tbody></TableWrap>
        <TableWrap><thead><tr><th>Staff</th><th>Reviews</th><th>Rating</th></tr></thead><tbody>{reviews.staff.map(row=><tr key={row.stage__assigned_staff_id}><td>{row.stage__assigned_staff__user__first_name||`Staff ${row.stage__assigned_staff_id}`}</td><td>{row.count}</td><td>{Number(row.average).toFixed(1)}</td></tr>)}</tbody></TableWrap>
      </>:<p>Loading verified reviews…</p>}
    </Panel>
  </>;
}
