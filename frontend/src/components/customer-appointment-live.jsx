'use client';
import {useState} from 'react';
import {useRouter} from 'next/navigation';
import {api} from '@/lib/api';
import {useCustomerLanguage} from '@/hooks/use-customer-language';
import {Button,Field,ErrorNotice,Notice} from '@/components/ui';
import CustomerIdentityLive from './customer-identity-live';
import styles from './customer-journey.module.css';

export default function CustomerAppointmentLive({base,capability,selections,packageId,requestId,disabled,setBusy,valid,specialAssistance=false}){
 const router=useRouter(),{t,language}=useCustomerLanguage();
 const [start,setStart]=useState(''),[slotStart,setSlotStart]=useState(null),[day,setDay]=useState(''),[slots,setSlots]=useState(null),[quote,setQuote]=useState(null),[error,setError]=useState(null);
 const [identityRevision,setIdentityRevision]=useState(0);
 if(!capability?.enabled)return <Notice tone="warning">{t('Appointments are not available.')}</Notice>;
 const dayValid=day&&day>=capability.min_day&&day<=capability.max_day;
 const request=start?{starts_at:slotStart||new Date(start).toISOString(),selections,package_id:packageId||null,...(specialAssistance?{special_assistance:true}:{})}:null;
 const searchKey=JSON.stringify({base,day,selections,packageId,specialAssistance}),currentSlots=slots?.key===searchKey?slots:null;
 const key=JSON.stringify({base,day,request}),confirmed=quote?.key===key?quote:null;
 const branchTime=value=>new Date(value).toLocaleString(language==='bn'?'bn-BD':'en-BD',{timeZone:capability.timezone});
 async function discover(cursor=0){if(disabled||!valid||!dayValid)return;setBusy(true);setError(null);setSlots(null);try{const r=await api(`${base}/appointment-slots/`,{method:'POST',data:{day,cursor,selections,package_id:packageId||null,...(specialAssistance?{special_assistance:true}:{})}});setSlots({...r,key:searchKey});}catch(e){setError(e);}finally{setBusy(false);}}
 function chooseSlot(value){const d=new Date(value);setStart(new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16));setSlotStart(value);setQuote(null);setError(null);}
 async function review(){if(disabled||!valid||!request)return;setBusy(true);setError(null);setQuote(null);try{const q=await api(`${base}/appointment-quote/`,{method:'POST',data:request});setQuote({...q,key});}catch(e){setError(e);}finally{setBusy(false);}}
 async function book(verified){if(disabled||!confirmed||!valid||!verified||!capability.verification_available)return;setBusy(true);setError(null);
 try{const k=`qb_appointment_${base}_${confirmed.quote_hash}`;let id=sessionStorage.getItem(k);if(!id){id=requestId();sessionStorage.setItem(k,id);}
 const a=await api(`${base}/appointments/`,{method:'POST',data:{...request,request_id:id,quote_hash:confirmed.quote_hash}});
 if(!a.token)throw new Error('Missing reservation token.');
 sessionStorage.removeItem(k);router.push(`/appointment/${a.token}`);
 }catch(e){setError(e);
 if(e.status===403)setIdentityRevision(n=>n+1);
 if(['QUOTE_CHANGED','SLOT_UNAVAILABLE','BOOKING_WINDOW','OUTSIDE_SCHEDULE','PACKAGE_UNAVAILABLE','CUSTOMER_OVERLAP','BRANCH_UNAVAILABLE','APPOINTMENTS_DISABLED','SERVICE_UNCONFIGURED','FEATURE_DISABLED','PAYMENT_NOT_AVAILABLE','SLOT_ALIGNMENT'].includes(e.code)){setQuote(null);setSlots(null);}
 }finally{setBusy(false);}}
 return <section className={styles.panel}><h2>{t('Book an appointment')}</h2>
 <Notice>{t('A reservation does not create a queue ticket until check-in.')}</Notice>
 <Field label={t('Appointment date (branch time)')}><input type="date" min={capability.min_day} max={capability.max_day} value={day} disabled={disabled} onChange={e=>{setDay(e.target.value);setSlots(null);setStart('');setSlotStart(null);setQuote(null);setError(null);}}/></Field>
 <Button size="sm" variant="outline" disabled={disabled||!dayValid||!valid} onClick={()=>discover()}>{t('Find available times')}</Button>
 {currentSlots&&<div className={styles.stack}><Notice>{t('Availability is not reserved until confirmation.')} · {currentSlots.timezone}</Notice>{currentSlots.slots.length===0&&<p>{t('No available times in this interval.')}</p>}{currentSlots.slots.map(s=><Button key={s.starts_at} size="sm" variant="outline" disabled={disabled} onClick={()=>chooseSlot(s.starts_at)}>{slotStart===s.starts_at?'✓ ':''}{branchTime(s.starts_at)} · {s.price_snapshot.currency} {s.price_snapshot.total}</Button>)}{currentSlots.next_cursor!=null&&<Button size="sm" variant="outline" disabled={disabled} onClick={()=>discover(currentSlots.next_cursor)}>{t('Next times')}</Button>}</div>}
 <Field label={t('Appointment start (your local time)')}><input type="datetime-local" step={capability.policy.slot_minutes*60} value={start} disabled={disabled} onChange={e=>{setStart(e.target.value);setSlotStart(null);setQuote(null);setError(null);}}/></Field>
 <Button size="sm" variant="outline" disabled={disabled||!start||!valid} onClick={review}>{t('Review appointment')}</Button>
 {confirmed&&<div className={styles.stack}>
 <h3>{t('Review appointment')}</h3>
 <Notice>{t('Availability is not reserved until confirmation.')}</Notice>
 <strong>{confirmed.price_snapshot.currency} {confirmed.price_snapshot.total}</strong>
 {confirmed.stages.map(s=><div key={s.branch_service_id}>{branchTime(s.starts_at)} – {branchTime(s.ends_at)} · {t('Staff')} #{s.staff_id}</div>)}
 {!capability.verification_available?<Notice tone="warning">{t('Phone verification is unavailable. You can review appointments but cannot confirm a reservation.')}</Notice>:<CustomerIdentityLive key={identityRevision} base={base} required disabled={disabled}>{verified=><Button disabled={disabled||!verified||!valid} onClick={()=>book(verified)}>{t('Confirm reservation')}</Button>}</CustomerIdentityLive>}
 </div>}
 <ErrorNotice error={error}/>
 </section>;
}
