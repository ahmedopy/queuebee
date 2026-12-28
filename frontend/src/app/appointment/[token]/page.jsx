'use client';
import {useState} from 'react';
import {useParams,useRouter} from 'next/navigation';
import {api} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {useCustomerLanguage} from '@/hooks/use-customer-language';
import {NotificationPreference} from '@/components/customer-provider-actions';
import Brand from '@/components/brand';
import CustomerLanguageSwitch from '@/components/customer-language-switch';
import {Button,Field,Notice,ErrorNotice,StatusPill,Modal} from '@/components/ui';
import styles from '@/components/customer-journey.module.css';

export default function AppointmentTracking(){
 const {token}=useParams(),router=useRouter(),{t,language}=useCustomerLanguage();
 const base=`/public/appointments/${token}`;
 const {data,error,loading,refresh}=useLive(()=>api(`${base}/`),[token],15000);
 const [busy,setBusy]=useState(false),[problem,setProblem]=useState(null),[start,setStart]=useState(''),[quote,setQuote]=useState(null),[cancel,setCancel]=useState(false),[keepStaff,setKeepStaff]=useState(true);
 const enabled=!busy&&!loading&&!error&&data?.state==='RESERVED';
 const request=data&&start?{starts_at:new Date(start).toISOString(),selections:data.stages.map(s=>({branch_service_id:s.branch_service_id,preferred_staff_id:keepStaff?s.staff_id:null})),package_id:data.price_snapshot.package_id}:null;
 async function act(action,body={}){setBusy(true);setProblem(null);try{const r=await api(`${base}/${action}/`,{method:'POST',data:body});
 if(action==='reschedule-quote')setQuote({...r,request});
 else {setQuote(null);setCancel(false);await refresh();if(r.journey_token)router.push(`/journey/${r.journey_token}`);}
 }catch(e){setProblem(e);}finally{setBusy(false);}}
 return <div lang={language} className={`public-body ${styles.surface} ${styles.tracking}`}><header className="public-topbar"><Brand href="/login"/><CustomerLanguageSwitch/></header>
 <main className="public-main"><div className={styles.stack}><ErrorNotice error={error||problem} onRetry={refresh}/>
 {error&&<Notice tone="warning">{t('Return to the original branch link and verify your phone again if your verification expired.')}</Notice>}
 {loading&&<p>{t('Checking your ticket…')}</p>}
 {data&&<><section className={styles.panel}><h1>{t('Your appointment')}</h1><StatusPill status={data.state}/><p>{new Date(data.starts_at).toLocaleString(language==='bn'?'bn-BD':'en-BD')}</p><p>{data.price_snapshot.currency} {data.price_snapshot.total}</p>
 {data.stages.map(s=><div key={s.position}>{s.position}. {s.service} · {new Date(s.starts_at).toLocaleTimeString()} · {t('Staff')} #{s.staff_id}</div>)}
 {data.journey_token?<Button onClick={()=>router.push(`/journey/${data.journey_token}`)}>{t('Track your visit')}</Button>:<Button disabled={!enabled} loading={busy} onClick={()=>act('check-in')}>{t('Check in')}</Button>}</section>
 {data.state==='RESERVED'&&data.change_proposals?.filter(p=>p.state==='PENDING').map(p=><section className={styles.panel} key={p.id}><h2>{t('Proposed appointment change')}</h2><p>{p.reason}</p><Notice>{t('Your original reservation stays confirmed until you accept.')}</Notice><p>{p.plan.price_snapshot.currency} {p.plan.price_snapshot.total}</p>{p.plan.stages.map(s=><div key={s.branch_service_id}>{new Date(s.starts_at).toLocaleString()} – {new Date(s.ends_at).toLocaleTimeString()} · {t('Staff')} #{s.staff_id}</div>)}<Button disabled={!enabled} loading={busy} onClick={()=>act(`change-proposals/${p.id}`,{accept:true})}>{t('Accept change')}</Button><Button variant="outline" disabled={!enabled} onClick={()=>act(`change-proposals/${p.id}`,{accept:false})}>{t('Decline change')}</Button></section>)}
 {data.state==='RESERVED'&&<section className={styles.panel}><h2>{t('Reschedule appointment')}</h2><Field label={t('Appointment start (your local time)')}><input type="datetime-local" value={start} disabled={!enabled} onChange={e=>{setStart(e.target.value);setQuote(null);}}/></Field>
 <label><input type="checkbox" checked={keepStaff} disabled={!enabled} onChange={e=>{setKeepStaff(e.target.checked);setQuote(null);}}/> {t('Keep the currently reserved staff')}</label>
 <Button disabled={!enabled||!start} onClick={()=>act('reschedule-quote',request)}>{t('Review appointment')}</Button>
 {quote&&quote.revision===data.revision&&<><p>{quote.price_snapshot.currency} {quote.price_snapshot.total}</p>{quote.stages.map(s=><div key={s.branch_service_id}>{new Date(s.starts_at).toLocaleString()} · {t('Staff')} #{s.staff_id}</div>)}<Button disabled={!enabled} onClick={()=>act('reschedule',{...quote.request,revision:quote.revision,quote_hash:quote.quote_hash})}>{t('Confirm reschedule')}</Button></>}
 <Button variant="danger-outline" disabled={!enabled} onClick={()=>setCancel(true)}>{t('Cancel appointment')}</Button></section>}
 <section className={styles.panel}><h2>{t('Notifications')}</h2><NotificationPreference base={base} disabled={busy||!!error}/>{data.events?.map(e=><p key={e.id}>{t(e.kind)} · {new Date(e.created_at).toLocaleString()}</p>)}</section></>}
 </div></main><Modal open={cancel} title={t('Cancel appointment')} onClose={()=>!busy&&setCancel(false)}><Notice>{t('This action cannot be undone.')}</Notice><Button variant="danger" disabled={!enabled} loading={busy} onClick={()=>act('cancel',{revision:data.revision})}>{t('Confirm cancellation')}</Button></Modal></div>;
}
