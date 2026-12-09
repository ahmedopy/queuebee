'use client';
import {useEffect,useRef,useState} from 'react';
import {observeCallEvents} from '@/lib/display-events.mjs';
import {Button} from '@/components/ui';

export default function LiveCallSound({data,error,scope}){
  const [enabled,setEnabled]=useState(false),[notice,setNotice]=useState('');
  const audio=useRef(null), seen=useRef(new Set()), seeded=useRef(false);
  useEffect(()=>{seen.current=new Set();seeded.current=false;},[scope]);
  useEffect(()=>{
    if(!data||error){seeded.current=false;return;}
    if(data.business?.slug&&data.branch?.slug&&`${data.business.slug}/${data.branch.slug}`!==scope)return;
    const events=Array.isArray(data.call_events)?data.call_events:(data.now_serving||[]).filter(row=>row.call_event_id!=null).map(row=>({id:String(row.call_event_id)}));
    const result=observeCallEvents(seen.current,events,{seed:!seeded.current});
    seen.current=result.seen;seeded.current=true;
    if(!enabled||!result.fresh.length||audio.current?.state!=='running')return;
    for(let i=0;i<result.fresh.length;i++){
      const ctx=audio.current, start=ctx.currentTime+i*.24;
      const osc=ctx.createOscillator(),gain=ctx.createGain();
      osc.frequency.value=660;gain.gain.setValueAtTime(.08,start);gain.gain.exponentialRampToValueAtTime(.001,start+.18);
      osc.connect(gain);gain.connect(ctx.destination);osc.start(start);osc.stop(start+.19);
    }
  },[data,error,enabled,scope]);
  useEffect(()=>()=>{if(audio.current){audio.current.close().catch(()=>{});audio.current=null;}},[]);
  async function toggle(){
    if(enabled){setEnabled(false);return;}
    try{
      const Audio=window.AudioContext||window.webkitAudioContext;
      if(!Audio)throw new Error('Unsupported browser');
      if(!audio.current)audio.current=new Audio();
      await audio.current.resume();
      if(audio.current.state!=='running')throw new Error('Audio blocked');
      setNotice('');setEnabled(true);
    }catch{setEnabled(false);setNotice('Sound unavailable in this browser.');}
  }
  return <><Button size="sm" variant="outline" onClick={toggle}>{enabled?'Mute call sound':'Enable call sound'}</Button>{notice&&<span role="status">{notice}</span>}</>;
}
