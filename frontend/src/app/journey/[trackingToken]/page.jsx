'use client';
import { useState } from 'react';
import { useParams } from 'next/navigation';
import { api } from '@/lib/api';
import { useLive } from '@/hooks/use-live';
import { useCustomerLanguage } from '@/hooks/use-customer-language';
import {LocationProof,NotificationPreference} from '@/components/customer-provider-actions';
import Brand from '@/components/brand';
import CustomerLanguageSwitch from '@/components/customer-language-switch';
import { Button, ErrorNotice, Notice, Field, StatusPill, Modal } from '@/components/ui';
import styles from '@/components/customer-journey.module.css';

export default function JourneyTracking(){
  const {trackingToken}=useParams();
  const {language,t}=useCustomerLanguage();
  const path=`/public/journeys/${trackingToken}`;
  const {data,loading,error,refresh}=useLive(()=>api(`${path}/`),[trackingToken],8000);
  const {data:notifications}=useLive(()=>api(`${path}/notifications/`),[trackingToken],15000);
  const [busy,setBusy]=useState(false),[actionError,setActionError]=useState(null);
  const [proof,setProof]=useState('');
  async function checkout(){setBusy(true);setActionError(null);try{const result=await api(`${path}/checkout/`,{method:'POST',data:{}});window.location.assign(result.url);}catch(e){setActionError(e);}finally{setBusy(false);}}
  const [rating,setRating]=useState({}),[confirm,setConfirm]=useState(false);
  async function act(suffix,body={}){
    setBusy(true);setActionError(null);
    try{await api(`${path}/${suffix}/`,{method:'POST',data:body});await refresh();}
    catch(e){setActionError(e);await refresh();}finally{setBusy(false);}
  }
  const writable=!error&&!loading&&!busy&&data?.can_manage;
  return <div lang={language} className={`public-body ${styles.surface} ${styles.tracking}`}>
    <header className="public-topbar"><Brand href="/login"/><CustomerLanguageSwitch/><span>{t('Digital ticket tracking')}</span></header>
    <main className="public-main"><div className={styles.stack}>
      <ErrorNotice error={error||actionError} onRetry={refresh}/>
      {error&&data&&<Notice tone="warning">{t('Connection interrupted — last known status shown')}</Notice>}
      {loading&&<p>{t('Checking your ticket…')}</p>}
      {data&&<>
        <section className={styles.panel}><h1>{t('Your service journey')}</h1><StatusPill status={data.state}>{t(data.state)}</StatusPill>
          <div className={styles.row}><span>{t('Total')}</span><strong>{data.price_snapshot.currency} {data.price_snapshot.total}</strong></div>
          {data.admission_channel==='remote'&&<Notice>{data.arrived_at?t('Arrival verified'):<>{t('Remote arrival deadline')}: {data.arrival_deadline?new Date(data.arrival_deadline).toLocaleString(language==='bn'?'bn-BD':'en-BD'):'—'}. {t('Arrival verification is required before calling.')}</>}</Notice>}
          {data.admission_channel==='remote'&&!data.arrived_at&&['ACTIVE','BLOCKED'].includes(data.state)&&<><LocationProof base={path} value={proof} onChange={setProof} disabled={!writable}/><Button disabled={!writable||!proof.trim()} onClick={()=>act('arrival',{location_proof:proof.trim()})}>{t('Verify arrival')}</Button></>}
          {data.blocked_reason&&<Notice tone="warning">{t(data.blocked_reason)}</Notice>}
          {data.payment&&<Notice tone={data.payment.state==='DUE'?'warning':'success'}>{t(data.payment.state==='DUE'?'Payment due':'Payment recorded')} · {data.payment.currency} {data.payment.amount} · {t(data.payment.timing==='before'?'Before service':'After service')}</Notice>}
          {data.payment?.checkout_available&&<Button disabled={!writable} onClick={checkout}>{t('Pay online')}</Button>}
          {data.payment?.refund_state&&<Notice>{t("Refund")}: {t(data.payment.refund_state)}</Notice>}
          {data.payment?.reconciliation_required&&<Notice tone='warning'>{t('Payment requires review by the business.')}</Notice>}
          <NotificationPreference base={path} disabled={!writable}/>
        </section>
        {(data.transfer_proposals||[]).map(p=><section className={styles.panel} key={p.id}>
          <h2>{t('Alternative branch transfer')}</h2><p>{p.destination_name}</p>
          <Notice>{t('Your confirmed price is unchanged. Accepting allows replacement staff at the destination. Declining keeps your current visit.')}</Notice>
          {p.remaining_services.map(row=><div className={styles.row} key={row.position}><span>{row.name}</span><strong>{row.duration_minutes??'—'} {t('min')}</strong></div>)}
          <div className={styles.actions}><Button disabled={!writable} onClick={()=>act(`branch-transfers/${p.id}`,{accept:true})}>{t('Accept')}</Button>
          <Button variant="outline" disabled={!writable} onClick={()=>act(`branch-transfers/${p.id}`,{accept:false})}>{t('Decline')}</Button></div>
        </section>)}
        {data.stages.map(stage=><section className={styles.panel} key={stage.position}>
          <h2>{stage.position}. {stage.service_name}</h2><StatusPill status={stage.status}>{t(stage.status)}</StatusPill>
          {stage.display_token&&<div className={styles.token}>{stage.display_token}</div>}
          {stage.counter_number!=null&&<p>{t('Assigned counter')}: {stage.counter_number}</p>}
          {stage.estimate&&<div className={styles.row}><span>{t('People ahead')}</span><strong>{stage.estimate.number_ahead??'—'}</strong></div>}
          {stage.estimate&&<div className={styles.row}><span>{t('Estimated wait (minutes)')}</span><strong>{stage.estimate.estimated_wait_minutes??'—'}</strong></div>}
          {stage.staff_change.map(p=><div key={p.id} className={styles.stack}><Notice>{t('Staff replacement request')}: {p.replacement_name}</Notice><div className={styles.actions}>
            <Button disabled={!writable} onClick={()=>act(`staff-decisions/${p.id}`,{accept:true})}>{t('Accept')}</Button>
            <Button variant="outline" disabled={!writable} onClick={()=>act(`staff-decisions/${p.id}`,{accept:false})}>{t('Decline')}</Button>
          </div></div>)}
          {stage.status==='COMPLETED'&&!stage.reviewed&&<><Field label={t('Rating')}><select disabled={!writable} value={rating[stage.position]||''} onChange={e=>setRating(prev=>({...prev,[stage.position]:e.target.value}))}><option value="">—</option>{[1,2,3,4,5].map(n=><option key={n} value={n}>{n}/5</option>)}</select></Field>
            <Button disabled={!writable||!rating[stage.position]} onClick={()=>act('reviews',{position:stage.position,rating:Number(rating[stage.position])})}>{t('Submit review')}</Button></>}
        </section>)}
        {data.state==='BLOCKED'&&data.blocked_reason!=='PAYMENT_REQUIRED'&&<Button disabled={!writable} onClick={()=>act('retry')}>{t('Retry next service')}</Button>}
        {(data.state==='BLOCKED'||data.stages.some(s=>s.status==='WAITING'))&&<Button variant="danger-outline" disabled={!writable} onClick={()=>setConfirm(true)}>{t('Cancel remaining visit')}</Button>}
        {notifications?.events?.length>0&&<section className={styles.panel}><h2>{t('Notifications')}</h2>{notifications.events.slice(-10).reverse().map(e=><p key={e.id}>{t(e.kind)} · {new Date(e.created_at).toLocaleString()}</p>)}</section>}
        <Button variant="outline" onClick={()=>refresh()}>{t('Refresh status')}</Button>
      </>}
    </div></main>
    <Modal open={confirm} onClose={()=>setConfirm(false)} title={t('Cancel your waiting ticket?')}><p>{t('This action cannot be undone.')}</p><div className="form-actions"><Button variant="outline" onClick={()=>setConfirm(false)}>{t('Keep ticket')}</Button><Button variant="danger" disabled={!writable} onClick={()=>{setConfirm(false);act('cancel');}}>{t('Cancel ticket')}</Button></div></Modal>
    <footer className="public-footer">{t('Powered by QueueBee · No more standing in line.')}</footer>
  </div>;
}
