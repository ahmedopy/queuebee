'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {Button,Field,ErrorNotice,Notice} from '@/components/ui';
import {useCustomerLanguage} from '@/hooks/use-customer-language';

export function LocationProof({base,value,onChange,disabled}){
  const {t}=useCustomerLanguage();
  const [url,setUrl]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(null);
  async function start(){
    setBusy(true);setError(null);setUrl('');
    try{const result=await api(`${base}/location-session/`,{method:'POST',data:{}});setUrl(result.url);}
    catch(e){setError(e);}finally{setBusy(false);}
  }
  return <><Button variant="outline" disabled={disabled} loading={busy} onClick={start}>{t('Request location verification')}</Button>
    {url&&<Notice><a href={url} target="_blank" rel="noopener noreferrer">{t('Open verification provider')}</a> · {t('Copy the fresh proof returned by the provider below.')}</Notice>}
    <ErrorNotice error={error}/><Field label={t('Verified location proof')}><input type="text" autoComplete="off" value={value} disabled={disabled} onChange={e=>onChange(e.target.value)} maxLength={4096}/></Field></>;
}

export function NotificationPreference({base,disabled}){
  const {t}=useCustomerLanguage();
  const {data,error,refresh}=useLive(()=>api(`${base}/notification-preference/`),[base],30000);
  const [busy,setBusy]=useState(false),[problem,setProblem]=useState(null);
  async function update(enabled){setBusy(true);setProblem(null);try{await api(`${base}/notification-preference/`,{method:'POST',data:{enabled}});await refresh();}catch(e){setProblem(e);}finally{setBusy(false);}}
  if(!data?.available&&!data?.enabled)return null;
  return <><ErrorNotice error={error||problem}/><label><input type="checkbox" checked={!!data.enabled} disabled={disabled||busy||!!error||(!data.available&&!data.enabled)} onChange={e=>update(e.target.checked)}/> {t('Receive external visit and appointment notifications for this business')}</label></>;
}
