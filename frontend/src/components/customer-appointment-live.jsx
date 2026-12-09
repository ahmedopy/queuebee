'use client';
import {useState} from 'react';
import {useRouter} from 'next/navigation';
import {api} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {useCustomerLanguage} from '@/hooks/use-customer-language';
import {Button,Field,ErrorNotice,Notice} from '@/components/ui';
import styles from './customer-journey.module.css';

export default function CustomerAppointmentLive({base,selections,packageId,requestId,disabled}){
 const router=useRouter(),{t}=useCustomerLanguage();
 const {data:capability}=useLive(()=>api(`${base}/appointment-capability/`),[base],30000);
 const {data:identity}=useLive(()=>api(`${base}/identity/`),[base],10000);
 const [start,setStart]=useState(''),[slotStart,setSlotStart]=useState(null),[day,setDay]=useState(''),[slots,setSlots]=useState(null),[quote,setQuote]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(null);
 if(!capability?.enabled)return null;
 const valid=selections.length>0&&selections.every(s=>s.preferred_staff_id!==0);
 const request=start?{starts_at:slotStart||new Date(start).toISOString(),selections,package_id:packageId||null}:null;
 const searchKey=JSON.stringify({base,day,selections,packageId}),currentSlots=slots?.key===searchKey?slots:null;
 async function discover(cursor=0){setBusy(true);setError(null);setSlots(null);try{const r=await api(`${base}/appointment-slots/`,{method:'POST',data:{day,cursor,selections,package_id:packageId||null}});setSlots({...r,key:searchKey});}catch(e){setError(e);}finally{setBusy(false);}}
 function chooseSlot(value){const d=new Date(value);setStart(new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16));setSlotStart(value);setQuote(null);}
 const key=JSON.stringify(request),confirmed=quote?.key===key?quote:null;
 async function review(){setBusy(true);setError(null);setQuote(null);try{const q=await api(`${base}/appointment-quote/`,{method:'POST',data:request});setQuote({...q,key});}catch(e){setError(e);}finally{setBusy(false);}}
 async function book(){if(!confirmed)return;setBusy(true);setError(null);
 try{const k=`qb_appointment_${base}_${confirmed.quote_hash}`;let id=sessionStorage.getItem(k);if(!id){id=requestId();sessionStorage.setItem(k,id);}
 const a=await api(`${base}/appointments/`,{method:'POST',data:{...request,request_id:id,quote_hash:confirmed.quote_hash}});
 if(!a.token)throw new Error('Missing reservation token.');
 sessionStorage.removeItem(k);router.push(`/appointment/${a.token}`);
 }catch(e){setError(e);}finally{setBusy(false);}}
 return <section className={styles.panel}><h2>{t('Book an appointment')}</h2>
 <Notice>{t('A reservation does not create a queue ticket until check-in.')}</Notice>
 {!capability.verification_available?<Notice tone="warning">{t('Phone verification is unavailable.')}</Notice>:!identity?.verified?<Notice>{t('Verify your mobile number above to book an appointment.')}</Notice>:<>
 <Field label={t('Appointment date (branch time)')}><input type="date" value={day} disabled={disabled||busy} onChange={e=>{setDay(e.target.value);setSlots(null);}}/></Field>
 <Button size="sm" variant="outline" disabled={disabled||busy||!day||!valid} onClick={()=>discover()}>{t('Find available times')}</Button>
 {currentSlots&&<div className={styles.stack}><Notice>{t('Availability is not reserved until confirmation.')} · {currentSlots.timezone}</Notice>{currentSlots.slots.length===0&&<p>{t('No available times in this interval.')}</p>}{currentSlots.slots.map(s=><Button key={s.starts_at} size="sm" variant="outline" disabled={busy||disabled} onClick={()=>chooseSlot(s.starts_at)}>{new Date(s.starts_at).toLocaleString()} · {s.price_snapshot.currency} {s.price_snapshot.total}</Button>)}{currentSlots.next_cursor!=null&&<Button size="sm" variant="outline" disabled={busy||disabled} onClick={()=>discover(currentSlots.next_cursor)}>{t('Next times')}</Button>}</div>}
 <Field label={t('Appointment start (your local time)')}><input type="datetime-local" step={capability.policy.slot_minutes*60} value={start} disabled={disabled||busy} onChange={e=>{setStart(e.target.value);setSlotStart(null);setQuote(null);}}/></Field>
 <Button size="sm" variant="outline" loading={busy} disabled={disabled||!start||!valid} onClick={review}>{t('Review appointment')}</Button>
 {confirmed&&<div className={styles.stack}><strong>{confirmed.price_snapshot.currency} {confirmed.price_snapshot.total}</strong>
 {confirmed.stages.map(s=><div key={s.branch_service_id}>{new Date(s.starts_at).toLocaleString()} – {new Date(s.ends_at).toLocaleTimeString()} · {t('Staff')} #{s.staff_id}</div>)}
 <Button loading={busy} disabled={disabled} onClick={book}>{t('Confirm reservation')}</Button></div>}
 </>}
 <ErrorNotice error={error}/>
 </section>;
}
