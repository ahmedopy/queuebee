'use client';
import {useState} from 'react';
import Link from 'next/link';
import {api} from '@/lib/api';
import {Button,ErrorNotice,Field,Notice} from '@/components/ui';
import {useCustomerLanguage} from '@/hooks/use-customer-language';
import styles from './customer-journey.module.css';

export default function BranchRecommendationsLive({base,ids,busy,specialAssistance=false}){
  const {t}=useCustomerLanguage();
  const [result,setResult]=useState(null),[error,setError]=useState(null),[working,setWorking]=useState(false),[sort,setSort]=useState('least_wait'),[location,setLocation]=useState(null),[travel,setTravel]=useState(false);
  const key=ids.join(',')+':'+specialAssistance;
  async function request(){
    setWorking(true);setError(null);setResult(null);
    try{const res=await api(`${base}/branch-recommendations/`,{method:'POST',data:{branch_service_ids:ids,sort,include_travel:travel,...(specialAssistance?{special_assistance:true}:{}),...(location?{location}:{})}});setResult({...res,key});}
    catch(e){setError(e);}finally{setWorking(false);}
  }
  function locate(){
    if(!navigator.geolocation){setError(new Error(t('Location unavailable')));return;}
    setWorking(true);
    navigator.geolocation.getCurrentPosition(p=>{setLocation({latitude:p.coords.latitude,longitude:p.coords.longitude});setResult(null);setWorking(false);},()=>{setError(new Error(t('Location unavailable')));setWorking(false);},{timeout:10000,maximumAge:60000});
  }
  const visible=result?.key===key?result:null;
  return <section className={styles.panel}>
    <h2>{t('Find an available branch')}</h2>
    <ErrorNotice error={error}/>
    <div className={styles.actions}><Button variant="outline" size="sm" disabled={working||busy} onClick={locate}>{t('Use my location')}</Button>
      {location&&<Button variant="outline" size="sm" onClick={()=>{setLocation(null);setTravel(false);setResult(null);}}>{t('Clear location')}</Button>}</div>
    {location&&<label><input type="checkbox" checked={travel} onChange={e=>{setTravel(e.target.checked);setResult(null);}}/>{t('Allow route provider to estimate travel time')}</label>}
    <Field label={t('Sort branches')}><select value={sort} onChange={e=>{setSort(e.target.value);setResult(null);}}><option value="least_wait">{t('Least wait')}</option><option value="nearest">{t('Nearest')}</option><option value="best_fit">{t('Best fit')}</option></select></Field>
    <Button variant="outline" disabled={working||busy} loading={working} onClick={request}>{t('Compare branches')}</Button>
    {visible&&!visible.ranking_available&&<Notice>{t('This ranking is unavailable with current location, travel or queue data.')}</Notice>}
    {visible?.branches.map(row=><div className={styles.panel} key={row.id}><strong>{row.name}</strong>
      <div className={styles.row}><span>{t('Straight-line distance (km)')}</span><strong>{row.straight_line_distance_km??'—'}</strong></div>
      <div className={styles.row}><span>{t('Travel time (minutes)')}</span><strong>{row.travel_minutes??'—'}</strong></div>
      <div className={styles.row}><span>{t('Estimated first-service wait (minutes)')}</span><strong>{row.estimated_first_service_wait_minutes??'—'}</strong></div>
      <div className={styles.row}><span>{t('Total estimated time (minutes)')}</span><strong>{row.total_minutes??'—'}</strong></div>
      {row.slug!==base.split('/').at(-1)&&<Link className="btn btn-outline btn-sm" href={`/q/${base.split('/').at(-2)}/${row.slug}`}>{t('Open branch')}</Link>}
    </div>)}
  </section>;
}
