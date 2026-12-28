'use client';
import {useLive} from '@/hooks/use-live';
import {api,DEMO_MODE} from '@/lib/api';
import {PLANS} from '@/lib/plans.mjs';

export function usePlanCatalog(){
  return useLive(async()=>{
    if(DEMO_MODE)return PLANS;
    const rows=await api('/plans/');
    return (Array.isArray(rows)?rows:rows?.results||[]).filter(p=>p.is_active!==false)
      .map(p=>({...PLANS.find(item=>item.code===p.code),...p,max_staff:p.max_members,accent:PLANS.find(item=>item.code===p.code)?.accent||'mint'}));
  },[]);
}
