'use client';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { api } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { Button, Field, ErrorNotice, Notice } from '@/components/ui';
import { useCustomerLanguage } from '@/hooks/use-customer-language';
import styles from './customer-journey.module.css';
import {LocationProof} from './customer-provider-actions';
import CustomerIdentityLive from './customer-identity-live';
import BranchRecommendationsLive from './branch-recommendations-live';
import CustomerAppointmentLive from './customer-appointment-live';

export default function ManagedJourneyJoin({base, services, busy, setBusy, requestId, visitType, appointmentCapability, specialAssistance=false}) {
  const router=useRouter();
  const {t}=useCustomerLanguage();
  const [channel,setChannel]=useState('walkin'),[proof,setProof]=useState('');
  const {data:remote}=useLive(()=>api(`${base}/remote-capability/`),[base],15000);
  const [mode,setMode]=useState('automatic');
  const [staff,setStaff]=useState({});
  const [packageId,setPackageId]=useState('');
  const [quote,setQuote]=useState(null);
  const [error,setError]=useState(null);
  const ids=services.map(s=>Number(s.branch_service_id || s.id));
  const key=ids.join(',');
  const {data: options,error: optionsError,loading}=useLive(async()=>Promise.all(ids.map(id=>api(`${base}/staff-options/`,{params:{branch_service_id:id,...(specialAssistance?{special_assistance:true,visit_type:visitType}:{})}}))),[base,key,specialAssistance,visitType],15000);
  const {data: catalog}=useLive(()=>api(`${base}/packages/`),[base],15000);
  const packages=(catalog?.packages||[]).filter(p=>p.branch_service_ids.length===ids.length&&p.branch_service_ids.every(id=>ids.includes(id)));
  const optionsReady=ids.length>0&&options?.length===ids.length;
  const preferredEnabled=specialAssistance&&optionsReady&&options.every(item=>item.preferred_staff_enabled===true);
  const preferredAvailable=optionsReady&&(specialAssistance
    ?preferredEnabled&&options.some(item=>item.staff?.length>0)
    :options.every(item=>item.staff?.length>0));
  const preferred=mode==='preferred'&&preferredAvailable;
  const selections=ids.map(id=>({branch_service_id:id,preferred_staff_id:preferred?(specialAssistance?Number(staff[id]||0)||null:Number(staff[id]||0)):null}));
  const valid=ids.length>0&&ids.length<=10&&(mode==='automatic'||(preferred&&
    (specialAssistance
      ?selections.some(s=>s.preferred_staff_id!==null)&&selections.every((s,i)=>s.preferred_staff_id===null||options?.[i]?.staff?.some(m=>m.id===s.preferred_staff_id))
      :selections.every((s,i)=>s.preferred_staff_id>0&&options?.[i]?.staff?.some(m=>m.id===s.preferred_staff_id)))));
  const selectionKey=JSON.stringify({selections,package_id:packageId?Number(packageId):null,channel,...(specialAssistance?{special_assistance:true}:{})});
  const activeQuote=quote?.selectionKey===selectionKey?quote:null;
  async function review(){
    setBusy(true);setError(null);setQuote(null);
    try{
      const result=await api(`${base}/journey-quote/`,{method:'POST',data:JSON.parse(selectionKey)});
      setQuote({...result,selectionKey});
    }catch(e){setError(e);}finally{setBusy(false);}
  }
  async function join(){
    if(!activeQuote||!valid||!activeQuote.join_enabled||(channel==='remote'&&(!remote?.available||!proof.trim())))return;
    setBusy(true);setError(null);
    const pendingKey=`qb_journey_pending_${base}_${activeQuote.quote_hash}_${selectionKey}`;
    try{
      let id=sessionStorage.getItem(pendingKey);
      if(!id){id=requestId();sessionStorage.setItem(pendingKey,id);}
      const result=await api(`${base}/journeys/`,{method:'POST',data:{...JSON.parse(selectionKey),quote_hash:activeQuote.quote_hash,request_id:id,...(channel==='remote'?{location_proof:proof.trim()}:{})}});
      if(!result?.tracking_token)throw new Error('Missing journey tracking token.');
      sessionStorage.removeItem(pendingKey);
      router.push(`/journey/${result.tracking_token}`);
    }catch(e){
      setError(e);
      if(e.code==='QUOTE_CHANGED')setQuote(null);
    }finally{setBusy(false);}
  }
  if(!ids.length)return null;
  return <div className={styles.stack}>
    <ErrorNotice error={visitType==='queue'?(error||optionsError):(specialAssistance||mode==='preferred')?optionsError:null}/>
    {visitType==='queue'&&(remote?.available||channel==='remote')&&<Field label={t('Join method')}><select disabled={busy} value={channel} onChange={e=>{setChannel(e.target.value);setProof('');setQuote(null);}}><option value='walkin'>{t('At the branch')}</option>{remote?.available&&<option value='remote'>{t('Join remotely')}</option>}</select></Field>}
    {visitType==='queue'&&channel==='remote'&&<><Notice>{t('Arrival verification is required before calling.')} {remote?.policy?.arrival_minutes??'—'} {t('min')}</Notice><LocationProof base={base} value={proof} onChange={setProof} disabled={busy}/></>}
    <fieldset className={styles.staffPreference} disabled={busy}>
      <legend>{t('Staff preference')}</legend>
      <label className={styles.choice}><input type="radio" name="managed-staff" checked={mode==='automatic'} onChange={()=>{setMode('automatic');setQuote(null);}}/>{t('No preference — Best fit')}</label>
      {(preferredAvailable||mode==='preferred'||(specialAssistance&&(!optionsReady||preferredEnabled)))&&<label className={styles.choice}><input type="radio" name="managed-staff" disabled={!preferredAvailable} checked={mode==='preferred'} onChange={()=>{setMode('preferred');setQuote(null);}}/>{t('Choose preferred staff')}</label>}
      {specialAssistance&&preferredEnabled&&!preferredAvailable&&mode!=='preferred'&&<Notice tone='warning'>{t('No qualified dedicated-counter staff are available for the selected services.')}</Notice>}
      {mode==='preferred'&&!preferredAvailable&&<Notice tone='warning'>{t('No qualified staff is currently available for the selected services. Choose automatic assignment or try again later.')}</Notice>}
      {preferred&&services.map((service,i)=><Field key={ids[i]} label={service.name}>
        <select value={staff[ids[i]]||''} disabled={loading||!!optionsError||(specialAssistance&&!options?.[i]?.staff?.length)} onChange={e=>{setStaff(prev=>({...prev,[ids[i]]:e.target.value}));setQuote(null);}}>
          <option value="">{t(specialAssistance?'No preference — Best fit':'Preferred staff')}</option>
          {(options?.[i]?.staff||[]).map(m=><option key={m.id} value={m.id}>{m.display_name}{m.average_rating!=null?` · ${m.average_rating}/5 (${m.review_count})`:''}</option>)}
        </select>
      </Field>)}
    </fieldset>
    {packages.length>0&&<Field label={t('Package offer')}><select value={packageId} disabled={busy} onChange={e=>{setPackageId(e.target.value);setQuote(null);}}><option value="">{t('Individual services')}</option>{packages.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>}
    {ids.length>10&&<Notice tone="warning">{t('Select no more than 10 services.')}</Notice>}
    {visitType==='appointment'?<CustomerAppointmentLive specialAssistance={specialAssistance} base={base} capability={appointmentCapability} selections={selections} packageId={packageId?Number(packageId):null} requestId={requestId} disabled={busy} setBusy={setBusy} valid={valid}/>:<>
    <CustomerIdentityLive base={base} disabled={busy} onChange={()=>setQuote(null)}/>
    <BranchRecommendationsLive base={base} ids={ids} busy={busy} specialAssistance={specialAssistance}/>
    {activeQuote&&<section className={styles.panel}>
      <h2>{t('Review your visit')}</h2>
      <div className={styles.row}><span>{t('Subtotal')}</span><strong>{activeQuote.price_snapshot.currency} {activeQuote.price_snapshot.subtotal}</strong></div>
      <div className={styles.row}><span>{t('Discount')}</span><strong>{activeQuote.price_snapshot.discount}</strong></div>
      <div className={styles.row}><span>{t('First-time bonus')}</span><strong>{activeQuote.price_snapshot.currency} {activeQuote.price_snapshot.bonus}</strong></div>
      <div className={styles.row}><span>{t('Total')}</span><strong>{activeQuote.price_snapshot.total}</strong></div>
      {!activeQuote.join_enabled&&<Notice tone="warning">{t('This visit requires payment before service, but payment is unavailable at this branch. Please contact reception.')}</Notice>}
    </section>}
    <Button onClick={review} loading={busy} disabled={!valid}>{t('Review price and availability')}</Button>
    {activeQuote&&<Button onClick={join} loading={busy} disabled={!valid||!activeQuote.join_enabled||(channel==='remote'&&(!remote?.available||!proof.trim()))}>{t('Join selected services')}</Button>}
    </>}
  </div>;
}
