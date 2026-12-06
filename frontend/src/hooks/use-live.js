'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
// Polls only when the document is visible, without overlapping requests.
// A generation counter prevents responses from a previous tenant/branch/date
// overwriting the current screen during navigation or workspace switching.
export function useLive(load, deps=[], intervalMs=0) {
  const [data,setData]=useState(null);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState(null);
  const [refreshing,setRefreshing]=useState(false);
  const generation=useRef(0);
  const pending=useRef(false);
  const mounted=useRef(true);
  const currentLoad=useRef(load);
  currentLoad.current=load;
  const refresh=useCallback(async ({quiet=false}={})=>{
    if(pending.current)return;
    pending.current=true;
    const version=generation.current;
    if (!quiet&&mounted.current)setRefreshing(true);
    try {
      const result=await currentLoad.current();
      if(mounted.current&&version===generation.current){setData(result);setError(null);}
    }catch(e){if(mounted.current&&version===generation.current&&e.name!=='AbortError')setError(e);}
    finally{
      if(version===generation.current){pending.current=false;if(mounted.current){setLoading(false);setRefreshing(false);}}
    }
  // dependencies are controlled by callers, not by `load` (usually an inline function).
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },deps);
  useEffect(()=>{
    generation.current+=1;
    mounted.current=true;
    pending.current=false;
    setData(null);setLoading(true);setError(null);
    refresh();
    const tick=()=>{if(document.visibilityState==='visible')refresh({quiet:true});};
    if(intervalMs>0){
      const timer=setInterval(tick,intervalMs);
      document.addEventListener('visibilitychange',tick);
      return ()=>{generation.current+=1;mounted.current=false;pending.current=false;clearInterval(timer);document.removeEventListener('visibilitychange',tick);};
    }
    return ()=>{generation.current+=1;mounted.current=false;pending.current=false;};
  },[refresh,intervalMs]);
  return {data,loading,error,refresh,refreshing};
}
