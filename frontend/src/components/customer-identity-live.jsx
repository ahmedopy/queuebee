'use client';
import {useState} from 'react';
import {api} from '@/lib/api';
import {useLive} from '@/hooks/use-live';
import {Button,Field,ErrorNotice,Notice} from '@/components/ui';
import {useCustomerLanguage} from '@/hooks/use-customer-language';

export default function CustomerIdentityLive({base,onChange=()=>{},disabled,required=false,children}){
  const {t}=useCustomerLanguage();
  const {data,error,refresh}=useLive(()=>api(`${base}/identity/`),[base],30000);
  const [phone,setPhone]=useState(''),[code,setCode]=useState(''),[token,setToken]=useState(null);
  const [busy,setBusy]=useState(false),[actionError,setActionError]=useState(null);
  async function submit(action){
    if(busy||disabled)return;
    setBusy(true);setActionError(null);
    try{
      if(action==='start'){
        const result=await api(`${base}/identity/start/`,{method:'POST',data:{phone:phone.trim()}});
        setToken(result.token);setCode('');onChange();
      }else if(action==='confirm'){
        await api(`${base}/identity/confirm/`,{method:'POST',data:{token,code}});
        setToken(null);setCode('');setPhone('');onChange();await refresh();
      }else{
        await api(`${base}/identity/forget/`,{method:'POST',data:{}});
        setToken(null);setCode('');setPhone('');onChange();await refresh();
      }
    }catch(e){setActionError(e);}finally{setBusy(false);}
  }
  if(required&&!data&&!error)return <Notice>{t('Checking phone verification…')}</Notice>;
  if(required&&error)return <ErrorNotice error={error} onRetry={refresh}/>;
  if(!data?.verification_available)return <Notice>{t(required?'Phone verification is unavailable.':'Phone verification is unavailable. You can continue anonymously.')}</Notice>;
  return <fieldset disabled={busy||disabled||!!error}>
    <legend>{t(required?'Phone verification required to confirm':'Optional phone verification')}</legend>
    <ErrorNotice error={actionError||error}/>
    {data.verified?<><Notice>{t('Phone verified')} · {t('Completed visits')}: {data.completed_visits}</Notice><Button size="sm" variant="outline" onClick={()=>submit('forget')}>{t('Continue anonymously')}</Button></>:<>
      <Field label={t('Phone number (international format)')}><input type="tel" autoComplete="tel" placeholder="+8801XXXXXXXXX" value={phone} onChange={e=>{setPhone(e.target.value);setToken(null);setCode('');onChange();}}/></Field>
      <Button size="sm" variant="outline" disabled={!/^\+[1-9][0-9]{7,14}$/.test(phone.trim())} loading={busy} onClick={()=>submit('start')}>{t(token?'Send another code':'Send verification code')}</Button>
      {token&&<><Field label={t('Verification code')}><input inputMode="numeric" autoComplete="one-time-code" value={code} maxLength={6} onChange={e=>setCode(e.target.value.replace(/\D/g,''))}/></Field><Button size="sm" disabled={!/^\d{6}$/.test(code)} loading={busy} onClick={()=>submit('confirm')}>{t('Verify phone')}</Button></>}
    </>}
    {required&&children?.(Boolean(data.verified&&!error))}
  </fieldset>;
}
